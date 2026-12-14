#!/bin/sh
# Prepares the saved home folder, configures the AI extensions, starts code-server.
set -eu
: "${HOME:=/home/coder}"

mkdir -p "$HOME/.local/share/code-server/User" "$HOME/projects"

[ -n "${GIT_USER_NAME:-}" ] && git config --global user.name "$GIT_USER_NAME"
[ -n "${GIT_USER_EMAIL:-}" ] && git config --global user.email "$GIT_USER_EMAIL"
git config --global init.defaultBranch main
git config --global --replace-all safe.directory '*'

# Editor settings are copied once; after that they are yours.
settings="$HOME/.local/share/code-server/User/settings.json"
[ -f "$settings" ] || cp /opt/mia/settings.json "$settings"

python3 /opt/mia/configure.py

if [ "${MIA_IDE_AUTH:-none}" = password ] && [ -z "${PASSWORD:-}" ]; then
  echo "MIA_IDE_AUTH=password needs MIA_IDE_PASSWORD in .env" >&2
  exit 1
fi

exec /usr/bin/entrypoint.sh \
  --bind-addr 0.0.0.0:8080 \
  --auth "${MIA_IDE_AUTH:-none}" \
  --disable-telemetry \
  --disable-update-check \
  --extensions-dir /opt/mia/extensions \
  "$HOME/projects"
