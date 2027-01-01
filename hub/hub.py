"""MiA hub: the manager page and the model gateway. Standard library only.

  /, /app.js            manager page
  /api/...              manager actions (keys, model choice, local models, Hugging Face search)
  /v1/chat/completions  OpenAI-compatible gateway; model "mia" is the one chosen in the manager
  /v1/models            model list for VS Code extensions and other tools
  /v1/model/info        the same with context sizes, in the shape Cline expects
  /ollama/...           Ollama API for tab autocomplete; model "mia-autocomplete" is the chosen one
  /setup/continue.yaml  Continue config for VS Code on this PC
  /setup/opencode.jsonc OpenCode config for the chat in the Workspace
"""
import http.client
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import catalog

GATEWAY_KEY = catalog.env("MIA_GATEWAY_KEY", "sk-miassistant")
HUB_PORT = catalog.env("MIA_HUB_PORT", "8440")
MANAGER = f"the MiA manager (http://localhost:{HUB_PORT})"
OLLAMA = "http://ollama:11434"
CONTROL = "http://control:8080"  # starts and stops Ollama (control/), reachable only from the hub
WORKSPACE = "http://workspace:8080"
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(catalog.env("MIA_DATA", "/data"), "settings.json")
MAX_BODY = 32 * 1024 * 1024
TIMEOUT = 1800  # seconds between bytes; local models on a CPU can be slow to start
# The hub answers only to these names, so a website cannot reach it by DNS rebinding:
# the manager and VS Code on this PC, and the other MiA containers inside Docker.
LOCAL_HOSTS = {f"localhost:{HUB_PORT}", f"127.0.0.1:{HUB_PORT}", f"[::1]:{HUB_PORT}", "hub:8080"}
# Other MiA containers: AI agents run commands there, so they may use the gateway but not the manager.
CONTAINERS = ("workspace", "ollama")
# What tab autocomplete may use of Ollama; downloads and deletes go through the manager only.
OLLAMA_PASSTHROUGH = {"api/generate", "api/chat", "api/show", "api/tags", "api/version"}
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8")}

NO_MODEL = f"No AI model is connected yet. Open {MANAGER}, add a free key, and try again."
LOCAL_OFF = f"Models on this PC are off. Turn them on in {MANAGER}."
LOCAL_STOPPED = f"The local model service is not running yet. See section 4 of {MANAGER}."


class Refused(Exception):
    """A request that cannot be done now; carries the HTTP status and a message for people."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# --- settings, saved in data/hub/settings.json -------------------------------------
_settings_lock = threading.Lock()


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
        "projects_dir": data.get("projects_dir"),  # the Workspace's projects folder, None = .env or data/projects
    }


def change_settings(update):
    """Load, change and save the settings as one step, so parallel changes are not lost."""
    with _settings_lock:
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


def get_json(url, timeout=3):
    with call(url, timeout=timeout) as r:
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


# --- models -----------------------------------------------------------------------
def local_state():
    """Downloaded and loaded local models, or None when Ollama is not reachable."""
    try:
        installed = get_json(f"{OLLAMA}/api/tags")["models"]
        loaded = [m["name"] for m in get_json(f"{OLLAMA}/api/ps")["models"]]
        return {"installed": installed, "loaded": loaded}
    except (urllib.error.URLError, OSError, KeyError, ValueError):
        return None


# Model lists of connected providers, fetched in the background at most every 6 hours, so no
# request waits for them (only the very first, for up to 3 seconds). After a failure the last
# list is kept and it is tried again in 10 minutes.
_listings = {}  # provider -> (next check, listing or None)
_listings_lock = threading.Lock()
LISTING_AGE, LISTING_RETRY = 6 * 3600, 600


def fetch_listing(provider, url):
    try:
        fresh = catalog.listing(provider, get_json(url, timeout=30))
        if not fresh[0]:
            raise ValueError("empty model list")
        due, listing = time.time() + LISTING_AGE, fresh
    except (urllib.error.URLError, OSError, ValueError, TypeError, KeyError, AttributeError):
        due, listing = time.time() + LISTING_RETRY, None
    with _listings_lock:
        _listings[provider] = (due, listing or _listings.get(provider, (0, None))[1])


def listings(keys):
    out = {}
    for provider, key in keys.items():
        url = catalog.PROVIDERS.get(provider, {}).get("models")
        if not url or not key:
            continue
        with _listings_lock:
            due, listing = _listings.get(provider, (0, None))
            fetcher = None
            if time.time() >= due:
                _listings[provider] = (time.time() + 60, listing)  # one fetch at a time
                fetcher = threading.Thread(target=fetch_listing, args=(provider, url), daemon=True)
                fetcher.start()
        if fetcher and listing is None:
            fetcher.join(3)
            listing = _listings.get(provider, (0, None))[1]
        if listing:
            out[provider] = listing
    return out


def all_models(s, local=None):
    """Every model the manager offers; local ones only while they are on."""
    tags = []
    if s["local"]:
        local = local if local is not None else local_state()
        tags = [m["name"] for m in local["installed"]] if local else []
    return catalog.models(s["keys"], tags, s["autocomplete"], listings(s["keys"]))


def resolve(name):
    s = load_settings()
    return catalog.resolve(name, all_models(s), s["model"])


def unload_local_models():
    for name in (local_state() or {}).get("loaded", []):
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


# --- the Ollama service, started and stopped by the control container ------------------
def control(on=None):
    """Tell control to start (True) or remove (False) Ollama, or with None ask what it is doing.
    None when control is not running (then ./mia up does it)."""
    try:
        data = None if on is None else {"on": on}
        with call(f"{CONTROL}/ollama", data, timeout=3) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def projects_folder():
    """The Workspace's projects folder on this PC and what control is doing with it, or None."""
    try:
        with call(f"{CONTROL}/projects", timeout=5) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def disk_use():
    """What MiA takes on disk: its images (from control) and the downloaded local models."""
    try:
        with call(f"{CONTROL}/disk", timeout=60) as r:
            images = json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        images = None
    local = local_state()
    return {"images": images, "models": sum(m.get("size", 0) for m in local["installed"]) if local else None}


def cleanup(action):
    try:
        with call(f"{CONTROL}/cleanup", {"do": action}, timeout=60):
            pass
    except urllib.error.HTTPError as e:
        raise Refused(e.code, error_text(e)) from None
    except (urllib.error.URLError, OSError) as e:
        raise Refused(503, f"The helper is not running ({e}). Use ./mia in the terminal.") from None


def change_projects_folder(folder):
    """Have control restart the Workspace with folder ("" = back to .env or data/projects)."""
    try:
        with call(f"{CONTROL}/projects", {"dir": folder}, timeout=60):
            pass
    except urllib.error.HTTPError as e:
        raise Refused(400 if e.code == 400 else e.code, error_text(e)) from None
    except (urllib.error.URLError, OSError) as e:
        raise Refused(503, f"The helper that restarts the Workspace is not running ({e}). Run ./mia up.") from None
    change_settings(lambda s: s.__setitem__("projects_dir", folder or None))


def ollama_service(wanted, running):
    """What control is doing and whether Ollama is downloaded, after asking it to catch up when
    Ollama is not as switched in the manager, for example after a switch while control was not
    running yet. None when control is not running."""
    service = control()
    if service and not service["busy"] and wanted != running and service["on"] is not wanted:
        service = control(wanted)
    return service


# --- Hugging Face: GGUF models for Ollama ------------------------------------------
HF_API = "https://huggingface.co/api/models"
HF_REPO = re.compile(r"\w[\w.-]*/\w[\w.-]*")  # user/model
# The quantization in a GGUF file name, which Ollama takes as the tag: hf.co/<repo>:<quant>
HF_QUANT = re.compile(r"(?:^|[-_.])((?:UD-)?(?:I?Q\d\w*|BF16|F16|F32))\.gguf$", re.I)


def hf_search(text):
    """Hugging Face models with GGUF files matching text, most downloaded first."""
    text = text.strip()[:100]
    if not text:
        return []
    query = urllib.parse.urlencode({"search": text, "filter": "gguf", "sort": "downloads", "limit": 10})
    return [{"id": m["id"], "downloads": m.get("downloads", 0), "likes": m.get("likes", 0)}
            for m in get_json(f"{HF_API}?{query}", timeout=15)
            if isinstance(m, dict) and HF_REPO.fullmatch(str(m.get("id", "")))]


def hf_files(repo):
    """The sizes of a GGUF model Ollama can download (one file each), smallest first."""
    if not HF_REPO.fullmatch(repo):
        raise ValueError("invalid model")
    info = get_json(f"{HF_API}/{repo}?blobs=true", timeout=15)
    if info.get("gated") or info.get("private"):
        return {"id": repo, "gated": True, "quants": []}
    quants = {}
    for f in info.get("siblings") or []:
        name = str(f.get("rfilename", "")) if isinstance(f, dict) else ""
        m = HF_QUANT.search(name)
        if m and "/" not in name and "mmproj" not in name.lower() and not re.search(r"-\d{5}-of-\d{5}", name):
            quants.setdefault(m.group(1).upper(), f.get("size") or 0)
    return {"id": repo, "gated": False,
            "quants": [{"tag": q, "size": z, "model": f"hf.co/{repo}:{q}"}
                       for q, z in sorted(quants.items(), key=lambda x: x[1])]}


# --- Workspace (projects, git and the OpenCode chat) ----------------------------------
def workspace_running():
    try:
        urllib.request.urlopen(f"{WORKSPACE}/mia-health", timeout=2).close()
        return True
    except (urllib.error.URLError, OSError):
        return False


def opencode_config():
    """OpenCode config for the chat in the Workspace: the model "mia", the one chosen in the manager."""
    s = load_settings()
    current = catalog.resolve("mia", all_models(s), s["model"])
    context = current["context"] if current else 131072
    config = {
        "$schema": "https://opencode.ai/config.json",
        "model": "mia/mia",
        "update": "disable",
        "providers": {"mia": {
            "name": "MiA",
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": "http://hub:8080/v1", "apiKey": "{env:MIA_GATEWAY_KEY}"},
            "models": {"mia": {"name": "MiA (the model chosen in the MiA manager)",
                               "limit": {"context": context, "output": min(32000, context // 4)}}},
        }},
        # Like Claude Code: files are changed freely (git keeps the history), commands need a yes,
        # except ones that only look. The last matching rule wins.
        "permissions": [
            {"action": "*", "resource": "*", "effect": "allow"},
            {"action": "shell", "resource": "*", "effect": "ask"},
            *({"action": "shell", "resource": cmd, "effect": "allow"} for cmd in (
                "ls *", "cat *", "pwd", "git status *", "git diff *", "git log *", "git show *", "rg *", "grep *")),
            {"action": "external_directory", "resource": "*", "effect": "ask"},
        ],
    }
    return ("// mia:managed - rewritten at every start of the Workspace. Delete this line to edit the file yourself.\n"
            + json.dumps(config, indent=2) + "\n")


# --- status and setup -------------------------------------------------------------
def status():
    s = load_settings()
    local = local_state()
    models = all_models(s, local)
    current = catalog.resolve("mia", models, s["model"])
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
        "hub_port": HUB_PORT,
        "gateway_key": GATEWAY_KEY,
        "providers": providers,
        "models": [catalog.public(m) for m in models],
        "local": {
            "enabled": s["local"],
            "running": local is not None,
            "service": ollama_service(s["local"], local is not None),
            "installed": [{"name": m["name"], "size": m["size"]} for m in (local or {}).get("installed", [])],
            "loaded": (local or {}).get("loaded", []),
            "autocomplete": s["autocomplete"],
            "suggested": [{"name": n, "size": z, "use": u} for n, z, u in catalog.SUGGESTED_LOCAL],
            "suggested_hf": [{"name": f"hf.co/{r}:{catalog.HF_QUANT_DEFAULT}", "repo": r, "size": z, "use": u}
                             for r, z, u in catalog.SUGGESTED_HF],
            "memory": catalog.env("MIA_LOCAL_MEMORY", "8g"),
            "cores": catalog.env("MIA_LOCAL_CORES", "0-3"),
        },
        "workspace": {"port": catalog.env("MIA_WORKSPACE_PORT", "8444"), "chat_port": catalog.env("MIA_CHAT_PORT", "8445"),
                      "running": workspace_running(), "projects": projects_folder(), "projects_chosen": s["projects_dir"]},
    }


def continue_config():
    """Continue config.yaml for VS Code on this PC."""
    base = f"http://localhost:{HUB_PORT}"
    s = load_settings()
    current = catalog.resolve("mia", all_models(s), s["model"])
    return (
        "# MiA for Continue. Model \"mia\" is the one chosen in the MiA manager.\n"
        "name: MiA\nversion: 1.0.0\nschema: v1\nmodels:\n"
        "  - name: MiA\n"
        "    provider: openai\n"
        "    model: mia\n"
        f"    apiBase: {base}/v1\n"
        f"    apiKey: {GATEWAY_KEY}\n"
        "    roles: [chat, edit, apply]\n"
        "    capabilities: [tool_use]\n"
        "    defaultCompletionOptions:\n"
        f"      contextLength: {current['context'] if current else 131072}\n"
        "  # Tab autocomplete: the local model chosen in the manager, while models on this PC are on.\n"
        "  - name: Autocomplete\n"
        "    provider: ollama\n"
        "    model: mia-autocomplete\n"
        f"    apiBase: {base}/ollama/\n"
        "    roles: [autocomplete]\n"
    )


# --- HTTP ------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mia-hub"
    started = False  # whether a response has begun; then an error can no longer be sent

    def log_message(self, fmt, *args):
        pass

    def start(self, code, ctype, extra=None):
        self.started = True
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in (extra or {}).items():
            self.send_header(k, v)

    def send(self, code, payload, ctype="application/json", extra=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.start(code, ctype, {"Content-Length": str(len(body)), **(extra or {})})
        self.end_headers()
        self.wfile.write(body)

    def fail(self, code, message):
        self.close_connection = True  # the request body may be unread
        if not self.started:
            self.send(code, {"error": {"message": message, "code": code}})

    def chunked(self, chunks, ctype):
        """Send a body piece by piece as it is made (chat tokens, download progress)."""
        self.start(200, ctype, {"Transfer-Encoding": "chunked"})
        self.end_headers()
        try:
            for chunk in chunks:
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
        except Exception:  # noqa: BLE001 - client gone or upstream broke off: the cut-off body tells the client
            self.close_connection = True

    def stream(self, upstream, ctype):
        """Relay an upstream body as it arrives."""
        def chunks():
            with upstream:
                while chunk := upstream.read1(65536):
                    yield chunk
        self.chunked(chunks(), ctype)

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
        return (self.headers.get("Host") or "").strip().lower() in LOCAL_HOSTS

    def from_container(self):
        """Whether the request comes from another MiA container (where AI agents run commands)."""
        for name in CONTAINERS:
            try:
                if self.client_address[0] in {a[4][0] for a in socket.getaddrinfo(name, None)}:
                    return True
            except OSError:  # that container is not running
                pass
        return False

    def from_manager(self):
        """Manager calls must come from the manager page on this PC: other sites cannot send X-Mia,
        and commands run by an AI in the Workspace may not change the settings."""
        return self.local_host() and self.headers.get("X-Mia") == "1" and not self.from_container()

    def from_tool(self):
        """Tools (VS Code extensions) are not web pages: refuse requests that browsers make for other sites."""
        return self.local_host() and not self.headers.get("Origin")

    def gateway_auth(self):
        return self.local_host() and self.headers.get("Authorization", "") == f"Bearer {GATEWAY_KEY}"

    def do_GET(self):
        self.guarded(self.get)

    def do_POST(self):
        self.guarded(self.post)

    def guarded(self, handler):
        """Turn failures into JSON errors instead of dropped connections."""
        self.started = False
        url = urllib.parse.urlsplit(self.path)
        try:
            try:
                handler(url.path, urllib.parse.parse_qs(url.query, keep_blank_values=True))
            except Refused as e:
                self.fail(e.code, str(e))
            except (ValueError, TypeError) as e:
                self.fail(400, str(e))
            except urllib.error.HTTPError as e:
                self.fail(e.code, error_text(e))
            except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
                self.fail(502, f"cannot reach the model server: {e}")
            except Exception as e:  # noqa: BLE001 - a bug must not drop the connection silently
                self.fail(500, f"{type(e).__name__}: {e}")
        except OSError:  # the client is gone
            self.close_connection = True

    # --- GET ---------------------------------------------------------------------
    def get(self, path, query):
        if path in STATIC:
            name, ctype = STATIC[path]
            with open(os.path.join(HERE, name), "rb") as f:
                return self.send(200, f.read(), ctype)
        if path == "/health":
            return self.send(200, {"ok": True})
        if path in ("/v1/models", "/models", "/v1/model/info", "/model/info"):
            if not self.gateway_auth():
                return self.fail(401, "wrong or missing gateway key")
            return self.send(200, self.model_list("info" in path))
        if path.startswith("/ollama/"):
            return self.ollama(path, None)
        if not self.local_host():
            return self.fail(404, "not found")
        if path == "/api/status":
            return self.send(200, status())
        if path == "/setup/continue.yaml":
            return self.send(200, continue_config().encode(), "text/yaml",
                             {"Content-Disposition": 'attachment; filename="config.yaml"'})
        if path == "/setup/opencode.jsonc":
            return self.send(200, opencode_config().encode(), "application/json")
        if path == "/api/disk":
            return self.send(200, disk_use())
        if path == "/api/hf/search":
            return self.send(200, hf_search(query.get("q", [""])[0]))
        if path == "/api/hf/files":
            return self.send(200, hf_files(query.get("id", [""])[0]))
        self.fail(404, "not found")

    def model_list(self, info):
        s = load_settings()
        models = all_models(s)
        usable = [m for m in models if m["enabled"]]
        current = catalog.resolve("mia", models, s["model"])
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
    def post(self, path, query):
        if path in ("/v1/chat/completions", "/chat/completions"):
            return self.chat()
        if path.startswith("/ollama/"):
            return self.ollama(path, self.body())
        if not path.startswith("/api/") or not self.from_manager():
            return self.fail(404, "not found")
        return self.manager_action(path[len("/api/"):], self.body())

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
            return self.fail(400, f"{m['name']} is not connected. Add its key in {MANAGER}.")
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
        if data is not None:
            for field in ("model", "name"):
                if data.get(field) == "mia-autocomplete":
                    data[field] = s["autocomplete"]
        try:
            r = call(f"{OLLAMA}/{sub}", data, timeout=TIMEOUT)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError):
            return self.fail(503, LOCAL_STOPPED)
        if data is None:
            with r:
                return self.send(r.status, r.read())
        return self.stream(r, "application/x-ndjson")

    def manager_action(self, action, data):
        ok = {"ok": True}
        if action == "key":
            provider, key = str(data.get("provider", "")), str(data.get("key", "")).strip()
            if provider not in catalog.PROVIDERS or provider == "local":
                raise ValueError("unknown provider")
            if not key:
                change_settings(lambda s: s["keys"].pop(provider, None))
                return self.send(200, ok)
            if len(key) > 500 or any(c.isspace() for c in key):
                return self.send(200, {"ok": False, "error": "That does not look like a key."})
            problem = check_key(provider, key)
            if problem:
                return self.send(200, {"ok": False, "error": problem})
            change_settings(lambda s: s["keys"].__setitem__(provider, key))
            return self.send(200, ok)
        if action == "choose":
            name = data.get("model")
            if name is not None and not isinstance(name, str):
                raise ValueError("unknown model")
            change_settings(lambda s: s.__setitem__("model", name))
            return self.send(200, ok)
        if action == "test":
            m = resolve(str(data.get("model", "")))
            return self.send(200, test_model(m) if m and m["enabled"] else {"ok": False, "error": "not connected"})
        if action == "local":
            on = bool(data.get("on"))
            change_settings(lambda s: s.__setitem__("local", on))
            if not on:
                unload_local_models()  # free the memory right away, also if Ollama cannot be removed
            return self.send(200, {"ok": True, "service": control(on)})
        if action in ("cleanup/ollama-program", "cleanup/stop"):
            cleanup(action.split("/")[1])
            return self.send(200, ok)
        if action == "projects":
            change_projects_folder(str(data.get("dir") or "").strip())
            return self.send(200, ok)
        if action == "autocomplete":
            tag = self.tag(data)
            change_settings(lambda s: s.__setitem__("autocomplete", tag))
            return self.send(200, ok)
        if action == "pull":
            return self.stream(call(f"{OLLAMA}/api/pull", {"model": self.tag(data)}, timeout=TIMEOUT),
                               "application/x-ndjson")
        if action == "delete":
            names = [m["name"] for m in get_json(f"{OLLAMA}/api/tags")["models"]] if data.get("all") is True \
                else [self.tag(data)]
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
