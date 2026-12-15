# MiA

**An AI coding workspace.** VS Code in your browser with an AI agent that writes code, runs
commands and commits to git, plus a chat about your code. You can also use it from your own
VS Code. It works with free online AI models, so it needs no powerful hardware. Everything
runs in Docker: nothing is installed on your computer.

Works on Windows (WSL2) and Linux.

![The MiA manager: connect a free AI model](docs/screenshots/manager-light.png)

## Contents

- [Get started](#get-started)
- [Working in the browser IDE](#working-in-the-browser-ide)
- [Using your own VS Code](#using-your-own-vs-code)
- [Models on this PC (optional)](#models-on-this-pc-optional)
- [Commands](#commands)
- [Settings](#settings)
- [What is kept](#what-is-kept)
- [Memory use](#memory-use)
- [How it works](#how-it-works)
- [Troubleshooting](#troubleshooting)

---

## Get started

**You need:** Docker with Docker Compose, and a browser.

**1. Start MiA** from this folder, in a WSL or Linux terminal:

```sh
./mia up
```

The first start takes a few minutes to download and build. When it is done, the
**manager** opens in your browser at http://localhost:8440.

**2. Connect a free AI model.** Open one provider's website, create a free key, paste it
into the manager and click **Connect**. The manager checks the key with the provider. One
provider is enough.

| Provider | Free? | Good to know | Get a key |
| --- | --- | --- | --- |
| **Ollama Cloud** (recommended) | Free account | Large coding models. Usage limits reset every few hours. | https://ollama.com/settings/keys |
| **Google Gemini** | Free tier | Google may use your prompts to improve its products. | https://aistudio.google.com/apikey |
| **OpenRouter** | 50 free requests a day | Also sells Qwen3-Coder 30B, about $0.15 / $0.60 per million tokens in / out. | https://openrouter.ai/keys |

**3. Choose the model.** Leave it on **Automatic** (the first connected model) or pick one
and click **Test**. The choice applies immediately, also in open chats, in both the browser
IDE and your own VS Code.

**4. Start coding.** Click **Open the IDE** (http://localhost:8443), or follow the tab
**In your own VS Code** in the manager (see below).

The manager has a light and a dark theme: use **Auto / Light / Dark** at the top. The browser
IDE follows your Windows light or dark setting.

| Light | Dark |
| --- | --- |
| ![Manager in the light theme](docs/screenshots/manager-light.png) | ![Manager in the dark theme](docs/screenshots/manager-dark.png) |

## Working in the browser IDE

| To… | Use |
| --- | --- |
| Have a task done for you | **Cline** (robot icon on the left). Describe the task, for example *"add input validation to the signup form and a test"*. It shows each change and asks before running commands. |
| Ask about your code | **Continue** (Continue icon on the left). Select code and press **Ctrl+I** to have it changed. |
| Commit | **Source Control** on the left, or ask Cline to *"commit the changes"*. **Git Graph** shows the history. |

Your code stays in your own folder, shown in the IDE as **projects**. By default this is
`./projects`. To work on existing repositories, set `MIA_PROJECTS_DIR` in `.env` (for
example `/home/you/Projects`) and run `./mia up`.

**Tips**
- In Edge or Chrome, **⋯ › Apps › Install this site as an app** on the IDE tab gives it its own window.
- To push over SSH, run `ssh-keygen` in the IDE terminal and add the public key to GitHub or GitLab.

## Using your own VS Code

MiA must be running (`./mia up`). Your VS Code then uses the model chosen in the
manager, just like the browser IDE. The manager shows the same steps, with copy buttons, in
section 3 under **In your own VS Code**:

![Section 3 of the manager: In your own VS Code](docs/screenshots/own-vscode.png)

**Cline:** install the **Cline** extension and open its settings (gear icon). Set:

| Setting | Value |
| --- | --- |
| API Provider | `LiteLLM` |
| Base URL | `http://localhost:8440` |
| API Key | `sk-miassistant` |
| Model | `mia` |

**Continue:** install the **Continue** extension. Download `config.yaml` from the manager
(link in section 3, or http://localhost:8440/setup/continue.yaml) and save it as:

- Windows: `%USERPROFILE%\.continue\config.yaml`
- Linux, or VS Code connected to WSL (Remote - WSL, extensions run inside WSL): `~/.continue/config.yaml`

Then reload VS Code. Chat uses the model `mia`. Tab autocomplete uses `mia-autocomplete`
through `http://localhost:8440/ollama/` and only works when models on this PC are on.

**Any other OpenAI-compatible tool:** base URL `http://localhost:8440/v1`, key
`sk-miassistant` (set by `MIA_GATEWAY_KEY`), model `mia`.

> **Privacy:** online models receive the code you send them, and free tiers may use it for
> training. Do not send code you are not allowed to share. Local models keep your code on your PC.

## Models on this PC (optional)

Local models need no account and keep your code on your PC, but they need a lot of memory
and are slow without a strong GPU. On a laptop, online models work much better.

Turn them on with the switch in section 4 of the manager. Then you can pick the
tab-autocomplete model, download models and delete them (one by one, or **Delete all**).
Downloaded chat models appear in the model list in section 2.

![Section 4 of the manager: Models on this PC](docs/screenshots/local-models.png)

Suggested downloads:

| Model | Size | Use |
| --- | --- | --- |
| `qwen2.5-coder:1.5b` | 1 GB | Tab autocomplete |
| `qwen3:4b` | 2.5 GB | Small chat model |
| `qwen3:8b` | 5 GB | Chat and agent |
| `gemma4:12b` | 8 GB | Chat and agent with tool use; needs `MIA_LOCAL_MEMORY=12g` in `.env` |
| `qwen3-coder:30b` | 19 GB | Needs 24 GB of memory |

You can also download any other Ollama model by name. Turning the switch off unloads the
models from memory immediately; Ollama then stays idle (about 300 MB). Local models are
limited to 8 GB of memory and processor cores 0–3 (`MIA_LOCAL_MEMORY`, `MIA_LOCAL_CORES`, `MIA_LOCAL_THREADS` in `.env`)
so your computer stays usable. With a graphics card, set `MIA_GPU` to `nvidia`, `amd` or `intel`.

## Commands

| Command | What it does |
| --- | --- |
| `./mia up` | Start, or apply changes made in `.env`, and open the manager |
| `./mia down` | Stop (everything in `data` is kept) |
| `./mia open` | Open the manager |
| `./mia status` | Show what is running |
| `./mia logs` | Follow the logs (`./mia logs hub`, `ide` or `ollama` for one service) |
| `./mia update` | Rebuild with the newest extensions and security fixes |
| `./mia clean` | Delete all downloaded local models (asks first) |
| `./mia backup` | Save keys, choices and IDE settings to a `.tar.gz` in `./backups` |

## Settings

Keys, the model choice and local models are set in the manager, not in `.env`. `.env` is
created on the first start from [.env.example](.env.example), where every setting is explained.

| Setting | Meaning |
| --- | --- |
| `MIA_PROJECTS_DIR` | Folder with your code (default `./projects`) |
| `GIT_USER_NAME`, `GIT_USER_EMAIL` | Name and email for commits |
| `MIA_GPU` | `cpu` (default), `nvidia`, `amd` or `intel` for local models |
| `MIA_LOCAL_MEMORY`, `MIA_LOCAL_CORES`, `MIA_LOCAL_THREADS` | Memory, processor cores and threads local models may use (`8g`, `0-3`, `4`) |
| `OLLAMA_CONTEXT_LENGTH` | How much text a local model reads at once |
| `MIA_CLOUD_OLLAMA`, `MIA_CLOUD_GEMINI` | Online provider options (see [.env.example](.env.example)) |
| `MIA_HUB_PORT`, `MIA_PORT` | Ports of the manager (8440) and the IDE (8443) |
| `MIA_IDE_AUTH`, `MIA_IDE_PASSWORD` | Password protection for the IDE |
| `MIA_GATEWAY_KEY` | Key other tools use to reach the models (default `sk-miassistant`) |

## What is kept

Everything MiA keeps is in the `data` folder of this project. It belongs to you, survives
restarts, `./mia update` and `./mia down`, and is not in git.

| Folder | Contents |
| --- | --- |
| `data/hub` | API keys, model choice, local-model settings |
| `data/ide-home` | Browser-IDE settings, Cline and Continue history, SSH keys |
| `data/ollama` | Downloaded local models |

- To start fresh, stop MiA (`./mia down`) and delete the folder you want to reset.
- `./mia backup` saves `data/hub` and `data/ide-home` to `./backups`. The file contains your keys, so keep it private.
- Your code is not in `data`: it stays in your own projects folder.

## Memory use

With models on this PC switched off, MiA uses about 200 MB of memory. Local models take
memory only while in use: they are unloaded after 5 minutes without use, or at once when
you switch them off in the manager. `./mia down` stops MiA completely. Restarting Windows
or running `wsl --shutdown` frees all memory used by WSL; MiA starts again by itself when
Docker starts.

## How it works

```
 browser ──► hub    :8440   manager page + model gateway  ──►  Ollama Cloud, Gemini, OpenRouter
         └─► ide    :8443   VS Code, Cline, Continue      ──►  hub (model "mia")
             ollama         local models (optional)        ◄──  hub
 your own VS Code (Cline, Continue)                        ──►  hub :8440
```

| Path | Contents |
| --- | --- |
| `mia` | The start/stop script |
| `compose.yaml` | The services |
| `.env.example` | Template for `.env` |
| `hub/` | Manager page and gateway, a small Python service. Online models are listed in [hub/catalog.py](hub/catalog.py) (`CLOUD_MODELS`). |
| `ide/` | The VS Code image and the startup script that connects Cline and Continue to the hub |
| `gpu/` | GPU settings for local models |
| `data/` | Your keys, settings and local models (created on first start, not in git) |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| The manager does not open | Run `./mia status`. All services should be "Up". See `./mia logs hub`. |
| "No AI model is connected yet" | Connect a provider in the manager. |
| A model stops answering | Free limit reached. Wait, or choose a model from another provider. |
| Port 8440 or 8443 is in use | Set `MIA_HUB_PORT` or `MIA_PORT` in `.env` and run `./mia up`. |
| Tab autocomplete does not work | Turn on models on this PC in the manager and download the autocomplete model. |
| Your own VS Code cannot connect | MiA must be running. Check that http://localhost:8440 opens in your Windows browser. |
