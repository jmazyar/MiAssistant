# Local coding agent for VS Code

Run Ollama in Docker and use its models in the VS Code Chat agent. The model runs locally through Ollama while VS Code provides workspace tools for reading files, editing code, and running tests.

## Contents

- [Start Ollama](#start-ollama)
- [Use it for coding in VS Code](#use-it-for-coding-in-vs-code)
- [Choose a model](#choose-a-model)

## Start Ollama

Run the command for your Docker host from this directory.

**Intel Arc** on a Linux Docker host with a working Intel graphics driver and a render node under `/dev/dri`:

```sh
ls /dev/dri/renderD*
docker compose -f compose.yaml -f compose.intel.yaml up -d
```

The Intel override enables Ollama's Vulkan backend. If the machine has multiple GPUs, check `docker compose logs ollama` for the Vulkan device IDs. Set `GGML_VK_VISIBLE_DEVICES` in the project `.env` to the Arc's index and rerun the Intel startup command. For an Intel Arc on Windows, use native Ollama with Vulkan and the same VS Code provider URL. [Ollama Vulkan support](https://docs.ollama.com/gpu#vulkan-gpu-support)

**NVIDIA** with Docker Compose 2.30 or later and GPU access configured in Docker:

```sh
docker compose -f compose.yaml -f compose.nvidia.yaml up -d
```

**AMD** on Linux with a supported ROCm GPU and working `/dev/kfd` and `/dev/dri` devices:

```sh
docker compose -f compose.yaml -f compose.amd.yaml up -d
```

**CPU** with Docker, including Docker Desktop on macOS:

```sh
docker compose up -d
```

On Apple Silicon, native Ollama can use the GPU with the same VS Code provider URL and model tags. [Ollama Docker GPU instructions](https://docs.ollama.com/docker) · [Ollama GPU support](https://docs.ollama.com/gpu)

Check the first download and list the installed models:

```sh
docker compose logs --tail 20 models
docker compose exec ollama ollama list
```

The `models` service downloads Gemma 4 12B (about 8 GB) for Agent and Chat. It skips models already installed and exits when the download is ready. If a download is interrupted, rerun the same startup command. Clients that support local inline completion can opt into a separate download with `AUTOCOMPLETE_MODEL=qwen2.5-coder:1.5b` in `.env`. [Gemma 4 on Ollama](https://ollama.com/library/gemma4:12b)

The bind mount at `./workspace/ollama` holds the models on disk across container restarts, recreation, and `docker compose down -v`. Keep that directory when moving or backing up the stack. If you have an older `local-coding-ai_ollama-data` Docker volume, it may contain models from before the switch to the bind mount.

## Use it for coding in VS Code

1. Open the repository you want to work on in VS Code. Use the official **Ollama** extension in the same environment as Ollama. For this setup, open the repository in a WSL window.
2. Run **Chat: Manage Language Models** from the Command Palette and add the **Ollama** provider with the URL `http://127.0.0.1:11434`.
3. Open VS Code Chat, start a local agent session, and select **gemma4:12b** in the model picker. If the download is still running, select an installed model such as **qwen3:4b**. Run **Ollama: Refresh Models** after a new model finishes downloading.
4. Give the agent a coding task and review its proposed file changes and terminal commands.

If the model is missing from the picker, run **Ollama: Diagnose Models** and confirm the model is listed by `docker compose exec ollama ollama list`. Agent mode requires a model that supports tool calling. [VS Code model providers](https://code.visualstudio.com/docs/agent-customization/model-providers)

The Ollama endpoint is bound to the Docker host's loopback interface. For a remote VS Code workspace, the extension host needs access to that endpoint. If port 11434 is occupied, set `OLLAMA_PORT=11435` in the project `.env`, rerun the same Compose command, and change the provider URL to `http://127.0.0.1:11435`.

While a request is running, check the `PROCESSOR` column of `docker compose exec ollama ollama ps` to see whether it is running on the GPU, CPU, or both.

## Choose a model

| Model tag | Use |
| --- | --- |
| `gemma4:12b` | Default coding agent with tool calling, about 8 GB on disk |
| `qwen3:4b` | Smaller agent model for limited RAM or VRAM |
| `qwen3-coder:30b` | Coding-specialized option for a machine with more memory, about 19 GB on disk |

Gemma starts with a 16,384-token context. The VS Code Ollama extension recommends 64K for longer sessions, which uses more RAM or VRAM. To adjust the context, set `OLLAMA_CONTEXT_LENGTH` in the project `.env` and rerun the same Compose startup command. [Ollama context length](https://docs.ollama.com/context-length)

To switch the default download, change `CHAT_MODEL` in `.env` and rerun your Compose startup command. To add a model alongside Gemma, pull it directly into the running server:

```sh
docker compose exec ollama ollama pull qwen3:4b
```

Run **Ollama: Refresh Models** after the pull and select the model in VS Code Chat. [Qwen3](https://ollama.com/library/qwen3) · [Qwen3-Coder](https://ollama.com/library/qwen3-coder)
