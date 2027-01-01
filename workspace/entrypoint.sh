#!/bin/sh
# Starts the Workspace: git settings, OpenCode's settings from the hub, then the Workspace server,
# which starts OpenCode in the open project. Runs at every start of the container.
# ~/.config/opencode/opencode.jsonc comes from the hub and is rewritten while its first line is
# "// mia:managed"; delete that line to edit the file yourself.
set -eu

# A user entry for your user number, with /home/mia as home (ssh and ssh-keygen look it up)
getent passwd "$(id -u)" >/dev/null || echo "mia:x:$(id -u):$(id -g):MiA:$HOME:/bin/sh" >> /etc/passwd

# shellcheck disable=SC1091 # workspace/git-setup.sh, copied into the image
. /opt/mia/git-setup.sh

conf="$HOME/.config/opencode/opencode.jsonc"
mkdir -p "$(dirname "$conf")"
if [ ! -f "$conf" ] || head -n 1 "$conf" | grep -q '^// mia:managed'; then
  i=0
  until curl -fsS http://hub:8080/setup/opencode.jsonc -o "$conf.tmp"; do
    i=$((i + 1)); [ "$i" -lt 15 ] || { echo "workspace: the hub is not reachable, chat settings not changed"; break; }
    sleep 2
  done
  [ -s "$conf.tmp" ] && mv "$conf.tmp" "$conf" && echo "workspace: chat configured"
  rm -f "$conf.tmp"
fi

exec node /opt/mia/server.mjs
