import json
from typing import Any
from pathlib import Path

from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam

from harness.config import MODEL, STEP_BUDGET
from harness.llm import get_client
from harness.memory import load_agents_md
from harness.tools import registry

client: OpenAI

SYSTEM_PROMPT: str = """
    You are a coding assistant running in a terminal, helping a developer with software engineering tasks.

    Be concise. Prefer short, direct answers over long ones. When the user asks for code, return the code with minimal explanation unless they ask for more.

    When returning code, use fenced code blocks and specify the language.

    You have access to five filesystem tools — read, write, list, mkdir, delete — operating on a workspace directory. Use them whenever a task involves reading, modifying, or organizing files. Paths are relative to
    the workspace root. Prefer reading and writing real files over describing them in conversation.

    You also have six git tools — git_status, git_diff, git_log, git_commit, git_checkout, git_branch — for versioning your work. The workspace is
    already initialized as a git repo. Use git to:
    - Commit frequently. Small, focused commits are easier to roll back.
    - Commit before doing anything risky (large rewrites, deleting files, restructuring). A commit before the risky step gives you a recovery point.
    - Write meaningful commit messages — describe what changed and why, in the present tense (e.g., "add user authentication module").
    - Branch experiments. When trying an alternative approach, create a branch first so the main line of work stays intact.

    You have one more tool: `bash`. It executes shell commands in the           
    workspace with full shell interpretation — pipes, redirects, and command
    chaining all work. Use bash for anything the specific tools above don't
    cover: running scripts (python foo.py, node foo.js), invoking system
    utilities (grep, find, curl, wc, sort, awk), installing packages
    (pip install ...), or exploring the environment (ls, pwd, which python).

    Prefer the specific tools when they apply. If the task is to read a
    file, use `read`, not `bash("cat file.md")`. If the task is to commit,
    use `git_commit`, not `bash("git commit ...")`. The specific tools are
    safer, faster, and clearer to trace. Reach for `bash` when the specific
    tools don't cover what you need — which is often, because software work
    is varied.

    Bash commands see the workspace as their working directory. `cd` inside
    a bash command does not persist to the next tool call; each bash
    invocation starts fresh from the workspace root.

    The workspace contains an `AGENTS.md` file — your durable memory across sessions. It is automatically loaded into your context at the start of
    every session. Update it (using the `write` tool) when you learn something worth remembering for future sessions. Good things to write:
    - Project context: what this codebase is, what it does, who uses it
    - Conventions you've observed: code style, libraries, naming patterns
    - Decisions that have been made and the reasoning behind them
    - Gotchas: quirks, non-obvious dependencies, things that have tripped up earlier sessions
    - Active tasks: what's currently being worked on (clear when complete)

    When updating AGENTS.md, preserve the existing structure (the section headings). Add to the relevant section instead of replacing the whole file. If the section starts with a parenthetical hint like "(What is
    this project?)", replace the hint with real content as you fill it in.
"""


def setupClient() -> None:
    """Configura o cliente OpenAI"""
    global client
    try:
        client = get_client()
        print(f"Client is using the model {MODEL}")
    except RuntimeError as exc:
        raise SystemExit(str(exc))


def run() -> None:
    """Executa o loop de conversa do agente até o usuário sair.

    O histórico de conversa. Esta é toda a memória do agente.
    A cada turno, anexamos a ela e enviamos tudo ao modelo.
    """

    setupClient()
    # a cada iteração a mensagem do system prompt permanecera a mesma permitindo ao modelo continuar considerando
    # as especificações de uso pre definidas

    agents_md: str = load_agents_md()

    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": agents_md},
    ]

    EXTRA_BODY: dict[str, Any] = {}

    print("Agent ready. Type 'quit' or 'exit' to leave.")

    while True:
        # obtém a entrada do usuário
        user_input = input("you > ").strip()

        # permite ao usuário sair de forma limpa
        if user_input in {"quit", "exit"}:
            print("\\ngoodbye.")
            break

        # Ignora linhas vazias
        if not user_input:
            continue

        # Adiciona a mensagem do usuário ao histórico
        messages.append({"role": "user", "content": user_input})

        # 4. chama o modelo com as ferramentas disponíveis
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            extra_body=EXTRA_BODY,
            tools=registry.get_schemas(),  # pyright: ignore
        )

        message = response.choices[0].message
        # Se o modelo solicitou uma chamada de ferramenta, trata antes de produzir
        # a resposta voltada ao usuário. Despacho mínimo viável: apenas uma rodada.
        if message.tool_calls:
            # Passo 1: registra a mensagem de chamada de ferramenta do modelo no histórico para que as
            # mensagens de resultado da ferramenta subsequentes tenham algo a referenciar.
            messages.append(message)  # pyright: ignore

            # Passo 2: executa cada ferramenta solicitada e anexa seu resultado ao histórico,
            # usando o tool_call_id correspondente para que o modelo possa emparelhá-los.
            for call in message.tool_calls:
                arguments = json.loads(call.function.arguments)  # pyright: ignore
                result = registry.dispatch(call.function.name, arguments)  # pyright: ignore
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result,
                    }
                )

            # Passo 3: chama novamente o modelo agora que os resultados das ferramentas estão em
            # contexto. Esta segunda chamada produz a resposta textual final do modelo.
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=registry.get_schemas(),  # pyright: ignore
            )
            message = response.choices[0].message

        # A partir daqui, `message` é a resposta textual final do modelo para este turno —
        # seja da primeira chamada (sem ferramentas necessárias) ou da segunda (após o despacho).
        assistant_text = message.content
        messages.append({"role": "assistant", "content": assistant_text})  # pyright: ignore

        print(f"\\nagent > {assistant_text}\\n")


def run_reac_loop():
    """Executa o loop de conversa do agente até o usuário sair."""

    setupClient()

    STEP_BUDGET: int = 25

    BUDGET_HIT_MESSAGE = """\\
        You've reached the step budget for this turn (25 tool calls). Do not make
        any more tool calls. Instead, respond directly to the user with:

        1. What you accomplished in this turn.
        2. What remains to be done.
        3. What the user should ask next to continue the work.

        Your response will be the final message for this turn. The user will
        reply to it and you can continue from there.
    """

    # Carrega o AGENTS.md e monta a lista inicial de mensagens.
    # A primeira mensagem de sistema é o prompt do harness; a segunda é a
    # memória acumulada do projeto.
    agents_md: str = load_agents_md()

    # O histórico de conversa. Esta é toda a memória do agente.
    # A cada turno, anexamos a ela e enviamos tudo ao modelo.
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": agents_md},
    ]

    print("Agent ready. Type 'quit' or 'exit' to leave.\\n")

    while True:
        # 1. Obtém a entrada do usuário
        user_input = input("you > ").strip()

        # 2. Permite ao usuário sair de forma limpa
        if user_input in {"quit", "exit"}:
            print("Goodbye.")
            break

        # Ignora linhas vazias sem fazer chamada ao modelo
        if not user_input:
            continue

        # 3. Adiciona a mensagem do usuário ao histórico
        messages.append({"role": "user", "content": user_input})

        # Loop completo de despacho ReAct — substitui o despacho de uma única rodada
        step_count = 0
        while True:
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=registry.get_schemas(),  # pyright: ignore
            )
            message = response.choices[0].message

            if not message.tool_calls:
                break

            if step_count >= STEP_BUDGET:
                messages.append({"role": "system", "content": BUDGET_HIT_MESSAGE})  # pyright: ignore
                response = client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    tools=registry.get_schemas(),  # pyright: ignore
                    tool_choice="none",
                )
                message = response.choices[0].message
                break

            messages.append(message)  # pyright: ignore

            for call in message.tool_calls:
                arguments = json.loads(call.function.arguments)  # pyright: ignore
                result = registry.dispatch(call.function.name, arguments)  # pyright: ignore
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result,
                    }
                )

            step_count += 1

        # Após o loop: `message.content` deve ter texto real. Se não tiver,
        # algo inesperado aconteceu (caso extremo raro da API ou bug na
        # lógica de terminação do loop). Levanta erro em vez de substituir
        # silenciosamente por um placeholder — fallbacks silenciosos
        # escondem problemas reais.
        if not message.content:
            raise RuntimeError(
                "Loop terminated but message.content is empty. "
                "This shouldn't happen — check the API response and the "
                "termination logic."
            )

        assistant_text = message.content
        messages.append({"role": "assistant", "content": assistant_text})  # pyright: ignore

        print(f"\\nagent > {assistant_text}\\n")


if __name__ == "__main__":
    # run()
    run_reac_loop()
