FROM codercom/code-server:4.150.0

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      git openssh-client curl jq ripgrep make build-essential python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*

# Installed outside /home/coder, so the saved home folder cannot hide them.
#   Continue: chat, inline edit and tab autocomplete
#   Cline: agent that plans, edits files, runs commands and commits
#   Git Graph: history, branches and commits
RUN mkdir -p /opt/mia/extensions \
 && code-server --extensions-dir /opt/mia/extensions \
      --install-extension Continue.continue \
      --install-extension saoudrizwan.claude-dev \
      --install-extension mhutchie.git-graph \
 && chown -R coder:coder /opt/mia

COPY --chmod=0755 entrypoint.sh /opt/mia/
COPY configure.py settings.json /opt/mia/

USER coder
WORKDIR /home/coder/projects
ENTRYPOINT ["/opt/mia/entrypoint.sh"]
