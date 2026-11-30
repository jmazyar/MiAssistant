# Local coding agent for VS Code

Run Ollama in Docker and use [Continue](https://marketplace.visualstudio.com/items?itemName=Continue.continue) to give it coding tasks in VS Code. Agent mode can inspect your workspace, edit files, and run tests through Continue's tools. The models run locally without an API key or subscription. The initial image, model, and extension downloads need internet access.

## Contents

- [Start Ollama](#start-ollama)
- [Use it as a coding chat in VS Code](#use-it-as-a-coding-chat-in-vs-code)
- [Choose a model](#choose-a-model)

## Start Ollama

Run the command for your Docker host from this directory.

**Intel Arc** on a Linux Docker host with a working Intel graphics driver and a render node under `/dev/dri`:

```sh
ls /dev/dri/renderD*
docker compose -f compose.yaml -f compose.intel.yaml up -d
```

The Intel override enables Ollama's Vulkan backend. If the machine has multiple GPUs, check `docker compose logs ollama` for the Vulkan device IDs. Set `GGML_VK_VISIBLE_DEVICES` in the project `.env` to the Arc's index and rerun the Intel startup command. For an Intel Arc on Windows, use native Ollama with Vulkan and the same Continue config. [Ollama Vulkan support](https://docs.ollama.com/gpu#vulkan-gpu-support)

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

On Apple Silicon, native Ollama can use the GPU with the same Continue config and model tags. [Ollama Docker GPU instructions](https://docs.ollama.com/docker) · [Ollama GPU support](https://docs.ollama.com/gpu)

Watch the first download and check that both models appear:

```sh
docker compose logs -f models
docker compose exec ollama ollama list
```

The `models` service downloads Qwen3 8B (5.2 GB) for Agent and Chat and Qwen2.5-Coder 1.5B (about 1 GB) for autocomplete. The download service exits when both models are ready. The named volume keeps the models when you stop the stack with `docker compose down`.

## Use it as a coding chat in VS Code

1. Open the repository you want to work on in VS Code and install the **Continue** extension.
2. Open the Continue sidebar, open the configuration selector above the chat input, and click the gear next to **Local Config**.
3. Copy [continue.example.yaml](continue.example.yaml) into the local config. If you already use Continue, merge its model entries into your existing `models` list.
4. Save the config, select **Local Config**, then select **Qwen3 8B** as the model.
5. Use the chat input to ask questions about your code, discuss an approach, or request an explanation. To give it project context, select relevant code or add files to the chat.
6. To have it carry out a task, switch the mode menu below the chat input to **Agent**. For example: “Find where login is handled, add a test for invalid passwords, make the smallest change needed, and run the relevant tests.” Review its proposed tool calls and resulting changes. [Continue Agent mode](https://docs.continue.dev/ide-extensions/agent/quick-start)

Use **Chat** to discuss code and plan changes; use **Agent** when you want the model to inspect files, make edits, or use tools. Continue's tools may run commands in your workspace, so review the proposed actions and resulting changes.

While a request is running, check the `PROCESSOR` column of `docker compose exec ollama ollama ps` to see whether Ollama is using the GPU, CPU, or both.

The default endpoint is `http://127.0.0.1:11434`. For remote VS Code workspaces, the endpoint needs to be reachable from the host running Continue. If the port is occupied, set `OLLAMA_PORT=11435` in a project `.env` file, rerun the same Compose command, and update both `apiBase` entries. To disable Continue's anonymous telemetry, turn off **Allow Anonymous Telemetry**. [Continue offline setup](https://docs.continue.dev/guides/running-continue-without-internet)

## Choose a model

| Model tag | Use |
| --- | --- |
| `qwen3:8b` | Default coding agent with tool calling |
| `qwen3:4b` | Smaller agent model for limited RAM or VRAM |
| `qwen3-coder:30b` | Larger coding agent model with a 19 GB download |

Model weights need RAM or VRAM, and longer context needs additional memory. Start with the included 8,192-token context and check memory use during a task. To raise or lower the context, set `OLLAMA_CONTEXT_LENGTH` in the project `.env` and update `defaultCompletionOptions.contextLength` for the agent model in Continue. [Ollama context length](https://docs.ollama.com/context-length)

To switch models, set `CHAT_MODEL=qwen3:4b` or `CHAT_MODEL=qwen3-coder:30b` in the project `.env`, rerun the same Compose startup command, and update the first model's tag and display name in Continue. [Qwen3](https://ollama.com/library/qwen3) · [Qwen3-Coder](https://ollama.com/library/qwen3-coder)
