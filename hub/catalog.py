"""Providers and models MiA offers. To add an online model, add a line to CLOUD_MODELS.

Every provider speaks the OpenAI chat API, so a model is just a name, a
provider and the provider's own model id. Local models are whatever has been
downloaded to this PC. Clients ask for the model "mia", which is resolved to
the model chosen in the manager.
"""
import os


def env(name, default=""):
    return os.environ.get(name) or default


PROVIDERS = {
    "ollama-cloud": {
        "label": "Ollama Cloud",
        "base": "https://ollama.com/v1",
        "key_url": "https://ollama.com/settings/keys",
        "check": ("POST", "https://ollama.com/api/me"),
        "about": "Free account. Large coding models, usage limits that reset every few hours.",
        "steps": "Sign in at ollama.com, open Settings › Keys, click Add key and copy it.",
    },
    "gemini": {
        "label": "Google Gemini",
        "base": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_url": "https://aistudio.google.com/apikey",
        "check": ("GET", "https://generativelanguage.googleapis.com/v1beta/openai/models"),
        "about": "Free tier of Google AI Studio. Google may use what you send to improve its products.",
        "steps": "Sign in with a Google account, click Create API key and copy it.",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base": "https://openrouter.ai/api/v1",
        "key_url": "https://openrouter.ai/keys",
        "check": ("GET", "https://openrouter.ai/api/v1/key"),
        "about": "Free models with 50 requests a day, and paid models such as Qwen3-Coder 30B.",
        "steps": "Sign in, click Create API key and copy it.",
    },
    "local": {
        "label": "This PC",
        "base": "http://ollama:11434/v1",
    },
}

# name, provider, provider's model id, context window, short description.
# Order matters: "Automatic" uses the first usable one; local models come last.
CLOUD_MODELS = [
    ("cloud-ollama", "ollama-cloud", env("MIA_CLOUD_OLLAMA", "kimi-k2.7-code"), 131072, "Free"),
    ("cloud-gemini", "gemini", env("MIA_CLOUD_GEMINI", "gemini-flash-latest"), 1048576, "Free"),
    ("cloud-free", "openrouter", "openrouter/free", 200000, "Free, 50 requests a day"),
    ("cloud-qwen3-coder", "openrouter", "qwen/qwen3-coder-30b-a3b-instruct", 262144,
     "Paid, about $0.15 / $0.60 per million tokens"),
]

LOCAL_CONTEXT = int(env("OLLAMA_CONTEXT_LENGTH", "8192"))

# Suggested downloads in the manager: tag, size, what it is for
SUGGESTED_LOCAL = [
    ("qwen2.5-coder:1.5b", "1 GB", "Tab autocomplete"),
    ("qwen3:4b", "2.5 GB", "Small chat model"),
    ("qwen3:8b", "5 GB", "Chat and agent, needs 8 GB free memory"),
    ("gemma4:12b", "8 GB", "Chat and agent with tool use; set MIA_LOCAL_MEMORY=12g in .env first"),
    ("qwen3-coder:30b", "19 GB", "Best local coder, needs 24 GB of memory"),
]


def is_chat_model(tag):
    """Embedding models cannot chat; everything else downloaded can."""
    return "embed" not in tag and "bge" not in tag


def models(keys, local_tags, autocomplete=None):
    """All models, each with whether it can be used now. The autocomplete model is not a chat model."""
    out = []
    for name, provider, upstream, context, about in CLOUD_MODELS:
        p = PROVIDERS[provider]
        key = keys.get(provider, "")
        out.append({"name": name, "provider": provider, "provider_label": p["label"],
                    "upstream": upstream, "context": context, "about": about,
                    "enabled": bool(key), "_base": p["base"], "_key": key})
    for tag in local_tags:
        if is_chat_model(tag) and tag != autocomplete:
            out.append({"name": f"local/{tag}", "provider": "local", "provider_label": "This PC",
                        "upstream": tag, "context": LOCAL_CONTEXT, "about": "Private, runs on this PC",
                        "enabled": True, "_base": PROVIDERS["local"]["base"], "_key": ""})
    return out


def resolve(name, all_models, chosen):
    """The model for a requested name; "mia" means the chosen one, or the first usable."""
    if name == "mia":
        usable = [m for m in all_models if m["enabled"]]
        return next((m for m in usable if m["name"] == chosen), usable[0] if usable else None)
    return next((m for m in all_models if m["name"] == name), None)


def public(m):
    return {k: v for k, v in m.items() if not k.startswith("_")}
