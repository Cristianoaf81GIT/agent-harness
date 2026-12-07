# Agent Harness

A from-scratch coding-agent harness written in Python. It follows the
nine-chapter [harness-course-build](https://github.com/coderonfleek/harness-course-build)
course and currently implements the first four chapters: a conversation loop,
a provider abstraction, a tool registry, workspace-scoped filesystem tools,
git tools, and a shell tool.

The project is intentionally small and readable. Each layer is added one
capability at a time, so the code stays close to the concepts it demonstrates.

## Status

| Capability | State |
| --- | --- |
| Conversation loop | Implemented |
| OpenAI-compatible provider abstraction | Implemented |
| Tool registry and schema generation | Implemented |
| Filesystem tools (`read`, `write`, `list`, `mkdir`, `delete`) | Implemented |
| Git tools (`status`, `diff`, `log`, `commit`, `checkout`, `branch`) | Implemented |
| Bash tool | Implemented |
| `AGENTS.md` cross-session memory | Loader implemented; not yet wired into the agent loop |
| Context compaction / truncation | Not yet |
| Streaming responses | Not yet |
| OS-level sandboxing and permission prompts | Not yet |

## Requirements

- Python 3.10 or newer (the code uses `X | None` type syntax).
- `git` on `PATH` for the git tools.
- A POSIX shell for the `bash` tool. Linux, macOS, and WSL are the natural
  environments; on native Windows `shell=True` uses `cmd.exe`, so WSL is
  recommended.
- Optional: [Ollama](https://ollama.com) for local, key-free inference.

Runtime dependencies are listed in `requirements.txt`:

```text
openai>=1.50.0
python-dotenv>=1.0.0
```

The OpenAI SDK pulls in `pydantic`, which the tool registry uses to derive
JSON schemas from Python type hints.

## Quick start

Clone the repository and run everything from its root:

```bash
git clone <repository-url>
cd agent-harness

python -m venv .venv
source .venv/bin/activate          # macOS/Linux/WSL
# .venv\Scripts\activate           # Windows

pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set the API key for your provider. Then start the agent:

```bash
python -m harness.agent
```

> The course's original setup keeps the virtual environment one level above
> the repository. Either layout works; just activate the environment and run
> the commands from the repository root. `.venv/` is ignored by git.

The workspace path is resolved relative to the current directory, so running
from the repository root matters. Use `python -m harness.agent`, not
`python harness/agent.py`: the latter puts `harness/` on `sys.path` and breaks
the `from harness.config import MODEL` import.

## Configuration

### Providers

The harness talks to any OpenAI-compatible endpoint. The provider is selected
with `LLM_PROVIDER`; each preset supplies its own API key variable, endpoint,
and default model.

| `LLM_PROVIDER` | Key variable | Default model | Endpoint |
| --- | --- | --- | --- |
| `groq` (default) | `GROQ_API_KEY` | `openai/gpt-oss-120b` | `https://api.groq.com/openai/v1` |
| `openai` | `OPENAI_API_KEY` | `gpt-4o-mini` | `https://api.openai.com/v1` |
| `free_ai` | `FREE_API_KEY` | `qwen7b` | `https://api.free.ai/v1` |
| `ollama` | `OLLAMA_API_KEY` (optional) | `granite4:3b` | `http://127.0.0.1:11434/v1` |

Groq has a free tier with no credit card. Get a key at
[console.groq.com/keys](https://console.groq.com/keys). Free.ai also has a
free tier with a daily token allowance; get a key at
[free.ai/account/?tab=api](https://free.ai/account/?tab=api).

On Groq, `openai/gpt-oss-20b` is a lighter alternative to the 120B model if
you hit rate limits. Set it with `LLM_MODEL`:

```bash
LLM_MODEL=openai/gpt-oss-20b
```

### Resolution rules

Configuration is resolved in `harness/llm.py`:

1. `.env` is loaded with `python-dotenv`. Variables already exported in the
   process take precedence over `.env`.
2. `LLM_PROVIDER` selects the preset. The default is `groq`.
3. The API key comes from the provider's key variable. `groq` and `openai`
   fall back to `OPENAI_API_KEY` when their own key is absent. `free_ai` does
   **not** use that fallback, because that endpoint rejects OpenAI keys.
   Ollama supplies the placeholder `ollama` because the OpenAI SDK requires a
   non-empty credential.
4. `<PROVIDER>_BASE_URL` overrides the preset endpoint, for example
   `GROQ_BASE_URL`, `FREE_AI_BASE_URL`, or `OLLAMA_BASE_URL`.
5. `LLM_MODEL`, when set, overrides the preset's default model and applies to
   whichever provider is active.
6. Importing `harness.llm` publishes the resolved key and endpoint as
   `OPENAI_API_KEY` and `OPENAI_BASE_URL`, overwriting any existing values in
   the process, so code that creates a bare `OpenAI()` client reaches the same
   provider.

A minimal `.env` for Groq:

```bash
LLM_PROVIDER=groq
GROQ_API_KEY=gsk-...
# LLM_MODEL=openai/gpt-oss-120b
```

See `.env.example` for every option.

### Switching providers

Changing providers is normally a one-line change:

```diff
- LLM_PROVIDER=groq
+ LLM_PROVIDER=ollama
```

Leave `LLM_MODEL` commented out so each provider uses its own default. If you
pin `LLM_MODEL`, remember that it applies to every provider; switching from
Groq to Ollama without unsetting it will ask Ollama for a model it does not have.
The current `.env` pins `LLM_MODEL=openai/gpt-oss-120b`, so remove that line
before switching to a local provider.

You can also override the provider for a single run:

```bash
LLM_PROVIDER=ollama python -m harness.agent
```

### Local models with Ollama

Ollama serves an OpenAI-compatible endpoint, so no code changes are needed:

```bash
ollama serve
ollama pull granite4:3b
```

Then set `LLM_PROVIDER=ollama` in `.env` or on the command line. The preset's
local model is `granite4:3b`. Tool-calling support varies between local models
(`gemma2:2b`, for example, did not work reliably with this harness), so pick a
model that handles tools if your tasks depend on them.

Larger local models also work, for example `qwen3:1.7b`. `qwen3` is a
*thinking* model: its reasoning tokens can consume the output budget unless
you disable them. The current `agent.py` leaves `EXTRA_BODY` empty; if you
switch to a thinking model, set it to:

```python
EXTRA_BODY = {"reasoning_effort": "none"}
```

and pass it to both `chat.completions.create()` calls in the loop.

Ollama keeps models resident for five minutes after the last request. Run
`ollama stop granite4:3b` to release the memory immediately.

## Running

Start the interactive agent:

```bash
python -m harness.agent
```

Type `quit` or `exit` to leave. The agent prints its resolved model on startup,
then accepts one prompt at a time:

```text
you > create hello.py in the workspace with a friendly greeting
```

Run the smoke test (this makes a real API call):

```bash
python smoke.py
```

Expected output is a short confirmation such as:

```text
setup works
```

Inspect the resolved provider, model, and endpoint without making a request:

```bash
python -c "from harness.llm import get_base_url, get_model, get_provider; p = get_provider(); print(p.name, get_model(), get_base_url())"
```

## How it works

### Conversation loop

`harness/agent.py` implements the entire loop:

1. Build a `messages` list with one system message.
2. Read a line from the user and append it as a `user` message.
3. Call `client.chat.completions.create()` with the full history and the
   registered tool schemas.
4. If the model returns tool calls, append the assistant's tool-call message,
   dispatch each call, and append one `tool` message per result using the
   matching `tool_call_id`.
5. Call the model again to obtain the final text response, print it, and
   append it to the history.

The history is held in memory for the lifetime of the process. There is no
session file, database, or automatic transcript persistence.

The current implementation handles **one tool-dispatch round per user turn**.
If the second model response also contains tool calls, they are not executed;
the loop treats that response as final text. Extending the loop to keep
dispatching until the model stops asking for tools is a natural next step.

### System prompt

The runtime prompt is the `SYSTEM_PROMPT` string in `harness/agent.py`. It
defines the assistant's identity, output conventions, available tools, and
workspace rules.

`harness/system_prompt.txt` and `notes/system-prompt.txt` are reference copies
and are **not** loaded at runtime. `harness/system_prompt.txt` predates the
tool work and still describes a tool-less assistant.

### Tool registry

`harness/tools/registry.py` provides a small `@tool` decorator and a global
registry:

- The function name becomes the tool name.
- The docstring becomes the tool description.
- Parameter types are converted to a JSON schema with pydantic's
  `TypeAdapter`.
- `get_schemas()` returns the tools in the OpenAI `tools=` format.
- `dispatch(name, arguments)` calls the function and always returns a string.
  Unknown tools and exceptions become readable `error: ...` strings so the
  model can recover instead of crashing the loop.

To add a tool, write a typed function with a docstring, decorate it with
`@tool`, and import its module for side effects in `harness/tools/__init__.py`.

### Tools

| Category | Tools | Behavior |
| --- | --- | --- |
| Filesystem | `read`, `write`, `list`, `mkdir`, `delete` | Paths resolve inside `workspace/`; `write` creates parent directories; `delete` refuses directories. |
| Git | `git_status`, `git_diff`, `git_log`, `git_commit`, `git_checkout`, `git_branch` | Run with `cwd=workspace/`, argument-list form, and a 10-second timeout. `git_commit` stages all changes with `git add -A`. |
| Shell | `bash` | Runs a command string with `shell=True`, `cwd=workspace/`, and a 60-second timeout. Returns stdout, appends stderr when present, and prefixes non-zero exits with `[bash exit N]`. |

The `bash` tool is the escape hatch for anything the dedicated tools do not
cover: running scripts, invoking system utilities, installing packages, and
exploring the environment.

### Workspace

`workspace/` is the agent's working directory and the scope for the
filesystem and git tools. It is created automatically if missing, and
`harness/tools/git.py` initializes it as a git repository on first import,
including a local `agent` / `agent@harness.local` commit identity.

The workspace has its own git history and is ignored by the parent repository
via `.gitignore`. It is safe for the agent to create files, commit, branch,
and check out revisions there without affecting the harness source.

`workspace/AGENTS.md` is intended to be the agent's durable memory across
sessions. The harness ships a template and a loader for it, but the loader is
not yet called by `agent.py` (see below).

### Cross-session memory

`harness/memory/agents_md.py` exposes `load_agents_md()`:

- If `workspace/AGENTS.md` does not exist, it writes a sectioned template.
- It returns the file contents, ready to be injected as a system message.

The module is implemented but **not wired into the conversation loop yet**.
The inline system prompt already tells the model about `AGENTS.md`, but the
file is not automatically loaded into context. The next step is to call
`load_agents_md()` at startup and append its contents as a second system
message.

## Project layout

```text
agent-harness/
├── harness/
│   ├── agent.py              # conversation loop and tool dispatch
│   ├── config.py             # MODEL, resolved from the active provider
│   ├── llm.py                # provider presets, key/endpoint resolution, client
│   ├── system_prompt.txt     # reference prompt (not loaded at runtime)
│   ├── memory/
│   │   ├── __init__.py
│   │   └── agents_md.py      # AGENTS.md template and loader
│   └── tools/
│       ├── __init__.py       # imports tool modules for registration side effects
│       ├── registry.py       # @tool decorator, schema generation, dispatch
│       ├── filesystem.py     # read, write, list, mkdir, delete
│       ├── git.py            # git_status, git_diff, git_log, git_commit, ...
│       └── bash.py           # shell command execution
├── notes/                    # chapter notes and design decisions
├── workspace/                # agent sandbox (git-ignored by the parent repo)
├── smoke.py                  # one-request provider smoke test
├── requirements.txt
├── .env.example
└── README.md
```

## Safety model

- **Filesystem paths are constrained in code.** `_resolve_path()` canonicalizes
  each path and rejects anything that escapes `workspace/`, including `..`
  traversal and absolute paths outside the sandbox.
- **Git commands are scoped in code.** The working directory is pinned to
  `workspace/`, and commands use the argument-list form rather than a shell.
- **The shell is not sandboxed.** `bash` runs with `workspace/` as its current
  directory, but `shell=True` means it can use absolute paths, `cd ..`, the
  network, and any program available to the host user. It can read `.env`,
  modify the active Python environment with `pip install`, and access files
  outside the workspace. The prompt asks the model to stay in the workspace;
  that is a soft constraint, not an enforced one. Run the harness in a
  disposable environment or container if you do not trust the model or the
  prompts it receives.
- **Destructive operations have no confirmation step.** `delete`,
  `git_checkout`, and `bash` execute immediately. `delete` refuses
  directories, but `bash` can still remove them, and `git_checkout` can
  discard uncommitted changes.
- **`.env` is git-ignored.** Keep API keys out of commits and out of the
  workspace.

## Known limitations

- Only one tool-dispatch round is handled per user turn.
- `AGENTS.md` is not loaded automatically yet, despite the system prompt
  describing it as automatic.
- Conversation history is in-memory only; quitting loses the transcript.
- No context-window management, compaction, or summarization. Long sessions
  will eventually exceed the model's limit.
- No streaming; responses appear only after the full completion arrives.
- No permission system, approval prompts, or OS-level sandbox.
- Git support is local-only: no `push`, `pull`, `fetch`, `merge`, `stash`, or
  `rebase`.
- No web search or external retrieval.
- `smoke.py` is the only automated check; there is no unit or integration
  test suite.
- `pydantic` is imported directly but is not listed in `requirements.txt`; it
  currently arrives transitively with the OpenAI SDK.
- There is no `pyproject.toml` or package metadata; the harness runs from a
  checkout rather than as an installed package.
- `harness/system_prompt.txt` is stale and unused. Edit `SYSTEM_PROMPT` in
  `harness/agent.py` to change runtime behavior.
- The workspace path is resolved from the current working directory, so run
  the agent from the repository root.

## Troubleshooting

**`ModuleNotFoundError: No module named 'harness'`**
Run from the repository root with `python -m harness.agent`, not
`python harness/agent.py`.

**`No API key found`**
Set the key for the active provider in `.env`, or export it in the shell.
Check that `LLM_PROVIDER` and the key variable match.

**`Unknown LLM provider`**
Use one of `groq`, `openai`, `free_ai`, or `ollama`. The error message lists
the available names.

**Ollama connection refused**
Start the server with `ollama serve`, then pull the model named by
`LLM_MODEL` or the provider default.

**Ollama asks for a model that does not exist**
`LLM_MODEL` is probably pinned to a Groq or OpenAI model. Unset it so Ollama
uses `granite4:3b`.

**Git commits fail with an unknown author**
The git tools configure a local identity when they initialize
`workspace/.git`. If that repository already existed without a configuration,
set one manually:

```bash
git -C workspace config user.name agent
git -C workspace config user.email agent@harness.local
```

**The model ignores tools or returns malformed calls**
Small local models are less reliable at tool calling. Try a larger model or a
hosted provider.

## Notes and references

- `notes/` contains chapter notes on system prompts, git versioning,
  multi-session tasks, the bash tool, and provider pricing.
- The reference implementation for the course is
  [coderonfleek/harness-course-build](https://github.com/coderonfleek/harness-course-build).
- `.env.example` documents every supported provider variable and its
  resolution rules.
