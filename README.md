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
```

Leave `LLM_MODEL` unset and each provider falls back to its own default
(`openai/gpt-oss-120b` for Groq, `qwen7b` for Free.ai, `qwen3:1.7b` for Ollama).
Set it only to pin a specific model. That keeps switching providers to a single
line — see [Switching providers](#switching-providers).

To use the official OpenAI API instead, set `LLM_PROVIDER=openai` and
`OPENAI_API_KEY`. `openai/gpt-oss-20b` is a faster, cheaper alternative to the
120B model if you hit rate limits.

[Free.ai](https://free.ai/api/) is another free, OpenAI-compatible option with a
daily token allowance. Set `LLM_PROVIDER=free_ai` and provide `FREE_API_KEY`
(the key also lives in your shell profile):

```bash
LLM_PROVIDER=free_ai
FREE_API_KEY=sk-free-...     # free.ai/account/?tab=api
```

`harness/llm.py` resolves the provider and builds the client.
`harness/config.py` holds `MODEL` and picks up the other constants as each
chapter lands. Importing `harness.llm` also publishes the resolved key and
endpoint as `OPENAI_API_KEY` / `OPENAI_BASE_URL`, so a bare `OpenAI()` — as
used in the course's `harness/agent.py` — reaches the same provider.

## Running locally (no API key, no GPU)

[Ollama](https://ollama.com) serves an OpenAI-compatible endpoint, so the
harness talks to it unchanged. It runs on CPU and stays inside a couple of GB
of RAM.

```bash
ollama serve                # start the server
ollama pull qwen3:1.7b      # 1.4 GB on disk, ~1.9 GB RAM
```

## Switching providers

Groq is the default. When you run out of tokens, switching to the local model
is a single line in `.env`:

```diff
- LLM_PROVIDER=groq
+ LLM_PROVIDER=ollama
```

Nothing else needs to change: `LLM_MODEL` is commented out, so Ollama picks up
its own default (`qwen3:1.7b`) instead of inheriting the Groq model id. Start
`ollama serve` first, then run the agent again.

To go back, restore `LLM_PROVIDER=groq`. You can also override per run without
touching `.env`:

```bash
LLM_PROVIDER=ollama python -m harness.agent
```

If you *do* pin `LLM_MODEL` in `.env`, remember it applies to whichever provider
is active — that is the one case where the provider and the model can disagree.

`OLLAMA_API_KEY` is optional — Ollama ignores the credential, but the OpenAI
SDK refuses to start without one, so the provider supplies the placeholder
`ollama` when nothing is configured.

Models small enough for a laptop, measured on a 16-thread CPU:

| Model | Disk | RAM | Speed | Tool calling |
| --- | --- | --- | --- | --- |
| `qwen3:0.6b` | 522 MB | ~1.2 GB | ~31 tok/s | yes |
| `qwen3:1.7b` | 1.4 GB | ~1.9 GB | ~14 tok/s | yes |

`qwen3` is a *thinking* model. Ollama ignores `think: false` on the
`/v1/chat/completions` route, so pass `reasoning_effort: "none"` instead —
otherwise the reasoning tokens eat your `max_tokens` budget and the reply can
come back empty:

```python
response = client.chat.completions.create(
    model=MODEL,
    messages=messages,
    extra_body={"reasoning_effort": "none"},
)
```

Free models stay resident for five minutes after the last request. Run
`ollama stop qwen3:1.7b` to release the memory immediately.

## Running

Run the agent:

```bash
python -m harness.agent
```

Use `-m` — `python harness/agent.py` puts `harness/` on `sys.path` instead of
the repo root, and the `from harness.config import MODEL` import fails with
`ModuleNotFoundError: No module named 'harness'`.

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
