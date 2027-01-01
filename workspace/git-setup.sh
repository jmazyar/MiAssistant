# shellcheck shell=sh
# Git settings of the Workspace; its start script reads this file at every start.
# Commits use GIT_USER_NAME and GIT_USER_EMAIL from .env. Until those are filled in, a
# placeholder is used so that commits work; it is replaced once they are set.
if [ -n "${GIT_USER_NAME:-}" ]; then
  git config --global user.name "$GIT_USER_NAME"
elif ! git config --global user.name >/dev/null; then
  git config --global user.name "MiA user"
fi
if [ -n "${GIT_USER_EMAIL:-}" ]; then
  git config --global user.email "$GIT_USER_EMAIL"
elif ! git config --global user.email >/dev/null; then
  git config --global user.email "mia@localhost"
fi
git config --global init.defaultBranch main
git config --global --replace-all safe.directory '*'
# ssh for git (also when the chat runs git): never wait for a question nobody can answer
git config --global core.sshCommand "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new"
