"""Point Continue and Cline at the hub. Runs at every start of the IDE.

Both use the model "mia", which the hub resolves to the model chosen in the
manager, so changing the model there needs no change here.
- Continue: ~/.continue/config.yaml is rewritten while its first line is
  "# mia:managed". Delete that line to edit the file yourself.
- Cline: only its provider, address, key and model are set; everything else
  you change in Cline is kept.
"""
import json
import os
import time
import urllib.request

HUB = "http://hub:8080"
KEY = os.environ.get("MIA_GATEWAY_KEY") or "sk-miassistant"
HOME = os.path.expanduser("~")
MARKER = "# mia:managed"


def context_size():
    """Context window of the model chosen now; Continue uses it to trim long chats."""
    for _ in range(15):
        try:
            req = urllib.request.Request(f"{HUB}/v1/model/info", headers={"Authorization": f"Bearer {KEY}"})
            with urllib.request.urlopen(req, timeout=3) as r:
                for m in json.load(r)["data"]:
                    if m["model_name"] == "mia":
                        return m["model_info"]["max_input_tokens"]
                return 131072
        except OSError:
            time.sleep(2)
    return 131072


def write_continue():
    path = os.path.join(HOME, ".continue", "config.yaml")
    if os.path.exists(path):
        with open(path) as f:
            if not f.readline().startswith(MARKER):
                print("continue: config.yaml is managed by you, not changed")
                return
    blocks = [
        '  - name: "MiA"\n'
        "    provider: openai\n"
        "    model: mia\n"
        f"    apiBase: {HUB}/v1\n"
        f"    apiKey: {KEY}\n"
        "    roles: [chat, edit, apply]\n"
        "    capabilities: [tool_use]\n"
        "    defaultCompletionOptions:\n"
        f"      contextLength: {context_size()}"
    ]
    # Tab autocomplete goes through the hub, which passes it to the local model
    # chosen in the manager while models on this PC are on.
    blocks.append('  - name: "Autocomplete"\n'
                  "    provider: ollama\n"
                  "    model: mia-autocomplete\n"
                  f"    apiBase: {HUB}/ollama/\n"
                  "    roles: [autocomplete]")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(f"{MARKER} - rewritten at every start of the IDE.\n"
                "# Delete the line above to edit this file yourself.\n"
                "name: MiA\nversion: 1.0.0\nschema: v1\nmodels:\n" + "\n".join(blocks) + "\n")
    print("continue: configured")


def merge_json(path, values, mode):
    data = {}
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        pass
    data.update(values)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f, indent=2)
    os.chmod(path + ".tmp", mode)
    os.replace(path + ".tmp", path)


def write_cline():
    folder = os.path.join(os.environ.get("CLINE_DIR") or os.path.join(HOME, ".cline"), "data")
    os.makedirs(folder, exist_ok=True)
    # Cline's LiteLLM provider: an OpenAI-style gateway that also reports context sizes.
    merge_json(os.path.join(folder, "globalState.json"), {
        "welcomeViewCompleted": True, "telemetrySetting": "disabled",
        "actModeApiProvider": "litellm", "planModeApiProvider": "litellm", "liteLlmBaseUrl": HUB,
        "actModeLiteLlmModelId": "mia", "planModeLiteLlmModelId": "mia",
    }, 0o644)
    merge_json(os.path.join(folder, "secrets.json"), {"liteLlmApiKey": KEY}, 0o600)
    print("cline: configured")


if __name__ == "__main__":
    write_continue()
    write_cline()
