# MiA Workspace: the Workspace page (projects, files, git) with the OpenCode chat inside.
# OpenCode uses the models of MiA through the hub; this container has no API keys.
FROM node:22-bookworm-slim
# git and ssh for the projects; the rest is for what the chat builds and runs (compilers, Python)
RUN apt-get update && apt-get install -y --no-install-recommends \
      git openssh-client curl ca-certificates ripgrep jq make build-essential python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*
# Pinned: a new version is a deliberate change here (see the releases of github.com/anomalyco/opencode).
RUN npm install -g @opencode/cli@2.7.0 && npm cache clean --force && opencode --version
# MiA runs as your own user number, which the image does not know; ssh and ssh-keygen need a
# user with /home/mia as home. The start script adds it (the image's "node" user would take 1000).
# /etc/passwd is writable for that, so no program may gain rights (setuid removed; compose also
# sets no-new-privileges), or an entry added there could be used to become root.
RUN userdel node && chmod 666 /etc/passwd \
 && { find / -xdev -type f -perm /6000 -exec chmod a-s {} + 2>/dev/null || true; }
COPY --chmod=0755 entrypoint.sh /usr/local/bin/mia-workspace
COPY server.mjs index.html workspace.js git-setup.sh /opt/mia/
ENTRYPOINT ["mia-workspace"]
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s \
  CMD curl -fsS -H "Host: localhost:${MIA_WORKSPACE_PORT:-8444}" http://127.0.0.1:8080/mia-health >/dev/null
