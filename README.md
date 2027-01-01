# MiA

**A free AI coding workspace on your own PC.** Create a project or clone a repository,
describe what you want in the chat, and MiA builds it: it creates the files, writes and runs
the code and fixes errors. Next to the chat you see the files and the git changes, like the
side bar of VS Code, and you review and commit yourself. It works with free online AI models,
so it needs no powerful hardware, and with models from Hugging Face, online or on your PC:
with local models it works without internet. Everything runs in Docker: nothing is installed
on your computer.

Works on Windows (WSL2) and Linux. Made for personal use: no accounts and no passwords; it
only opens on your own PC.

![The MiA Workspace: files, git and the chat](pictures/workspace.png)

| Open | At | For |
| --- | --- | --- |
| **Workspace** | http://localhost:8444 | Projects, files and git, with the chat that builds your code |
| **Manager** | http://localhost:8440 | Connect AI models, choose one, local models, projects folder, clean up |

## Contents

- [Get started](#get-started)
- [The Workspace](#the-workspace)
- [Use your own VS Code](#use-your-own-vs-code)
- [Models on this PC (optional)](#models-on-this-pc-optional)
- [Working offline](#working-offline)
- [Commands](#commands)
- [Settings](#settings)
- [What is kept](#what-is-kept)
  - [Clean up](#clean-up)
  - [Remove MiA](#remove-mia)
- [Privacy and safety](#privacy-and-safety)
- [How it works](#how-it-works)
- [Tests](#tests)
- [Troubleshooting](#troubleshooting)

---

## Get started

**You need:** Docker with Docker Compose, and a browser.

**1. Start MiA** from this folder, in a WSL or Linux terminal:

```sh
./mia up
```

The first start takes a few minutes to download and build. Then the **manager** opens in
your browser at http://localhost:8440. Commits in the Workspace use the name and email that
git on your PC uses (`git config --global user.name`).

**2. Connect a free AI model.** Open one provider's website, create a free key, paste it
into the manager and click **Connect**. The manager checks the key with the provider. One
provider is enough.

| Provider | Free? | Good to know | Get a key |
| --- | --- | --- | --- |
| **Ollama Cloud** (recommended) | Free account | Large coding models. Usage limits reset every few hours. | https://ollama.com/settings/keys |
| **Google Gemini** | Free tier | Two models: Flash, and the faster Flash-Lite for when Flash is busy. Google may use your prompts to improve its products. | https://aistudio.google.com/apikey |
| **OpenRouter** | 50 free requests a day | Also sells Qwen3-Coder 30B, about $0.15 / $0.60 per million tokens in / out. | https://openrouter.ai/keys |
| **Hugging Face** | Small monthly credit | Almost a hundred open models from many providers, such as DeepSeek, Qwen, GLM and Kimi; after the credit you pay per use. Make a token with **Make calls to Inference Providers** ticked. | https://huggingface.co/settings/tokens |

**3. Choose the model.** Leave it on **Automatic** (the first connected model) or pick one
and click **Test**. The choice applies at once everywhere: the chat and your own VS Code.
The list keeps itself up to date: under **More models from…** you find every model Ollama
Cloud offers now, OpenRouter's current free models that can work as coding agents and Hugging
Face's models that can (with their lowest price), checked every 6 hours; models a provider
stops offering disappear. Gemini's two models
(`gemini-flash-latest`, `gemini-flash-lite-latest`) always point to Google's newest.

**4. Open the Workspace** with the button at the top of the manager.

The manager has a light and a dark theme (**Auto / Light / Dark** at the top); the Workspace
and the chat open in the same theme.

![The MiA manager](pictures/manager.png)

## The Workspace

The Workspace (http://localhost:8444) is where you work: the chat on the right, and on the left
a side bar like VS Code's with your files, the git changes and the history.

1. **Start a project:** **New project** makes a folder with an empty git repository;
   **Clone repo** copies a repository from GitHub, GitLab or elsewhere (an `https://` or
   `git@` address). Switch between projects with the list at the top, or click
   **Open folder…** to browse the projects folder and open any folder in it, also folders in
   folders (such as `work/client/api`).
2. **Describe what you want in the chat**, for example *"make a small web app for a to-do
   list with tests, and run the tests"*. The chat is [OpenCode](https://opencode.ai) (MIT), a
   coding agent: it creates and changes files, runs commands and fixes errors, in the open
   project.
3. **Watch and review:** the file tree and **Source control** update while the chat works.
   Click a file to read it, or a change to see its diff.
4. **Commit yourself:** stage files with **+** (or leave nothing staged to commit all changes),
   write a message and click **Commit** (or Ctrl+Enter). **Push** and **Pull** sync with the
   remote; a new project asks for the address of an empty repository the first time you push.

The chat changes files right away; git keeps every version, so commit after each step you
like. It asks before running commands, except ones that only look (`ls`, `git status`,
`git diff`…). Opening another project restarts the chat in that folder; earlier chats stay
with their project.

**Your own repositories:** to work on repositories you already have on your PC, set the
**Projects folder** in section 3 of the manager to their folder, for example
`/home/you/Projects` (a folder in your home folder; Windows folders such as
`/mnt/c/Users/you/Projects` work too, but slowly). The Workspace restarts with it, and it
stays so after `./mia up`; **Back to data/projects** undoes it. The AI in the chat can read and
change everything in that folder, so do not choose one with secrets. (`MIA_PROJECTS_DIR` in
`.env` does the same; the manager's choice wins.)

**Remove a project:** **Remove…** next to the project list deletes the open project's folder.
It first says what would be lost (changes not committed, commits not pushed) and asks you to
type the project's name.

**Push to GitHub or GitLab:** click **Git & SSH**, then **Create SSH key**, and add the key it
shows to your account (GitHub: *Settings › SSH and GPG keys*). Then use `git@` addresses to
clone and push. Private repositories over `https://` are not supported, because there is
nowhere to type a password.

**The model:** the chat uses the model chosen in the manager (**MiA** in its model list).
OpenCode also offers its own free models there, such as DeepSeek: they need no key, but go to
OpenCode's service instead of your providers, and what you send may be used to improve them.
The chat's settings come from the manager and are rewritten at each start
(`data/workspace/.config/opencode/opencode.jsonc`); to change them yourself, delete the first
line of that file.

**Tip:** in Edge or Chrome, **⋯ › Apps › Install this site as an app** gives the Workspace its
own window.

## Use your own VS Code

VS Code installed on your PC can use the same models while MiA runs, for example to edit a
project from `data/projects` yourself. The manager shows the steps with copy buttons in
section 3, **In your own VS Code**.

**Cline:** install the **Cline** extension and open its settings (gear icon):

| Setting | Value |
| --- | --- |
| API Provider | `LiteLLM` |
| Base URL | `http://localhost:8440` |
| API Key | `sk-miassistant` |
| Model | `mia` |

**Continue:** install the **Continue** extension. Download `config.yaml` from the manager
(section 3, or http://localhost:8440/setup/continue.yaml) and save it as:

- Windows: `%USERPROFILE%\.continue\config.yaml`
- Linux, or VS Code connected to WSL: `~/.continue/config.yaml`

Then reload VS Code. Chat uses the model `mia`. Tab autocomplete uses `mia-autocomplete`
and works when models on this PC are on.

**Any other OpenAI-compatible tool:** base URL `http://localhost:8440/v1`, key
`sk-miassistant`, model `mia`.

## Models on this PC (optional)

Local models need no account and keep your code on your PC, but they need a lot of memory
and are slow without a strong graphics card. On a laptop, online models work much better.
They are needed for tab autocomplete in your own VS Code.

Turn them on with the switch in section 4 of the manager: MiA starts Ollama, the program that
runs them. It asks first, with the size of the download: the first time, Ollama itself is
downloaded (about 9 GB), and the manager shows the progress. No terminal is needed. Then pick the autocomplete model, download models and delete them (one by
one, or **Delete all**). Downloaded chat models appear in the model list in section 2. While
they are off, Ollama is not downloaded or running; switching them off removes it again
(downloaded models are kept).

| Suggested | Size | Use |
| --- | --- | --- |
| `qwen2.5-coder:1.5b` | 1 GB | Tab autocomplete |
| `qwen3:4b` | 2.5 GB | Small chat model |
| `qwen3:8b` | 5 GB | Chat and agent |
| `gemma4:12b` | 8 GB | Chat and agent with tool use; needs `MIA_LOCAL_MEMORY=12g` in `.env` |
| `qwen3-coder:30b` | 19 GB | Needs 24 GB of memory |

**Models from Hugging Face:** section 4 lists **Popular on Hugging Face**: free open models
from Qwen, Microsoft, Mistral, IBM, Google, OpenAI and Liquid AI, from 1 GB to 19 GB, each with
a **Download** button. Or search under **Find a model on Hugging Face** for any model in the
GGUF format, click **Sizes** and download one. **Q4_K_M** is a good balance
of size and quality; pick one that fits in the memory limit with room to spare. For the chat
it must be able to use tools (look for *instruct*, *coder* or *chat* in the name). You can
also paste a name, from [ollama.com/search](https://ollama.com/search) (`qwen3:14b`) or from
Hugging Face (`hf.co/user/model:Q4_K_M`). Models that need a sign-in on Hugging Face cannot be
downloaded.

Local models are limited to 8 GB of memory and processor cores 0–3, so your PC stays
usable (`MIA_LOCAL_MEMORY`, `MIA_LOCAL_CORES`, `MIA_LOCAL_THREADS`). They are unloaded after
5 minutes without use, or at once when you switch them off. With a graphics card, set `MIA_GPU`
to `nvidia`, `amd` or `intel`.

## Working offline

With models on this PC, MiA works without internet: the Workspace, the chat, your projects,
git (except clone, push and pull) and the local models. Set it up once while online:

1. `./mia up` (downloads and builds MiA).
2. Switch on models on this PC in the manager and download a chat model, for example
   `qwen3:8b` or one from Hugging Face.
3. Choose that model in section 2.

After that, `./mia up` and everything above need no internet. Online models, OpenCode's own
free models, `./mia update` and new downloads do.

## Commands

| Command | What it does |
| --- | --- |
| `./mia up` | Start, or apply changes made in `.env` (if you have one), and open the manager |
| `./mia down` | Stop (everything in `data` is kept) |
| `./mia open` | Open the manager |
| `./mia status` | Show what is running |
| `./mia logs` | Follow the logs (`./mia logs workspace`, or `hub`, `control`, `ollama`) |
| `./mia update` | Rebuild with the newest base images and security fixes |
| `./mia clean` | Delete all downloaded local models (asks first) |
| `./mia remove` | Take MiA off this PC when you are done: see [Remove MiA](#remove-mia) |
| `./mia backup` | Save keys, choices, chat settings and SSH keys to a `.tar.gz` in `./backups` |

## Settings

Keys, the model choice, local models and the projects folder are managed in the manager. MiA
needs nothing else. To change one of the settings below, create a file `.env` in this folder
with just that line (for example `MIA_LOCAL_MEMORY=12g`); [.env.example](.env.example) explains
them all. Run `./mia up` after a change.

| Setting | Meaning |
| --- | --- |
| `GIT_USER_NAME`, `GIT_USER_EMAIL` | Name and email for commits (default: those of git on your PC; else "MiA user") |
| `MIA_PROJECTS_DIR` | Folder with your projects (default `./data/projects`); easier: **Projects folder** in the manager, which wins over this |
| `MIA_GPU` | `cpu` (default), `nvidia`, `amd` or `intel` for local models |
| `MIA_LOCAL_MEMORY`, `MIA_LOCAL_CORES`, `MIA_LOCAL_THREADS` | Limits for local models (`8g`, `0-3`, `4`) |
| `OLLAMA_CONTEXT_LENGTH` | How much text a local model reads at once (`8192`) |
| `MIA_CLOUD_OLLAMA`, `MIA_CLOUD_GEMINI` | The usual model at Ollama Cloud and Google Gemini |
| `MIA_HUB_PORT`, `MIA_WORKSPACE_PORT`, `MIA_CHAT_PORT` | Ports of the manager (8440), the Workspace (8444) and the chat inside it (8445) |
| `MIA_GATEWAY_KEY` | Key other tools use to reach the models (default `sk-miassistant`) |

## What is kept

Everything MiA keeps is in the `data` folder of this project, your projects included. It
belongs to you, survives restarts, `./mia update` and `./mia down`, and is not in git.

| Folder | Contents |
| --- | --- |
| `data/projects` | Your projects and cloned repositories |
| `data/hub` | API keys, model choice, local-model settings |
| `data/workspace` | Chat sessions and settings, SSH keys |
| `data/ollama` | Downloaded local models |

- To start fresh, stop MiA (`./mia down`) and delete the folder you want to reset.
- To take MiA off the PC, see [Remove MiA](#remove-mia).
- `./mia backup` saves `data/hub` and `data/workspace` to `./backups`. It contains your keys,
  so keep it private. Projects and models are not in it: push your projects to
  GitHub or GitLab.
- **Coming from an older MiA** (with the browser IDE): `./mia up` moves `data/chat` to
  `data/workspace` and copies your SSH keys from `data/ide-home`, which you can then delete.
  If your `.env` still says `MIA_PROJECTS_DIR=./projects`, your projects stay there; delete
  that line and move them with `mv projects/* data/projects/` to keep everything in `data`.
  Pictures (Z-Image) were removed: delete `data/pictures` and the line `MIA_PICTURES` in `.env`
  if you had them.

**Memory:** the Workspace needs a few hundred MB and the manager little. Ollama runs only
while models on this PC are on, and local models take more only while in use. `docker stats` shows the exact use, `./mia down` stops MiA completely, and restarting
Windows or `wsl --shutdown` frees all memory of WSL. MiA starts again by itself when Docker
starts.

### Clean up

Section 5 of the manager shows how much space MiA takes (each program, and the local models)
and frees it without a terminal: **Remove** deletes the Ollama program (about 9 GB) while
models on this PC are off, **Delete all** deletes the local models, and **Stop MiA** stops it
all to free its memory (`./mia up` starts it again). Your projects, keys and settings are not
touched there.

### Remove MiA

When you are done with MiA, `./mia remove` cleans up step by step:

1. It stops MiA and removes its containers, networks and images, Ollama's included (asks first).
2. It asks whether to delete the downloaded local models (`data/ollama`, shown with their size).
3. It asks whether to delete your keys, model choice, chat sessions and SSH keys
   (`data/hub`, `data/workspace`). Keep them to start again later where you left off.
4. It lists your projects in `data/projects` and deletes them only if you type `delete`;
   push them first. A projects folder of your own (chosen in the manager or `MIA_PROJECTS_DIR`)
   is never touched.

Then only this folder is left; delete it to remove MiA completely. Docker's build cache is
shared with your other projects, so it stays: `docker builder prune` clears it.

## Privacy and safety

- **Online models receive the code you send them**, and free tiers may use it for training.
  Do not use them for code you are not allowed to share. Local models keep your code on your PC.
- **No passwords, this PC only.** Every page is reachable only from your PC (`127.0.0.1`).
  The manager and the Workspace ([workspace/server.mjs](workspace/server.mjs)) also refuse
  requests from other websites, even ones that pretend to be `localhost` (DNS rebinding), and
  do not let other sites show them in a frame.
- **The AI in the chat runs commands** in the workspace container, where only your projects
  folder and the chat's own settings (with your SSH keys) are mounted. Your API keys are in
  the manager's container: from the chat the AI can use the models, but cannot read the keys
  or change the manager's settings.
- **What the manager does with Docker** (starting local models, the projects folder, clean up)
  is done by `control`, the only part of MiA that can use Docker. It is kept small
  ([control/control.py](control/control.py)): it only starts or removes the Ollama service,
  restarts the Workspace with a checked projects folder (an existing folder of yours, in your
  home folder or on a Windows drive, not MiA's own), removes the Ollama program and stops MiA.
  It runs as you, has no port on your PC and no internet, and only the manager's container can
  reach it, not the chat.
- The Workspace runs git only with fixed commands, lets it use only `https` and `ssh`, and
  shows files only from the open project.
- The gateway key `sk-miassistant` keeps out other websites, not programs on your PC.

## How it works

```
 browser ──► workspace :8444  Workspace page: projects, files, git
                       :8445  OpenCode, the chat (shown inside the Workspace) ──► hub (model "mia")
         └─► hub       :8440  manager page, model gateway          ──► Ollama Cloud, Gemini, OpenRouter, Hugging Face
             control          ollama on/off, projects folder, clean up ◄── hub only (own network, no internet)
             ollama           local models (only when on)          ◄── hub
 your own VS Code (Cline, Continue)                                ──► hub :8440
```

Every tool asks for the model `mia`, and the hub sends the request to the model chosen in the
manager. So changing the model needs no change anywhere else.

| Path | Contents |
| --- | --- |
| `mia` | The start/stop script |
| `compose.yaml` | The services |
| `.env.example` | All settings, for an optional `.env` |
| `hub/` | Manager page (`index.html`, `app.js`) and gateway (`hub.py`), Python without dependencies. Providers, online models and suggested downloads are listed in [hub/catalog.py](hub/catalog.py). |
| `control/` | Does what the manager needs Docker for: Ollama on and off, the projects folder, clean up |
| `workspace/` | The Workspace: its page (`index.html`, `workspace.js`), its server (`server.mjs`: files, git, and the gate in front of OpenCode) and the image with OpenCode |
| `gpu/` | Graphics-card settings for local models |
| `pictures/` | The README screenshots |
| `tests/`, `.github/workflows/test.yml` | The tests GitHub runs |
| `data/` | Your projects, keys, settings and local models (made on the first start, not in git) |

## Tests

GitHub tests every push to `main` and every pull request ([.github/workflows/test.yml](.github/workflows/test.yml)),
so nothing has to be built or tested on your PC:

- It checks the scripts, Python, JavaScript and compose files, starts MiA with `./mia up` and
  runs [tests/run.sh](tests/run.sh): the manager, the gateway and the model lists, the
  Workspace (new project, clone, stage, commit, history, SSH key, open a folder in a folder,
  remove a project, another projects folder) and the chat, their protections, and `./mia`
  (also **Stop MiA** and `./mia remove`, at the end).
- It switches models on this PC on in the manager (so `control` starts Ollama), finds a small
  model on Hugging Face, downloads it, chats with it, deletes it, switches off again and
  removes the Ollama program.

**New README screenshots:** open **Actions › Test › Run workflow** and tick **Update the README
screenshots**. GitHub takes the two pictures (the Workspace and the manager) and commits them to `pictures/` if they changed.

The tests also run on any PC with Docker: `tests/run.sh` (or `tests/run.sh shots` for the
screenshots in `./shots`). They need ports 8440, 8444 and 8445 free, and stop MiA at the end.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| The manager does not open | Run `./mia status`: all services should be "Up" or "healthy". See `./mia logs hub`. |
| "No AI model is connected yet" | Connect a provider in the manager. |
| A model stops answering | Free limit reached, or the provider is busy. Wait, or choose another model. |
| "This MiA page opens only on this PC" | Open it as `localhost` or `127.0.0.1` with its port, as in the table at the top. |
| The chat says it is starting | It is still starting, or restarting after you opened another project; reload in a moment. See `./mia logs workspace`. |
| Clone or push fails with "Permission denied (publickey)" | Create the SSH key under **Git & SSH** and add it to your GitHub or GitLab account; use the `git@` address. |
| A port is in use | Set `MIA_HUB_PORT`, `MIA_WORKSPACE_PORT` or `MIA_CHAT_PORT` in `.env` and run `./mia up`. |
| Commits say "MiA user" | Run `git config --global user.name "Your Name"` and `git config --global user.email you@example.com`, or put `GIT_USER_NAME` and `GIT_USER_EMAIL` in `.env`; then `./mia up`. |
| Tab autocomplete does not work | Turn on models on this PC in the manager and download the autocomplete model. |
| Your own VS Code cannot connect | MiA must be running. Check that http://localhost:8440 opens in your Windows browser. |
| Local models do not start | Section 4 of the manager shows what went wrong. See `./mia logs control`, or run `./mia up`, which starts them too. |
| A Hugging Face model does not use tools in the chat | Its template has no tool support. Pick another, with *instruct* or *coder* in the name. |
