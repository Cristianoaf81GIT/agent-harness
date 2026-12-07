"""Infraestrutura de provedores de LLM para o harness.

Todos os provedores usados aqui expõem um endpoint compatível com OpenAI, de forma
que todo o harness se comunica com todos eles através do mesmo SDK `openai`. O
padrão é o nível gratuito do Groq -- sem cartão de crédito, sem créditos a queimar.

Configuração, em ordem de precedência:

1. O preset do provedor, selecionado com ``LLM_PROVIDER`` (padrão: groq).
   Ele resolve a chave de API e o endpoint a partir de suas próprias variáveis:

       LLM_PROVIDER=groq
       GROQ_API_KEY=gsk-...
       GROQ_BASE_URL=https://api.groq.com/openai/v1

   Para rodar localmente, sem chave de API, troque o preset:

       LLM_PROVIDER=ollama
       OLLAMA_BASE_URL=http://127.0.0.1:11434/v1

   O Free.ai usa ``https://api.free.ai/v1`` e lê ``FREE_API_KEY``.
   Ele nunca empresta uma chave da OpenAI, que seria rejeitada por aquele
   endpoint:

       LLM_PROVIDER=free_ai
       FREE_API_KEY=sk-free-...
       FREE_AI_BASE_URL=https://api.free.ai/v1

2. ``OPENAI_API_KEY`` / ``OPENAI_BASE_URL`` -- as variáveis brutas do SDK.
   São o fallback quando as variáveis próprias do provedor estão ausentes
   (exceto para o Free.ai, que opta por não usá-las para evitar enviar a chave errada),
   e são o que um ``OpenAI()`` puro captura.

Importar este módulo publica a chave e o endpoint resolvidos como as
próprias variáveis de ambiente do SDK, de forma que código que constrói seu
próprio cliente -- como ``OpenAI()`` no ``harness/agent.py`` do curso -- chega
ao mesmo provedor sem fiação extra.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()


@dataclass(frozen=True)
class Provider:
    """Um endpoint compatível com OpenAI e a credencial que o desbloqueia."""

    name: str
    base_url: str
    api_key_env: str
    default_model: str
    fallback_api_key: str | None = None
    # Indica se uma OPENAI_API_KEY pura pode substituir a chave deste provedor.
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
        # Não cai para OPENAI_API_KEY: o Free.ai a rejeita, então
        # emprestá-la só produziria um 401 confuso.
        openai_fallback=False,
    ),
    "ollama": Provider(
        name="ollama",
        base_url="http://127.0.0.1:11434/v1",
        api_key_env="OLLAMA_API_KEY",
        default_model="qwen2.5-coder:0.5b",
        # O Ollama ignora a credencial, mas o SDK da OpenAI insiste em uma
        # não vazia, então entregue um placeholder em vez de exigir uma chave.
        fallback_api_key="ollama",
    ),
}

DEFAULT_PROVIDER = "groq"


def get_provider() -> Provider:
    """Retorna o provedor selecionado."""
    name = os.environ.get("LLM_PROVIDER", DEFAULT_PROVIDER)
    if name not in PROVIDERS:
        raise RuntimeError(
            f"Unknown LLM provider {name!r}. Available: {', '.join(PROVIDERS)}"
        )
    return PROVIDERS[name]


def get_api_key(provider: Provider | None = None) -> str:
    """Retorna a chave de API do provedor selecionado."""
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
        raise RuntimeError(f"No API key found. Set {hint} in .env -- see .env.example.")
    return api_key


def get_base_url(provider: Provider | None = None) -> str:
    """Retorna o endpoint do provedor selecionado."""
    provider = provider or get_provider()
    override = os.environ.get(f"{provider.name.upper()}_BASE_URL")
    return override or provider.base_url


def get_model(provider: Provider | None = None) -> str:
    """Retorna o id do modelo a usar, sobrescrevível com ``LLM_MODEL``."""
    provider = provider or get_provider()
    return os.environ.get("LLM_MODEL", provider.default_model)


def get_client(provider: Provider | None = None) -> OpenAI:
    """Constrói um cliente OpenAI apontado para o provedor selecionado."""
    provider = provider or get_provider()
    return OpenAI(api_key=get_api_key(provider), base_url=get_base_url(provider))


def export_environ(provider: Provider | None = None) -> None:
    """Publica a chave e o endpoint resolvidos como as próprias variáveis de ambiente do SDK.

    Permite que código que instancia o cliente por conta própria -- ``OpenAI()`` no
    ``harness/agent.py`` do curso -- chegue ao mesmo provedor.
    """
    provider = provider or get_provider()
    os.environ["OPENAI_API_KEY"] = get_api_key(provider)
    os.environ["OPENAI_BASE_URL"] = get_base_url(provider)


try:
    export_environ()
except RuntimeError:
    # Nenhuma chave configurada ainda. Importar não deve falhar -- get_client()
    # levanta o erro acionável quando um cliente for de fato necessário.
    pass
