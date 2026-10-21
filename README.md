A from-scratch agent harness, built over the course of nine chapters.

## Setup

1. Clone the repo and `cd` into it.
2. Create a virtual environment. It lives one level up, next to the repo:

```
   cd ..
   python -m venv .venv
   source .venv/bin/activate   # macOS/Linux
   .venv\Scripts\activate      # Windows
```

1. Install dependencies:

```
   pip install -r requirements.txt
```

1. Copy `.env.example` to `.env` and fill in your API key.

## LLM provider

The harness talks to an OpenAI-compatible endpoint, so the provider is a
configuration detail. The default is [Groq](https://console.groq.com/keys),
which has a free tier with no credit card:

```bash
LLM_PROVIDER=groq            # default
GROQ_API_KEY=gsk-...         # console.groq.com/keys
LLM_MODEL=openai/gpt-oss-120b
```

To use the official OpenAI API instead, set `LLM_PROVIDER=openai` and
`OPENAI_API_KEY`. `openai/gpt-oss-20b` is a faster, cheaper alternative to the
120B model if you hit rate limits.

`harness/llm.py` resolves the provider and builds the client.
`harness/config.py` holds `MODEL` and picks up the other constants as each
chapter lands. Importing `harness.llm` also publishes the resolved key and
endpoint as `OPENAI_API_KEY` / `OPENAI_BASE_URL`, so a bare `OpenAI()` — as
used in the course's `harness/agent.py` — reaches the same provider.

## Running

Smoke test:

```bash
python smoke.py
```

Expected output:

```
setup works
```

Check the resolved configuration without making a request:

```bash
python -c "from harness.llm import get_model, get_provider; p = get_provider(); print(p.name, get_model(), get_base_url())"
```
