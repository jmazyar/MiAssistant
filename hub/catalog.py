"""Providers and models MiA offers. To add an online model, add a line to CLOUD_MODELS.
Providers with a "models" address also offer their current list (see listing()), so new
models show up by themselves and models a provider no longer offers are hidden.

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
        "models": "https://ollama.com/v1/models",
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
        "models": "https://openrouter.ai/api/v1/models",
        "about": "Free models with 50 requests a day, and paid models such as Qwen3-Coder 30B.",
        "steps": "Sign in, click Create API key and copy it.",
    },
    "huggingface": {
        "label": "Hugging Face",
        "base": "https://router.huggingface.co/v1",
        "key_url": "https://huggingface.co/settings/tokens/new?tokenType=fineGrained",
        "check": ("GET", "https://huggingface.co/api/whoami-v2"),
        "models": "https://router.huggingface.co/v1/models",
        "about": ("Almost a hundred open models from many providers. A free account comes with a small "
                  "monthly credit; after that you pay per use."),
        "steps": ("Sign in, give the token a name, tick \"Make calls to Inference Providers\", "
                  "click Create token and copy it."),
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
    ("cloud-gemini-lite", "gemini", "gemini-flash-lite-latest", 1048576,
     "Free, faster and lighter: use it when the other Gemini model is busy"),
    ("cloud-free", "openrouter", "openrouter/free", 200000, "Free, 50 requests a day"),
    ("cloud-qwen3-coder", "openrouter", "qwen/qwen3-coder-30b-a3b-instruct", 262144,
     "Paid, about $0.15 / $0.60 per million tokens"),
    ("cloud-hf", "huggingface", "deepseek-ai/DeepSeek-V4-Flash", 1048576,
     "Small monthly credit, then about $0.07 / $0.14 per million tokens"),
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


# Popular free models on Hugging Face (GGUF, from their makers or well-known publishers), downloaded
# by Ollama as hf.co/<repo>:<size>. Checked to exist; sizes are of the Q4_K_M file.
# repo, size, what it is for
SUGGESTED_HF = [
    ("LiquidAI/LFM3-1.7B-GGUF", "1.1 GB", "Very small and fast, by Liquid AI"),
    ("unsloth/Qwen3-4B-Instruct-2507-GGUF", "2.5 GB", "Small chat model with tool use, by Qwen"),
    ("unsloth/Phi-4-mini-instruct-GGUF", "2.5 GB", "Small chat model, by Microsoft"),
    ("Qwen/Qwen2.5-Coder-7B-Instruct-GGUF", "4.7 GB", "Coder, by Qwen"),
    ("unsloth/Ministral-3-8B-Instruct-2512-GGUF", "5.2 GB", "Chat and agent, by Mistral"),
    ("ibm-granite/granite-4.2-8b-GGUF", "5.3 GB", "Chat and agent with tool use, by IBM"),
    ("unsloth/Qwen3.5-9B-GGUF", "5.7 GB", "Chat and agent, by Qwen; needs 8 GB free memory"),
    ("unsloth/gemma-3-12b-it-GGUF", "7.3 GB", "Chat, by Google; set MIA_LOCAL_MEMORY=12g in .env first"),
    ("unsloth/gpt-oss-20b-GGUF", "11.6 GB", "Chat and agent, by OpenAI; needs 16 GB of memory"),
    ("unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF", "18.6 GB", "Strong coder, by Qwen; needs 24 GB of memory"),
]
HF_QUANT_DEFAULT = "Q4_K_M"


def is_chat_model(tag):
    """Embedding models cannot chat; everything else downloaded can."""
    return "embed" not in tag and "bge" not in tag


def listing(provider, data):
    """A provider's model list, as (every model id, [(id, context, description)] worth offering).
    Ollama Cloud: all its models (free account, with usage limits). OpenRouter: the free ones that
    can use tools, which coding agents need to edit files and run commands. Hugging Face: the ones
    that can use tools, with the lowest price among its providers."""
    items = data.get("data") or []
    ids = {m["id"] for m in items if isinstance(m, dict) and isinstance(m.get("id"), str)}
    offer = []
    for m in items:
        if not isinstance(m, dict) or m.get("id") not in ids:
            continue
        if provider == "ollama-cloud":
            offer.append((m["id"], 131072, "Free account, with usage limits"))
        elif provider == "openrouter":
            price = m.get("pricing") or {}
            free = m["id"].endswith(":free") or (price.get("prompt") == "0" and price.get("completion") == "0")
            if free and "tools" in (m.get("supported_parameters") or []):
                offer.append((m["id"], int(m.get("context_length") or 131072), "Free, 50 requests a day"))
        elif provider == "huggingface":
            ways = [p for p in m.get("providers") or [] if isinstance(p, dict)
                    and p.get("supports_tools") and p.get("status") == "live"]
            if ways:
                prices = [p["pricing"] for p in ways if isinstance(p.get("pricing"), dict)
                          and isinstance(p["pricing"].get("input"), (int, float))
                          and isinstance(p["pricing"].get("output"), (int, float))]
                cheap = min(prices, key=lambda x: x["input"] + x["output"], default=None)
                about = (f"Paid, from ${cheap['input']:g} / ${cheap['output']:g} per million tokens" if cheap
                         else "Paid per use")
                offer.append((m["id"], max(int(p.get("context_length") or 0) for p in ways) or 131072, about))
    return ids, sorted(offer)


def models(keys, local_tags, autocomplete=None, listings=None):
    """All models, each with whether it can be used now. The autocomplete model is not a chat model.
    listings: provider -> listing(); a listed provider's fixed models it no longer offers are left
    out, and its other models are added with "more": True."""
    listings = listings or {}
    out = []
    for name, provider, upstream, context, about in CLOUD_MODELS:
        p = PROVIDERS[provider]
        key = keys.get(provider, "")
        if provider in listings and upstream not in listings[provider][0] and upstream != "openrouter/free":
            continue  # no longer offered
        out.append({"name": name, "provider": provider, "provider_label": p["label"],
                    "upstream": upstream, "context": context, "about": about,
                    "enabled": bool(key), "_base": p["base"], "_key": key})
    fixed = {(m["provider"], m["upstream"]) for m in out}
    for provider, (_, offer) in listings.items():
        p = PROVIDERS[provider]
        for upstream, context, about in offer:
            if (provider, upstream) not in fixed:
                out.append({"name": f"{provider}/{upstream}", "provider": provider, "provider_label": p["label"],
                            "upstream": upstream, "context": context, "about": about, "more": True,
                            "enabled": bool(keys.get(provider)), "_base": p["base"], "_key": keys.get(provider, "")})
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

