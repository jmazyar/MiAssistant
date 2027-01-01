#!/bin/sh
# Tests MiA in Docker; GitHub runs this for every change (.github/workflows/test.yml).
#   tests/run.sh             start MiA with ./mia up, run all tests, stop and remove the test parts
#   tests/run.sh SHOTS_DIR   the same, then take the README screenshots (manager, workspace) into SHOTS_DIR
# shellcheck disable=SC2016 # the checks in single quotes are run by sh -c on purpose
set -eu
cd "$(dirname "$0")/.."
shots=${1:-}
work=$(mktemp -d)
failed=0

cleanup() {
  ./mia down >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

# note LEVEL TITLE TEXT: on GitHub, shown on the page of the run (readable without signing in)
note() {
  [ -n "${GITHUB_ACTIONS:-}" ] || return 0
  printf '::%s title=%s::%s\n' "$1" "$2" "$(printf '%s\n' "$3" | tail -n 40 | tr -d '\r' | awk 'BEGIN { ORS = "%0A" } { gsub(/%/, "%25"); print }')"
}
wait_for() {  # URL: wait until it answers
  i=0
  until curl -fs -o /dev/null "$1"; do
    i=$((i + 1))
    if [ "$i" -ge 150 ]; then
      echo "$1 did not answer" >&2
      docker compose ps -a
      for s in hub workspace control; do note error "$1 did not answer: log of $s" "$(docker compose logs --no-log-prefix --tail 40 "$s" 2>&1)"; done
      return 1
    fi
    sleep 2
  done
}
step() { printf '\n== %s\n' "$1"; }
expect() {  # NAME COMMAND...: run a check and report it
  name=$1; shift
  if "$@" >/dev/null 2>&1; then echo "ok    $name"; else echo "FAIL  $name"; note error "FAIL" "$name"; failed=1; fi
}

step "Start MiA"
if ! ./mia up > "$work/up.log" 2>&1; then
  cat "$work/up.log"
  note error "./mia up failed" "$(cat "$work/up.log")"
  exit 1
fi
cat "$work/up.log"
wait_for http://localhost:8440/health
wait_for http://localhost:8444/mia-health

step "Model lists"
python3 tests/test_hub.py catalog - || failed=1

step "Manager and gateway"
python3 tests/test_hub.py base http://localhost:8440 || failed=1

step "Workspace page"
expect "Workspace answers without a password" sh -c 'curl -fsS http://localhost:8444/ | grep -q "<title>MiA Workspace</title>"'
expect "Workspace script is served" curl -fsS -o /dev/null http://localhost:8444/workspace.js
expect "Workspace refuses other host names" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "Host: evil.example:8444" http://localhost:8444/)" = 403 ]'
expect "Workspace refuses other websites" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "Origin: https://evil.example" http://localhost:8444/api/info)" = 403 ]'
expect "Workspace changes need the X-Mia header" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -X POST -d "{}" http://localhost:8444/api/new)" = 403 ]'
expect "Workspace may not be framed" sh -c 'curl -sI http://localhost:8444/ | grep -qi "frame-ancestors .none."'
expect "Workspace runs as you, not root" sh -c '[ "$(docker compose exec -T workspace id -u)" = "$(id -u)" ]'
expect "chat config comes from the hub" sh -c 'docker compose exec -T workspace head -n 1 /home/mia/.config/opencode/opencode.jsonc | grep -q "mia:managed"'
expect "new repositories start on main" sh -c '[ "$(docker compose exec -T workspace git config --global init.defaultBranch)" = main ]'
expect "./mia needs no .env and creates none" [ ! -e .env ]
expect "commits use the name from git on this PC" sh -c '[ "$(docker compose exec -T workspace git config --global user.name)" = "MiA Test" ]'

step "Chat (OpenCode)"
expect "chat answers without a password" curl -fsS -o /dev/null http://localhost:8445/api/info
expect "chat page is served" sh -c 'curl -fsS http://localhost:8445/ | grep -qi "<html"'
expect "chat may be shown only in the Workspace" sh -c 'curl -sI http://localhost:8445/ | grep -i "content-security-policy" | grep -q "frame-ancestors .self. http://localhost:8444"'
expect "chat refuses other host names" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "Host: evil.example:8445" http://localhost:8445/api/info)" = 403 ]'
expect "chat refuses other websites" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "Origin: https://evil.example" http://localhost:8445/api/info)" = 403 ]'
expect "chat refuses live updates from other websites" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "Origin: https://evil.example" -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" http://localhost:8445/)" = 403 ]'

step "Projects, files and git in the Workspace"
# The folder OpenCode works in (its process's current folder)
chat_cwd() { docker compose exec -T workspace sh -c 'for p in /proc/[0-9]*; do tr "\0" " " < $p/cmdline 2>/dev/null | grep -q "[o]pencode serve" && readlink $p/cwd; done' | tr -d '\r' | sort -u; }
expect "file actions need a project first" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8444/api/status)" = 409 ]'
expect "new project" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"name\": \"demo-app\"}" http://localhost:8444/api/new >/dev/null'
expect "bad project names are refused" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "X-Mia: 1" -d "{\"name\": \"../x\"}" http://localhost:8444/api/new)" = 400 ]'
expect "the project is in data/projects" test -d data/projects/demo-app/.git
cwd=$(chat_cwd); expect "the chat works in the open project" [ "$cwd" = /projects/demo-app ]
wait_for http://localhost:8444/mia-health
printf 'hello\n' > data/projects/demo-app/hello.txt
expect "new files are listed as changes" sh -c 'curl -fsS http://localhost:8444/api/status | grep -q "\"path\":\"hello.txt\",\"code\":\"U\""'
expect "file tree" sh -c 'curl -fsS "http://localhost:8444/api/tree?path=" | grep -q "hello.txt"'
expect "file view" sh -c 'curl -fsS "http://localhost:8444/api/file?path=hello.txt" | grep -q "hello"'
expect "no way out of the project" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:8444/api/tree?path=../..")" = 403 ]'
expect "only pictures are served raw" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:8444/api/raw?path=hello.txt")" = 415 ]'
expect "stage" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"paths\": [\"hello.txt\"]}" http://localhost:8444/api/stage >/dev/null && curl -fsS http://localhost:8444/api/status | grep -q "\"staged\":\[{\"path\":\"hello.txt\""'
expect "diff of a staged file" sh -c 'curl -fsS "http://localhost:8444/api/diff?path=hello.txt&staged=1" | grep -q "+hello"'
expect "commit" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"message\": \"First commit\"}" http://localhost:8444/api/commit >/dev/null'
expect "history shows the commit" sh -c 'curl -fsS http://localhost:8444/api/log | grep -q "First commit"'
expect "the commit is yours" sh -c '[ "$(git -C data/projects/demo-app log -1 --format=%an)" = "MiA Test" ]'
expect "push without a remote explains what to do" sh -c 'curl -s -H "X-Mia: 1" -X POST http://localhost:8444/api/push | grep -q "no remote"'
expect "file:// remotes are refused" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "X-Mia: 1" -d "{\"url\": \"file:///etc\"}" http://localhost:8444/api/remote)" = 400 ]'
expect "clone a repository" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"url\": \"https://github.com/octocat/Hello-World.git\"}" http://localhost:8444/api/clone >/dev/null'
expect "the clone tracks its remote" sh -c 'curl -fsS http://localhost:8444/api/status | grep -q "\"upstream\":\"origin/"'
expect "other git transports are refused" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "X-Mia: 1" -d "{\"url\": \"ext::sh -c touch% /tmp/pwned\"}" http://localhost:8444/api/clone)" = 400 ]'
expect "SSH key for GitHub" sh -c 'curl -fsS -H "X-Mia: 1" -X POST http://localhost:8444/api/ssh-key | grep -q "ssh-ed25519 "'
expect "the SSH key stays in data/workspace" test -f data/workspace/.ssh/id_ed25519
expect "open a project again" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"project\": \"demo-app\"}" http://localhost:8444/api/open | grep -q demo-app'
wait_for http://localhost:8444/mia-health
# Something to see in the screenshot: a change not yet committed
printf '# Demo app\n\nMade with MiA.\n' > data/projects/demo-app/README.md

step "Open a folder inside a folder"
mkdir -p data/projects/work/client-api && git -C data/projects/work/client-api init -q
expect "browse the projects folder" sh -c 'curl -fsS "http://localhost:8444/api/browse?path=" | grep -q "\"name\":\"work\""'
expect "browse a folder in it" sh -c 'curl -fsS "http://localhost:8444/api/browse?path=work" | grep -q "\"name\":\"client-api\",\"git\":true"'
expect "no browsing out of the projects folder" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:8444/api/browse?path=work/../..")" = 404 ]'
expect "open the folder" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"project\": \"work/client-api\"}" http://localhost:8444/api/open | grep -q "work/client-api"'
wait_for http://localhost:8444/mia-health
cwd=$(chat_cwd); expect "the chat works in that folder" [ "$cwd" = /projects/work/client-api ]
expect "its git status" sh -c 'curl -fsS http://localhost:8444/api/status | grep -q "\"git\":true"'
expect "open demo-app again" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"project\": \"demo-app\"}" http://localhost:8444/api/open | grep -q demo-app'
wait_for http://localhost:8444/mia-health
rm -rf data/projects/work

step "Remove a project"
expect "new project to remove" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"name\": \"old-app\"}" http://localhost:8444/api/new >/dev/null'
wait_for http://localhost:8444/mia-health
printf 'draft\n' > data/projects/old-app/notes.txt
expect "it warns about work that is not committed" sh -c 'curl -fsS "http://localhost:8444/api/project-check?name=old-app" | grep -q "\"changes\":1"'
expect "removing needs the name typed" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "X-Mia: 1" -d "{\"name\": \"old-app\", \"confirm\": \"yes\"}" http://localhost:8444/api/remove)" = 400 ] && test -d data/projects/old-app'
expect "remove the project" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"name\": \"old-app\", \"confirm\": \"old-app\"}" http://localhost:8444/api/remove >/dev/null && ! test -e data/projects/old-app'
expect "no way to remove outside the projects" sh -c '[ "$(curl -s -o /dev/null -w "%{http_code}" -H "X-Mia: 1" -d "{\"name\": \"..\", \"confirm\": \"..\"}" http://localhost:8444/api/remove)" = 404 ] && test -d data/projects'
wait_for http://localhost:8444/mia-health
expect "the other projects stay" test -d data/projects/demo-app/.git
expect "open demo-app again" sh -c 'curl -fsS -H "X-Mia: 1" -d "{\"project\": \"demo-app\"}" http://localhost:8444/api/open | grep -q demo-app'
wait_for http://localhost:8444/mia-health

step "Another projects folder, chosen in the manager"
mine="$HOME/mia-test-projects"
rm -rf "$mine"; mkdir -p "$mine/my-repo" && git -C "$mine/my-repo" init -q
# info_has NAME: the Workspace lists the project NAME (after its restart)
info_has() { i=0; until curl -fs http://localhost:8444/api/info 2>/dev/null | grep -q "\"$1\""; do i=$((i + 1)); [ "$i" -lt 60 ] || return 1; sleep 2; done; }
expect "use a folder of your own" sh -c "curl -fsS -H 'X-Mia: 1' -H 'Content-Type: application/json' -d '{\"dir\": \"$mine\"}' http://localhost:8440/api/projects | grep -q '\"ok\": true'"
expect "the Workspace shows its projects" info_has my-repo
expect "the choice is kept for ./mia up" grep -q "\"projects_dir\": \"$mine\"" data/hub/settings.json
expect "back to data/projects" sh -c "curl -fsS -H 'X-Mia: 1' -H 'Content-Type: application/json' -d '{\"dir\": \"\"}' http://localhost:8440/api/projects | grep -q '\"ok\": true'"
expect "the Workspace shows data/projects again" info_has demo-app
wait_for http://localhost:8444/mia-health
rm -rf "$mine"

not_yours=$(find data -not -user "$(id -u)" 2>/dev/null | head -n 10)
expect "data folder belongs to you" [ -z "$not_yours" ]
[ -z "$not_yours" ] || { listing=$(echo "$not_yours" | xargs ls -ld); echo "$listing"; note error "Not yours in data" "$listing"; }
echo "workspace log:"; docker compose logs --no-log-prefix --tail 15 workspace
note notice "Workspace log" "$(docker compose logs --no-log-prefix --tail 15 workspace 2>&1)"

step "What the AI in the chat may do"
expect "it may use the models" sh -c "docker compose exec -T workspace curl -fsS -H 'Authorization: Bearer sk-miassistant' http://hub:8080/v1/models"
expect "it may not change the manager" sh -c "[ \"\$(docker compose exec -T workspace curl -s -o /dev/null -w '%{http_code}' -X POST -H 'X-Mia: 1' -H 'Host: localhost:8440' -d '{\"on\": true}' http://hub:8080/api/local)\" = 404 ]"
expect "it cannot read the API keys" sh -c "! docker compose exec -T workspace test -e /data/settings.json"
expect "it cannot reach control (which can use Docker)" sh -c "! docker compose exec -T workspace curl -s -m 3 http://control:8080/health"

step "control"
expect "control runs as you, not root" sh -c '[ "$(docker compose exec -T control id -u)" = "$(id -u)" ]'
expect "control has no port on this PC" sh -c '[ -z "$(docker compose port control 8080 2>/dev/null)" ]'
expect "control has no internet" sh -c '! docker compose exec -T control python3 -c "import urllib.request; urllib.request.urlopen(\"https://github.com\", timeout=5)"'
expect "control answers the hub" sh -c '[ "$(docker compose exec -T hub python3 -c "import urllib.request; print(urllib.request.urlopen(\"http://control:8080/ollama\").status)")" = 200 ]'
expect "control can read MiA's compose files" sh -c 'docker compose exec -T control docker compose config --services | grep -qx control'

step "./mia"
expect "Ollama is not started while local models are off" sh -c '[ -z "$(docker ps -q --filter label=com.docker.compose.service=ollama)" ]'
expect "Ollama is added when local models are on" sh -c 'COMPOSE_PROFILES=local docker compose config --services | grep -qx ollama'
expect "MIA_GPU must be cpu, nvidia, amd or intel" sh -c 'MIA_GPU=other ./mia status; [ $? -eq 2 ]'

step "Models on this PC, switched on in the manager"
python3 tests/test_hub.py local http://localhost:8440 || failed=1
echo "control log:"; docker compose logs --no-log-prefix --tail 10 control
expect "Ollama is gone again" sh -c '[ -z "$(docker ps -q --filter label=com.docker.compose.service=ollama)" ]'
not_yours=$(find data -not -user "$(id -u)" 2>/dev/null | head -n 10)
expect "downloaded models belong to you" [ -z "$not_yours" ]
[ -z "$not_yours" ] || { listing=$(echo "$not_yours" | xargs ls -ld); echo "$listing"; note error "Not yours in data" "$listing"; }

if [ -n "$shots" ]; then
  step "Screenshots"
  mkdir -p "$shots"
  docker run --rm --network host --ipc=host --user "$(id -u):$(id -g)" -e HOME=/tmp -e NODE_PATH=/tmp/node_modules \
    -v "$PWD/tests/screenshots.cjs:/screenshots.cjs:ro" -v "$(cd "$shots" && pwd):/out" \
    mcr.microsoft.com/playwright:v1.66.1-noble \
    sh -c 'cd /tmp && npm install --silent --no-save playwright@1.66.1 && node /screenshots.cjs /out' || failed=1
fi

step "./mia remove"
expect "answering no removes nothing" sh -c 'printf "n\n" | ./mia remove | grep -q "Nothing removed" && [ -n "$(docker compose ps -q hub)" ]'
expect "Stop MiA from the manager" sh -c 'curl -fsS -H "X-Mia: 1" -H "Content-Type: application/json" -d "{}" http://localhost:8440/api/cleanup/stop | grep -q "\"ok\": true"'
i=0; while [ -n "$(docker compose ps -q)" ] && [ "$i" -lt 60 ]; do i=$((i + 1)); sleep 2; done
expect "everything is stopped" sh -c '[ -z "$(docker compose ps -q)" ] && [ -n "$(docker compose ps -aq hub)" ]'
# Yes to the containers and images, no to the models and settings, and keep the projects
printf 'y\nn\nn\nkeep\n' | ./mia remove > "$work/remove.log" 2>&1 || { cat "$work/remove.log"; failed=1; }
expect "no MiA containers are left" sh -c '[ -z "$(docker ps -aq --filter label=com.docker.compose.project=miassistant)" ]'
expect "no MiA images are left" sh -c '[ -z "$(docker images -q "miassistant-*")" ] && [ -z "$(docker images -q ollama/ollama)" ]'
expect "settings and projects are kept when asked to" sh -c 'test -f data/hub/settings.json && test -d data/projects/demo-app/.git'
expect "projects are deleted only after typing delete" grep -q "Projects kept" "$work/remove.log"

step "Result"
if [ "$failed" = 0 ]; then echo "All tests passed."; else echo "Some tests failed."; exit 1; fi
