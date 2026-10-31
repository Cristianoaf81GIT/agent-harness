"""LLM provider plumbing for the harness.

Every provider used here exposes an OpenAI-compatible endpoint, so the
whole harness talks to all of them through the same `openai` SDK. The
default is Groq's free tier -- no credit card, no credits to burn.

Configuration, in precedence order:

1. The provider preset, selected with ``LLM_PROVIDER`` (default: groq).
   It resolves the API key and the endpoint from its own variables:

       LLM_PROVIDER=groq
       GROQ_API_KEY=gsk-...
       GROQ_BASE_URL=https://api.groq.com/openai/v1

   Free.ai uses ``https://api.free.ai/v1`` and reads ``FREE_API_KEY``.
   It never borrows an OpenAI key, which would be rejected by that
   endpoint:

       LLM_PROVIDER=free_ai
       FREE_API_KEY=sk-free-...
       FREE_AI_BASE_URL=https://api.free.ai/v1

2. ``OPENAI_API_KEY`` / ``OPENAI_BASE_URL`` -- the raw SDK variables.
   They are the fallback when the provider's own variables are absent
   (except for Free.ai, which opts out to avoid sending the wrong key),
   and they are what a bare ``OpenAI()`` picks up.

Importing this module publishes the resolved key and endpoint as the
SDK's own environment variables, so code that builds its own client --
like ``OpenAI()`` in the course's ``harness/agent.py`` -- reaches the
same provider without extra wiring.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()


@dataclass(frozen=True)
class Provider:
    """An OpenAI-compatible endpoint and the credential that unlocks it."""

    name: str
    base_url: str
    api_key_env: str
    default_model: str
    fallback_api_key: str | None = None
    # Whether a bare OPENAI_API_KEY may stand in for this provider's key.
    openai_fallback: bool = True


PROVIDERS: dict[str, Provider] = {
    "groq": Provider(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        default_model="openai/gpt-oss-120b",
    ),
    "openai": Provider(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key_env="OPENAI_API_KEY",
        default_model="gpt-4o-mini",
    ),
    "free_ai": Provider(
        name="free_ai",
        base_url="https://api.free.ai/v1",
        api_key_env="FREE_API_KEY",
        default_model="qwen7b",
        # Don't fall back to OPENAI_API_KEY: Free.ai rejects it, so
        # borrowing it would only produce a confusing 401.
        openai_fallback=False,
    ),
    "ollama": Provider(
        name="ollama",
        base_url="http://127.0.0.1:11434/v1",
        api_key_env="OLLAMA_API_KEY",
        default_model="qwen3:1.7b",
        # Ollama ignores the credential, but the OpenAI SDK insists on a
        # non-empty one, so hand it a placeholder instead of demanding a key.
        fallback_api_key="ollama",
    ),
}

DEFAULT_PROVIDER = "groq"


def get_provider() -> Provider:
    """Return the selected provider."""
    name = os.environ.get("LLM_PROVIDER", DEFAULT_PROVIDER)
    if name not in PROVIDERS:
        raise RuntimeError(
            f"Unknown LLM provider {name!r}. Available: {', '.join(PROVIDERS)}"
        )
    return PROVIDERS[name]


def get_api_key(provider: Provider | None = None) -> str:
    """Return the API key for the selected provider."""
    provider = provider or get_provider()
    api_key = os.environ.get(provider.api_key_env)
    if not api_key and provider.openai_fallback:
        api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        if provider.fallback_api_key:
            return provider.fallback_api_key
        hint = provider.api_key_env
        if provider.openai_fallback:
            hint += " (or OPENAI_API_KEY)"
        raise RuntimeError(
            f"No API key found. Set {hint} in .env -- see .env.example."
        )
    return api_key


def get_base_url(provider: Provider | None = None) -> str:
    """Return the endpoint for the selected provider."""
    provider = provider or get_provider()
    override = os.environ.get(f"{provider.name.upper()}_BASE_URL")
    return override or provider.base_url


def get_model(provider: Provider | None = None) -> str:
    """Return the model id to use, overridable with ``LLM_MODEL``."""
    provider = provider or get_provider()
    return os.environ.get("LLM_MODEL", provider.default_model)

def get_client(provider: Provider | None = None) -> OpenAI:
    """Build an OpenAI client pointed at the selected provider."""
    provider = provider or get_provider()
    return OpenAI(api_key=get_api_key(provider), base_url=get_base_url(provider))


def export_environ(provider: Provider | None = None) -> None:
    """Publish the resolved key and endpoint as the SDK's own env variables.

    Lets code that instantiates the client itself -- ``OpenAI()`` in the
    course's ``harness/agent.py`` -- reach the same provider.
    """
    provider = provider or get_provider()
    os.environ["OPENAI_API_KEY"] = get_api_key(provider)
    os.environ["OPENAI_BASE_URL"] = get_base_url(provider)


try:
    export_environ()
except RuntimeError:
    # No key configured yet. Importing must not fail -- get_client()
    # raises the actionable error when a client is actually needed.
    pass
