"""MiA hub: the manager page and the model gateway. Standard library only.

  /                     manager page
  /api/...              manager actions (keys, model choice, local models)
  /v1/chat/completions  OpenAI-compatible gateway; model "mia" is the one chosen in the manager
  /v1/models            model list for VS Code extensions and other tools
  /v1/model/info        the same with context sizes, in the shape Cline expects
  /ollama/...           Ollama API for tab autocomplete; model "mia-autocomplete" is the chosen one
  /setup/continue.yaml  ready-made Continue config for VS Code on this PC
"""
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import catalog

GATEWAY_KEY = catalog.env("MIA_GATEWAY_KEY", "sk-miassistant")
HUB_PORT = catalog.env("MIA_HUB_PORT", "8440")
OLLAMA = "http://ollama:11434"
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(catalog.env("MIA_DATA", "/data"), "settings.json")
MAX_BODY = 32 * 1024 * 1024
TIMEOUT = 1800  # seconds between bytes; local models on a CPU can be slow to start
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "hub"}
# What tab autocomplete may use of Ollama; downloads and deletes go through the manager only.
OLLAMA_PASSTHROUGH = {"api/generate", "api/chat", "api/show", "api/tags", "api/version"}

NO_MODEL = f"No AI model is connected yet. Open the MiA manager (http://localhost:{HUB_PORT}), add a free key, and try again."
LOCAL_OFF = f"Models on this PC are off. Turn them on in the MiA manager (http://localhost:{HUB_PORT})."


# --- settings, saved in data/hub/settings.json -------------------------------------
_lock = threading.Lock()


def load_settings():
    try:
        with open(SETTINGS) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return {
        "keys": data.get("keys") or {},            # provider -> API key
        "model": data.get("model"),                # chosen model, None = automatic
        "local": bool(data.get("local")),          # models on this PC on or off
        "autocomplete": data.get("autocomplete") or "qwen2.5-coder:1.5b",
    }


def change_settings(update):
    """Load, change and save the settings as one step, so parallel changes are not lost."""
    with _lock:
        data = load_settings()
        update(data)
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        tmp = SETTINGS + ".tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, SETTINGS)
        return data


# --- outgoing requests ------------------------------------------------------------
def call(url, data=None, method=None, key=None, timeout=10):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = data if isinstance(data, (bytes, type(None))) else json.dumps(data).encode()
    return urllib.request.urlopen(
        urllib.request.Request(url, data=body, method=method, headers=headers), timeout=timeout)


def get_json(url):
    with call(url, timeout=3) as r:
        return json.load(r)


def error_text(e):
    """A one-line message from an upstream error."""
    try:
        data = json.loads(e.read().decode(errors="replace"))
        if isinstance(data, list):
            data = data[0]
        err = data.get("error", data)
        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
    except Exception:  # noqa: BLE001 - any unreadable body
        msg = str(e)
    return msg.strip().split("\n")[0][:300]


def local_state():
    """Downloaded and loaded local models, or None when Ollama is not reachable."""
    try:
        installed = get_json(f"{OLLAMA}/api/tags")["models"]
        loaded = [m["name"] for m in get_json(f"{OLLAMA}/api/ps")["models"]]
        return {"installed": installed, "loaded": loaded}
    except (urllib.error.URLError, OSError, KeyError, ValueError):
        return None


def current_models(s):
    tags = []
    if s["local"]:
        state = local_state()
        tags = [m["name"] for m in state["installed"]] if state else []
    return catalog.models(s["keys"], tags, s["autocomplete"])


def resolve(name):
    s = load_settings()
    return catalog.resolve(name, current_models(s), s["model"])


def unload_local_models():
    state = local_state()
    for name in (state or {}).get("loaded", []):
        try:
            call(f"{OLLAMA}/api/generate", {"model": name, "keep_alive": 0}, timeout=60).close()
        except (urllib.error.URLError, OSError):
            pass


def check_key(provider, key):
    """Ask the provider whether the key is valid, without using a model request."""
    method, url = catalog.PROVIDERS[provider]["check"]
    try:
        call(url, data=b"" if method == "POST" else None, method=method, key=key).close()
        return None
    except urllib.error.HTTPError as e:
        return "The provider did not accept this key." if e.code in (400, 401, 403) else error_text(e)
    except (urllib.error.URLError, OSError) as e:
        return f"Could not reach {catalog.PROVIDERS[provider]['label']}: {e}"


def test_model(m):
    start = time.time()
    try:
        with call(f"{m['_base']}/chat/completions", {
            "model": m["upstream"], "max_tokens": 600,
            "messages": [{"role": "user", "content": "Say hello in five words or fewer."}],
        }, key=m["_key"], timeout=600) as r:
            msg = json.load(r)["choices"][0]["message"]
        text = (msg.get("content") or "").strip() or "(it only thought; no answer within the test limit)"
        return {"ok": True, "seconds": round(time.time() - start, 1), "reply": text[:200]}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": error_text(e)}
    except (urllib.error.URLError, OSError, KeyError, ValueError) as e:
        return {"ok": False, "error": str(e)[:300]}


def status():
    s = load_settings()
    local = local_state()
    all_models = catalog.models(s["keys"], [m["name"] for m in local["installed"]] if local and s["local"] else [],
                                s["autocomplete"])
    current = catalog.resolve("mia", all_models, s["model"])
    providers = []
    for pid, p in catalog.PROVIDERS.items():
        if pid == "local":
            continue
        key = s["keys"].get(pid, "")
        providers.append({"id": pid, "label": p["label"], "about": p["about"], "steps": p["steps"],
                          "key_url": p["key_url"], "connected": bool(key),
                          "key_hint": f"…{key[-4:]}" if len(key) > 8 else ""})
    return {
        "current": current["name"] if current else None,
        "chosen": s["model"],
        "ide_port": catalog.env("MIA_PORT", "8443"),
        "hub_port": HUB_PORT,
        "gateway_key": GATEWAY_KEY,
        "providers": providers,
        "models": [catalog.public(m) for m in all_models],
        "local": {
            "enabled": s["local"],
            "running": local is not None,
            "installed": [{"name": m["name"], "size": m["size"]} for m in (local or {}).get("installed", [])],
            "loaded": (local or {}).get("loaded", []),
            "autocomplete": s["autocomplete"],
            "suggested": [{"name": n, "size": z, "use": u} for n, z, u in catalog.SUGGESTED_LOCAL],
            "memory": catalog.env("MIA_LOCAL_MEMORY", "8g"),
            "cores": catalog.env("MIA_LOCAL_CORES", "0-3"),
        },
    }


def continue_config(base):
    """Continue config.yaml for a VS Code that reaches the hub at base."""
    return (
        "# MiA for Continue. Model \"mia\" is the one chosen in the manager.\n"
        "name: MiA\nversion: 1.0.0\nschema: v1\nmodels:\n"
        "  - name: MiA\n"
        "    provider: openai\n"
        "    model: mia\n"
        f"    apiBase: {base}/v1\n"
        f"    apiKey: {GATEWAY_KEY}\n"
        "    roles: [chat, edit, apply]\n"
        "    capabilities: [tool_use]\n"
        "  - name: Autocomplete (models on this PC)\n"
        "    provider: ollama\n"
        "    model: mia-autocomplete\n"
        f"    apiBase: {base}/ollama/\n"
        "    roles: [autocomplete]\n"
    )


# --- HTTP ------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mia-hub"

    def log_message(self, fmt, *args):
        pass

    def send(self, code, payload, ctype="application/json", extra=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def fail(self, code, message):
        self.close_connection = True  # the request body may be unread
        self.send(code, {"error": {"message": message, "code": code}})

    def stream(self, upstream, ctype):
        """Relay a body as it arrives (chat tokens, download progress)."""
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            with upstream:
                while chunk := upstream.read1(65536):
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                    self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
        except OSError:  # the client went away or the upstream broke off
            self.close_connection = True

    def body(self):
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise ValueError("send the request body with a Content-Length")
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 <= length <= MAX_BODY:
            raise ValueError("request body too large or invalid")
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def local_host(self):
        """Refuses other host names, so a website cannot reach the hub by DNS rebinding."""
        host = (self.headers.get("Host") or "").strip()
        host = host[:host.find("]") + 1] if host.startswith("[") else host.split(":")[0]
        return host in LOCAL_HOSTS

    def from_manager(self):
        """Manager calls must come from the manager page on this PC, not from other sites."""
        return self.local_host() and self.headers.get("X-Mia") == "1"

    def from_tool(self):
        """Tools (VS Code extensions) are not web pages: refuse requests that browsers make for other sites."""
        return self.local_host() and not self.headers.get("Origin")

    def gateway_auth(self):
        return self.local_host() and self.headers.get("Authorization", "") == f"Bearer {GATEWAY_KEY}"

    # --- GET ---------------------------------------------------------------------
    def do_GET(self):
        self.guarded(self.get)

    def do_POST(self):
        self.guarded(self.post)

    def guarded(self, handler):
        """Turn failures into JSON errors instead of dropped connections."""
        try:
            handler(self.path.split("?")[0])
        except ValueError as e:
            self.fail(400, str(e))
        except urllib.error.HTTPError as e:
            self.fail(e.code, error_text(e))
        except (urllib.error.URLError, OSError, http.client.HTTPException, KeyError) as e:
            try:
                self.fail(502, f"cannot reach the model server: {e}")
            except OSError:  # headers were already sent, or the client is gone
                self.close_connection = True

    def get(self, path):
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if path == "/health":
            return self.send(200, {"ok": True})
        if path == "/api/status":
            if not self.local_host():
                return self.fail(404, "not found")
            return self.send(200, status())
        if path == "/setup/continue.yaml":
            if not self.local_host():
                return self.fail(404, "not found")
            return self.send(200, continue_config(f"http://localhost:{HUB_PORT}").encode(), "text/yaml",
                             {"Content-Disposition": 'attachment; filename="config.yaml"'})
        if path in ("/v1/models", "/models", "/v1/model/info", "/model/info"):
            if not self.gateway_auth():
                return self.fail(401, "wrong or missing gateway key")
            return self.send(200, self.model_list("info" in path))
        if path.startswith("/ollama/"):
            return self.ollama(path, None)
        self.fail(404, "not found")

    def model_list(self, info):
        s = load_settings()
        all_models = current_models(s)
        usable = [m for m in all_models if m["enabled"]]
        current = catalog.resolve("mia", all_models, s["model"])
        if current:
            usable.insert(0, {**current, "name": "mia"})
        if info:  # LiteLLM's shape; Cline reads context sizes from it
            data = [{"model_name": m["name"], "litellm_params": {"model": m["upstream"]},
                     "model_info": {"max_input_tokens": m["context"], "max_tokens": m["context"],
                                    "supports_function_calling": True}} for m in usable]
        else:
            data = [{"id": m["name"], "object": "model", "owned_by": m["provider"]} for m in usable]
        return {"object": "list", "data": data}

    # --- POST --------------------------------------------------------------------
    def post(self, path):
        if path in ("/v1/chat/completions", "/chat/completions"):
            return self.chat()
        if path.startswith("/ollama/"):
            return self.ollama(path, self.body())
        if not path.startswith("/api/") or not self.from_manager():
            return self.fail(404, "not found")
        return self.manager_action(path, self.body())

    def chat(self):
        if not self.gateway_auth():
            return self.fail(401, "wrong or missing gateway key")
        req = self.body()
        name = str(req.get("model", ""))
        m = resolve(name)
        if not m:
            return self.fail(400 if name == "mia" else 404,
                             NO_MODEL if name == "mia" else f"unknown model {name!r}; see /v1/models")
        if not m["enabled"]:
            return self.fail(400, f"{m['name']} is not connected. Add its key in the manager (http://localhost:{HUB_PORT}).")
        req["model"] = m["upstream"]
        upstream = call(f"{m['_base']}/chat/completions", req, key=m["_key"], timeout=TIMEOUT)
        if req.get("stream"):
            return self.stream(upstream, upstream.headers.get("Content-Type", "text/event-stream"))
        with upstream:
            return self.send(200, upstream.read())

    def ollama(self, path, data):
        """Pass tab-autocomplete requests to local Ollama, while models on this PC are on."""
        sub = path[len("/ollama/"):]
        if sub not in OLLAMA_PASSTHROUGH or not self.from_tool():
            return self.fail(404, "not found")
        s = load_settings()
        if not s["local"]:
            return self.fail(503, LOCAL_OFF)
        if data is None:
            with call(f"{OLLAMA}/{sub}") as r:
                return self.send(r.status, r.read())
        for field in ("model", "name"):
            if data.get(field) == "mia-autocomplete":
                data[field] = s["autocomplete"]
        return self.stream(call(f"{OLLAMA}/{sub}", data, timeout=TIMEOUT), "application/x-ndjson")

    def manager_action(self, path, data):
        if path == "/api/key":
            provider, key = str(data.get("provider", "")), str(data.get("key", "")).strip()
            if provider not in catalog.PROVIDERS or provider == "local":
                raise ValueError("unknown provider")
            if not key:
                change_settings(lambda s: s["keys"].pop(provider, None))
                return self.send(200, {"ok": True})
            if len(key) > 500 or any(c.isspace() for c in key):
                return self.send(200, {"ok": False, "error": "That does not look like a key."})
            problem = check_key(provider, key)
            if problem:
                return self.send(200, {"ok": False, "error": problem})
            change_settings(lambda s: s["keys"].__setitem__(provider, key))
            return self.send(200, {"ok": True})
        if path == "/api/choose":
            name = data.get("model")
            if name is not None and not isinstance(name, str):
                raise ValueError("unknown model")
            change_settings(lambda s: s.__setitem__("model", name))
            return self.send(200, {"ok": True})
        if path == "/api/test":
            m = resolve(str(data.get("model", "")))
            return self.send(200, test_model(m) if m and m["enabled"] else {"ok": False, "error": "not connected"})
        if path == "/api/local":
            on = bool(data.get("on"))
            change_settings(lambda s: s.__setitem__("local", on))
            if not on:
                unload_local_models()  # free the memory right away
            return self.send(200, {"ok": True})
        if path == "/api/autocomplete":
            tag = self.tag(data)
            change_settings(lambda s: s.__setitem__("autocomplete", tag))
            return self.send(200, {"ok": True})
        if path == "/api/pull":
            return self.stream(call(f"{OLLAMA}/api/pull", {"model": self.tag(data)}, timeout=TIMEOUT),
                               "application/x-ndjson")
        if path == "/api/delete":
            names = [self.tag(data)] if data.get("model") != "*" else \
                [m["name"] for m in get_json(f"{OLLAMA}/api/tags")["models"]]
            for name in names:
                call(f"{OLLAMA}/api/delete", {"model": name}, method="DELETE").close()
            return self.send(200, {"ok": True, "deleted": len(names)})
        return self.fail(404, "not found")

    @staticmethod
    def tag(data):
        name = str(data.get("model", "")).strip()
        if not name or len(name) > 200 or any(c.isspace() for c in name):
            raise ValueError("invalid model name")
        return name


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    server.daemon_threads = True
    print("hub listening on :8080", flush=True)
    server.serve_forever()
