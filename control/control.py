"""MiA control: does the things in the manager that need Docker, so they need no terminal:
starting and stopping Ollama (models on this PC), giving the Workspace another projects folder,
and cleaning up (how much space MiA takes, removing the Ollama program, stopping MiA).
Standard library plus the Docker command line.

It can use Docker, so it does as little as possible: it is on a network of its own that only the
hub shares (the chat AI in the Workspace cannot reach it), and it only knows these requests:

  GET  /health    it is running
  GET  /ollama    what it is doing with Ollama: {"busy", "on", "error", "line"}, and whether
                  Ollama is downloaded already ("downloaded"), so the manager can ask first
  POST /ollama    {"on": true} starts Ollama (downloading it the first time), {"on": false} removes
                  it; asked while it works, it does the last one asked for next
  GET  /projects  the Workspace's projects folder on this PC: {"dir", "busy", "error"}
  POST /projects  {"dir": "/home/you/Projects"} restarts the Workspace with that folder, after
                  checking it (an existing folder of yours in your home folder or on a Windows
                  drive, not holding MiA's data); {"dir": ""} goes back to .env or data/projects
  GET  /disk      the space MiA's images take: {"images": [{"name", "size"}], "ollama": bytes or 0}
  POST /cleanup   {"do": "ollama-program"} removes Ollama's image while Ollama is off;
                  {"do": "stop"} stops all of MiA (./mia up starts it again)

It runs Docker Compose with MiA's own compose files (COMPOSE_FILE, set by ./mia) in MiA's folder,
mounted read-only at the same path as on the PC, so the folders the services use are the same.
"""
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOSTS = {"control:8080", "127.0.0.1:8080"}
MIA_DIR = os.environ.get("MIA_DIR", "/mia").rstrip("/")
HOME = os.environ.get("MIA_HOME", "").rstrip("/")  # your home folder on this PC, from ./mia
BASE_ENV = {k: v for k, v in os.environ.items() if k != "MIA_PROJECTS_DIR"}
ollama = {"busy": False, "on": None, "error": "", "line": ""}
projects = {"busy": False, "error": ""}
lock = threading.Lock()
_cache = {}  # name -> (checked at, answer)


def cached(name, seconds, compute):
    hit = _cache.get(name)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    answer = compute()
    _cache[name] = (time.time(), answer)
    return answer


def run(*args, env=None, timeout=60):
    return subprocess.run(list(args), env=env or BASE_ENV, capture_output=True, text=True, timeout=timeout)


def compose(args, state, env=None):
    """Run docker compose; keeps the last line of output in state as progress."""
    proc = subprocess.Popen(["docker", "compose", "--progress", "plain", *args], env=env or BASE_ENV, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    last = []
    for line in proc.stdout:
        line = line.strip()
        if line:
            last = (last + [line])[-5:]
            state["line"] = line[:200]
    if proc.wait():
        raise RuntimeError(" / ".join(last)[-400:] or f"docker compose failed ({proc.returncode})")


# --- Ollama -----------------------------------------------------------------------------
OLLAMA_ENV = {**BASE_ENV, "COMPOSE_PROFILES": "local"}


def downloaded():
    """Whether the Ollama image is on this PC already."""
    def check():
        try:
            config = run("docker", "compose", "config", "--format", "json", env=OLLAMA_ENV)
            image = json.loads(config.stdout)["services"]["ollama"]["image"]
            return run("docker", "image", "inspect", image).returncode == 0
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            return False
    return cached("downloaded", 60, check)


def ollama_worker():
    """Bring Ollama to the last state asked for; a switch while it works is done right after."""
    while True:
        on = ollama["on"]
        try:
            if on:
                compose(["up", "--detach", "--no-deps", "--no-build", "ollama"], ollama, OLLAMA_ENV)
            else:
                compose(["rm", "--stop", "--force", "ollama"], ollama, OLLAMA_ENV)
            error = ""
        except (OSError, RuntimeError) as e:
            error = str(e)
        with lock:
            if ollama["on"] == on:
                ollama.update(busy=False, error=error, line="")
                _cache.pop("downloaded", None)
                return


# --- the projects folder ------------------------------------------------------------------
FOLDER = re.compile(r"/[\w .,+@()-]+(/[\w .,+@()-]+)*")


def projects_dir():
    """The folder on this PC that the Workspace has as /projects now."""
    def check():
        ids = run("docker", "compose", "ps", "-q", "workspace").stdout.split()
        if not ids:
            return ""
        fmt = '{{range .Mounts}}{{if eq .Destination "/projects"}}{{.Source}}{{end}}{{end}}'
        return run("docker", "inspect", "-f", fmt, ids[0]).stdout.strip()
    return cached("projects_dir", 15, check)


def check_folder(folder):
    """Why folder cannot be the projects folder, or None. Allowed: an existing folder of yours in
    your home folder or on a Windows drive (/mnt/c/...), that is not MiA's folder or holds it."""
    if not FOLDER.fullmatch(folder) or "/../" in folder + "/" or "/./" in folder + "/":
        return "Give the full path of a folder, for example /home/you/Projects."
    inside = lambda a, b: a == b or a.startswith(b + "/")  # noqa: E731 - a folder a is b or in b
    if not ((HOME and inside(folder, HOME) and folder != HOME) or re.match(r"/mnt/[a-z]/.+", folder)):
        return f"Pick a folder inside your home folder ({HOME or '/home/you'}/...) or on a Windows drive (/mnt/c/...)."
    if inside(folder, MIA_DIR) or inside(MIA_DIR, folder):
        return "Pick a folder outside MiA's own folder (which holds your keys)."
    # Whether it exists and is yours, seen by Docker on this PC (a bind mount fails if it does not exist)
    try:
        r = run("docker", "run", "--rm", "--network", "none", "--user", os.environ.get("MIA_UID", "1000"),
                "--mount", f"type=bind,source={folder},target=/check,readonly", "--entrypoint", "stat",
                "miassistant-control", "-c", "%u", "/check")
    except (OSError, subprocess.SubprocessError) as e:
        return f"Could not check the folder: {e}"
    if r.returncode != 0:
        return f"There is no folder {folder} on this PC."
    if r.stdout.strip() != os.environ.get("MIA_UID", "1000"):
        return f"The folder {folder} does not belong to you."
    return None


def projects_worker(folder):
    env = dict(BASE_ENV, MIA_PROJECTS_DIR=folder) if folder else BASE_ENV
    try:
        compose(["up", "--detach", "--no-deps", "--no-build", "workspace"], {}, env)
        error = ""
    except (OSError, RuntimeError) as e:
        error = str(e)
    with lock:
        projects.update(busy=False, error=error)
        _cache.pop("projects_dir", None)


# --- cleaning up --------------------------------------------------------------------------
def service_images():
    """service -> image, from MiA's compose files."""
    config = json.loads(run("docker", "compose", "config", "--format", "json", env=OLLAMA_ENV).stdout)
    return {name: svc.get("image", "") for name, svc in config["services"].items()}


def to_bytes(text):
    """Docker's sizes, such as 8.56GB or 756MB, in bytes."""
    m = re.fullmatch(r"([\d.]+)\s*([kMGT]?)B", text.strip())
    return int(float(m.group(1)) * 1000 ** " kMGT".index(m.group(2) or " ")) if m else 0


def disk():
    def check():
        try:
            images = service_images()
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            return {"images": [], "ollama": 0}
        out = []
        for service, image in sorted(images.items()):
            # The space on disk (with Docker's containerd store, inspect gives the smaller download size)
            size = run("docker", "image", "ls", "--format", "{{.Size}}", image).stdout.split()
            if size:
                out.append({"name": service, "image": image, "size": to_bytes(size[0])})
        return {"images": out, "ollama": next((i["size"] for i in out if i["name"] == "ollama"), 0)}
    return cached("disk", 30, check)


def cleanup(action):
    """Returns (status, answer)."""
    if action == "ollama-program":
        if run("docker", "compose", "ps", "-q", "ollama", env=OLLAMA_ENV).stdout.strip() or ollama["busy"]:
            return 409, {"error": "Switch off models on this PC first."}
        r = run("docker", "image", "rm", service_images()["ollama"])
        _cache.pop("disk", None)
        _cache.pop("downloaded", None)
        return (200, {"ok": True}) if r.returncode == 0 else (400, {"error": (r.stderr or r.stdout).strip()[:300]})
    if action == "stop":
        # After answering: the others first, then this container itself (Docker finishes that stop).
        def stop():
            others = [name for name in service_images() if name != "control"]
            run("docker", "compose", "stop", *others, env=OLLAMA_ENV, timeout=180)
            run("docker", "compose", "stop", "control", env=OLLAMA_ENV, timeout=60)
        threading.Timer(1, stop).start()
        return 202, {"ok": True}
    return 404, {"error": "not found"}


# --- HTTP ------------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        return (self.headers.get("Host") or "").lower() in HOSTS

    def do_GET(self):
        if self.path == "/health":
            return self.send(200, {"ok": True})
        if self.path == "/ollama" and self.allowed():
            return self.send(200, {**ollama, "downloaded": downloaded()})
        if self.path == "/projects" and self.allowed():
            return self.send(200, {**projects, "dir": projects_dir()})
        if self.path == "/disk" and self.allowed():
            return self.send(200, disk())
        self.send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(min(length, 5000)) or b"{}")
        except ValueError:
            data = None
        if self.path not in ("/ollama", "/projects", "/cleanup") or not self.allowed() or not isinstance(data, dict):
            return self.send(404, {"error": "not found"})
        if self.path == "/cleanup":
            return self.send(*cleanup(str(data.get("do", ""))))
        if self.path == "/ollama":
            with lock:
                ollama.update(on=data.get("on") is True, error="")
                if not ollama["busy"]:
                    ollama["busy"] = True
                    threading.Thread(target=ollama_worker, daemon=True).start()
            return self.send(202, ollama)
        folder = str(data.get("dir") or "").strip().rstrip("/")
        problem = check_folder(folder) if folder else None
        if problem:
            return self.send(400, {"error": problem})
        with lock:
            if projects["busy"]:
                return self.send(409, {"error": "The Workspace is being restarted already. Try again in a moment."})
            projects.update(busy=True, error="")
        threading.Thread(target=projects_worker, args=(folder,), daemon=True).start()
        self.send(202, projects)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    server.daemon_threads = True
    print("control listening on :8080", flush=True)
    server.serve_forever()
