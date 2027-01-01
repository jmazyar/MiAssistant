"""Tests of the hub against a running MiA. Standard library only; run by tests/run.sh.

  python3 tests/test_hub.py base URL     the normal start (./mia up): manager, gateway, Workspace setup
  python3 tests/test_hub.py local URL    models on this PC: switched on in the manager (control starts Ollama),
                                         a small model from Hugging Face downloaded and used, switched off again
  python3 tests/test_hub.py catalog -    model lists of providers (no MiA needed)
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

KEY = "sk-miassistant"
failures = []


def request(url, data=None, headers=None, method=None):
    """Returns (status, headers, body); never raises for HTTP errors."""
    body = data if isinstance(data, (bytes, type(None))) else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def manager(base, path, data):
    return request(base + path, data, {"X-Mia": "1", "Content-Type": "application/json"})


def check(name, condition, detail=""):
    print(("ok    " if condition else "FAIL  ") + name + ("" if condition else f"  ({detail})"))
    if not condition:
        failures.append(name)
        if os.environ.get("GITHUB_ACTIONS"):  # shown on the page of the run
            print(f"::error title=FAIL::{name} ({detail})"[:2000].replace("\n", " "))


def as_json(body):
    try:
        return json.loads(body)
    except ValueError:
        return {}


def test_base(base):
    port = base.rsplit(":", 1)[1]
    code, headers, body = request(base + "/")
    check("manager page", code == 200 and b"<title>MiA</title>" in body, code)
    check("page refuses to be sniffed", headers.get("X-Content-Type-Options") == "nosniff")
    code, headers, body = request(base + "/app.js")
    check("page script", code == 200 and "javascript" in headers.get("Content-Type", ""), code)

    code, _, body = request(base + "/api/status")
    status = as_json(body)
    check("status", code == 200 and status.get("current") is None and len(status.get("providers", [])) == 4, code)
    check("Hugging Face is offered", "huggingface" in [p.get("id") for p in status.get("providers", [])])
    check("no pictures any more", "pictures" not in status, list(status))
    check("local models off by default", status.get("local", {}).get("enabled") is False)
    check("the manager knows whether Ollama is downloaded (to ask first)",
          isinstance((status.get("local", {}).get("service") or {}).get("downloaded"), bool), status.get("local"))

    # DNS rebinding: other host names are refused, also "hub" with the outside port
    for host in ("evil.example", f"evil.example:{port}", f"hub:{port}", "localhost:9999"):
        code, _, _ = request(base + "/api/status", headers={"Host": host})
        check(f"refuses Host {host}", code == 404, code)
    code, _, _ = request(base + "/api/status", headers={"Host": "hub:8080"})
    check("accepts Host hub:8080 (the Workspace)", code == 200, code)

    # Manager actions need the X-Mia header that other websites cannot send
    code, _, _ = request(base + "/api/choose", b"{}", {"Content-Type": "application/json"})
    check("manager action without X-Mia refused", code == 404, code)
    code, _, body = manager(base, "/api/choose", b"not json")
    check("bad JSON gives 400", code == 400, code)
    code, _, body = manager(base, "/api/key", {"provider": "gemini", "key": "has space"})
    check("key with spaces rejected", as_json(body).get("ok") is False, body[:100])
    code, _, body = manager(base, "/api/key", {"provider": "nope", "key": "x"})
    check("unknown provider rejected", code == 400, code)

    # Gateway
    code, _, _ = request(base + "/v1/models")
    check("gateway needs the key", code == 401, code)
    auth = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    code, _, body = request(base + "/v1/models", headers=auth)
    check("model list", code == 200 and as_json(body).get("object") == "list", code)
    code, _, body = request(base + "/v1/model/info", headers=auth)
    check("model info in LiteLLM shape", code == 200 and "data" in as_json(body), code)
    code, _, body = request(base + "/v1/chat/completions", {"model": "mia", "messages": []}, auth)
    check("chat without a model explains what to do", code == 400 and b"No AI model is connected" in body, body[:120])

    # Tab autocomplete passthrough
    code, _, _ = request(base + "/ollama/api/pull", {"model": "x"})
    check("ollama download blocked for tools", code == 404, code)
    code, _, _ = request(base + "/ollama/api/tags", headers={"Origin": "https://evil.example"})
    check("ollama refused for web pages", code == 404, code)
    code, _, body = request(base + "/ollama/api/tags")
    check("autocomplete off while local models are off", code == 503, code)

    # Hugging Face search, for models on this PC
    code, _, _ = request(base + "/api/hf/files?id=../../etc")
    check("Hugging Face: odd model names refused", code == 400, code)
    code, _, body = request(base + "/api/hf/search?q=")
    check("Hugging Face: empty search", code == 200 and as_json(body) == [], body[:100])

    # OpenCode config for the chat in the Workspace
    code, _, body = request(base + "/setup/opencode.jsonc")
    first, _, rest = body.decode().partition("\n")
    config = as_json(rest)
    check("OpenCode config", code == 200 and first.startswith("// mia:managed") and config.get("model") == "mia/mia"
          and config["providers"]["mia"]["settings"]["baseURL"] == "http://hub:8080/v1", body[:200])
    check("only the model mia in the OpenCode config", list(config["providers"]["mia"]["models"]) == ["mia"]
          and "mcp" not in config, config)
    status = as_json(request(base + "/api/status")[2])
    ws = status.get("workspace") or {}
    check("Workspace running", ws.get("port") == "8444" and ws.get("chat_port") == "8445" and ws.get("running") is True, ws)
    check("the projects folder is data/projects", str((ws.get("projects") or {}).get("dir", "")).endswith("/data/projects")
          and ws.get("projects_chosen") is None, ws)
    for folder, why in (("/etc", "outside your home folder"), ("data/projects", "not a full path"),
                        ("/home/nobody-here/x", "not in your home folder"), (os.getcwd(), "MiA's own folder")):
        code, _, body = manager(base, "/api/projects", {"dir": folder})
        check(f"projects folder refused: {why}", code == 400, (code, body[:200]))
    code, _, body = manager(base, "/api/projects", {"dir": os.path.expanduser("~/mia-no-such-folder")})
    check("projects folder refused: does not exist", code == 400 and b"no folder" in body, body[:200])
    code, _, body = request(base + "/api/disk")
    images = {i.get("name") for i in (as_json(body).get("images") or {}).get("images", [])}
    check("clean up: the space MiA takes", code == 200 and {"hub", "workspace", "control"} <= images, body[:300])
    code, _, _ = manager(base, "/api/cleanup/nothing", {})
    check("clean up: unknown actions refused", code == 404, code)
    hf = status.get("local", {}).get("suggested_hf") or []
    check("popular Hugging Face models are suggested", len(hf) >= 5
          and all(m["name"].startswith("hf.co/") and m["name"].endswith(":Q4_K_M") for m in hf), hf[:2])
    check("no IDE in the status", "ide_port" not in status and "chat" not in status, list(status))

    # Continue config for VS Code on this PC
    code, headers, body = request(base + "/setup/continue.yaml")
    check("Continue config for this PC", code == 200 and f"http://localhost:{port}/v1".encode() in body, body[:200])

def local_status(base):
    return as_json(request(base + "/api/status")[2]).get("local", {})


def wait(what, condition, seconds):
    end = time.time() + seconds
    while time.time() < end:
        value = condition()
        if value:
            return value
        time.sleep(3)
    return None


def test_local(base):
    """Models on this PC, as a person does it: switch on in the manager, download, use, switch off."""
    code, _, body = manager(base, "/api/local", {"on": True})
    answer = as_json(body)
    check("switching on asks control to start Ollama", answer.get("ok") is True
          and (answer.get("service") or {}).get("on") is True, body[:300])
    running = wait("Ollama", lambda: local_status(base).get("running"), 900)
    status = local_status(base)
    check("Ollama runs, without a terminal", running, status)
    check("control is done and had no error", wait("control", lambda: not (local_status(base).get("service") or {}).get("busy"), 60)
          and not (local_status(base).get("service") or {}).get("error"), local_status(base).get("service"))

    # Hugging Face: find a small GGUF model and download it into Ollama
    code, _, body = request(base + "/api/hf/search?q=SmolLM2-135M-Instruct")
    found = [m.get("id") for m in as_json(body) or []] if code == 200 else []
    check("Hugging Face search finds GGUF models", "bartowski/SmolLM2-135M-Instruct-GGUF" in found, body[:300])
    code, _, body = request(base + "/api/hf/files?id=bartowski/SmolLM2-135M-Instruct-GGUF")
    quants = {q.get("tag"): q for q in as_json(body).get("quants", [])}
    check("Hugging Face lists the sizes", "Q4_K_M" in quants and "F16" in quants
          and quants["Q4_K_M"].get("model") == "hf.co/bartowski/SmolLM2-135M-Instruct-GGUF:Q4_K_M", body[:300])
    tag = "hf.co/bartowski/SmolLM2-135M-Instruct-GGUF:Q4_K_M"
    code, _, body = manager(base, "/api/pull", {"model": tag})
    last = as_json(body.strip().split(b"\n")[-1]) if body else {}
    check("download from Hugging Face", code == 200 and last.get("status") == "success", body[-300:])
    status = local_status(base)
    check("the model is on this PC", tag in [m.get("name") for m in status.get("installed", [])], status.get("installed"))
    code, _, body = request(base + "/api/status")
    names = [m.get("name") for m in as_json(body).get("models", [])]
    check("the model can be chosen for the chat", f"local/{tag}" in names, names)
    auth = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    code, _, body = request(base + "/v1/chat/completions", {"model": f"local/{tag}", "max_tokens": 10,
                                                            "messages": [{"role": "user", "content": "Hi"}]}, auth)
    check("the model answers", code == 200 and "choices" in as_json(body), body[:300])
    code, _, body = manager(base, "/api/delete", {"model": tag})
    check("delete the model", as_json(body).get("ok") is True, body[:200])
    code, _, body = manager(base, "/api/cleanup/ollama-program", {})
    check("Ollama's program is not removed while it runs", code == 409, (code, body[:200]))

    code, _, body = manager(base, "/api/local", {"on": False})
    check("switching off asks control to remove Ollama", (as_json(body).get("service") or {}).get("on") is False, body[:300])
    check("Ollama is removed", wait("removed", lambda: not local_status(base).get("running")
                                    and not (local_status(base).get("service") or {}).get("busy"), 120), local_status(base))
    code, _, body = request(base + "/ollama/api/tags")
    check("autocomplete off again", code == 503, code)
    disk = as_json(request(base + "/api/disk")[2]).get("images") or {}
    check("the Ollama program takes space", disk.get("ollama", 0) > 100e6, disk)
    code, _, body = manager(base, "/api/cleanup/ollama-program", {})
    disk = as_json(request(base + "/api/disk")[2]).get("images") or {}
    check("clean up: remove the Ollama program", code == 200 and disk.get("ollama") == 0, (code, body[:200], disk))


def test_catalog(_):
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "hub"))
    import catalog
    ollama = catalog.listing("ollama-cloud", {"data": [{"id": "kimi-k2.7-code"}, {"id": "brand-new"}]})
    router = catalog.listing("openrouter", {"data": [
        {"id": "a/free-coder:free", "context_length": 65536, "supported_parameters": ["tools"]},
        {"id": "b/no-tools:free", "supported_parameters": []},
        {"id": "c/paid", "pricing": {"prompt": "0.1", "completion": "0.2"}, "supported_parameters": ["tools"]}]})
    check("Ollama Cloud: all its models", [m[0] for m in ollama[1]] == ["brand-new", "kimi-k2.7-code"], ollama)
    check("OpenRouter: free models with tools only", [m[0] for m in router[1]] == ["a/free-coder:free"], router)
    keys = {"ollama-cloud": "k", "openrouter": "k"}
    ms = catalog.models(keys, [], None, {"ollama-cloud": ollama, "openrouter": router})
    names = [m["name"] for m in ms]
    check("new models are added below the usual ones", names.index("ollama-cloud/brand-new") > names.index("cloud-ollama")
          and next(m for m in ms if m["name"] == "ollama-cloud/brand-new").get("more") is True, names)
    check("models a provider no longer offers are hidden", "cloud-qwen3-coder" not in names, names)
    check("OpenRouter's free router stays", "cloud-free" in names, names)
    check("without lists the usual models stay", "cloud-qwen3-coder" in [m["name"] for m in catalog.models(keys, [])])
    check("broken lists are ignored", catalog.listing("openrouter", {"data": [None, {"id": 5}]}) == (set(), []))
    hf = catalog.listing("huggingface", {"data": [
        {"id": "deepseek-ai/DeepSeek-V4-Flash", "providers": [
            {"status": "live", "supports_tools": True, "context_length": 1048576, "pricing": {"input": 0.2, "output": 0.4}},
            {"status": "live", "supports_tools": True, "context_length": 65536, "pricing": {"input": 0.07, "output": 0.14}}]},
        {"id": "a/no-tools", "providers": [{"status": "live", "supports_tools": False}]},
        {"id": "b/offline", "providers": [{"status": "offline", "supports_tools": True}]},
        {"id": "c/odd", "providers": [{"status": "live", "supports_tools": True, "pricing": {"input": "x"}}, None]}]})
    check("Hugging Face: live models with tools, cheapest price",
          hf[1] == [("c/odd", 131072, "Paid per use"),
                    ("deepseek-ai/DeepSeek-V4-Flash", 1048576, "Paid, from $0.07 / $0.14 per million tokens")], hf)
    ms = catalog.models({"huggingface": "k"}, [], None, {"huggingface": hf})
    check("Hugging Face: the usual model first, the others below",
          [m["name"] for m in ms if m["provider"] == "huggingface"] == ["cloud-hf", "huggingface/c/odd"], [m["name"] for m in ms])

    # Sizes of GGUF models, as Ollama names them
    import hub
    names = {"M-Q4_K_M.gguf": "Q4_K_M", "m-f16.gguf": "F16", "Qwen3-4B-UD-Q4_K_XL.gguf": "UD-Q4_K_XL",
             "x.IQ3_M.gguf": "IQ3_M", "model-BF16.gguf": "BF16", "mmproj-F16.gguf": "F16", "readme.md": None,
             "big-Q8_0-00001-of-00002.gguf": None}
    got = {n: (m.group(1).upper() if (m := hub.HF_QUANT.search(n)) else None) for n in names}
    check("GGUF sizes are read from file names", got == names, got)
    check("suggested Hugging Face models have valid names",
          all(hub.HF_REPO.fullmatch(r) for r, _, _ in catalog.SUGGESTED_HF), catalog.SUGGESTED_HF)


if __name__ == "__main__":
    suite, base = sys.argv[1], sys.argv[2].rstrip("/")
    {"base": test_base, "local": test_local, "catalog": test_catalog}[suite](base)
    print(f"\n{suite}: {'all passed' if not failures else f'{len(failures)} failed'}")
    sys.exit(1 if failures else 0)
