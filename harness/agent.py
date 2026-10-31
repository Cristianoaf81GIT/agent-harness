import json
from typing import Any

from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam

from harness.config import MODEL
from harness.llm import get_client
from harness.tools import registry

client: OpenAI

SYSTEM_PROMPT: str = """You are a coding assistant running in a terminal, helping a developer with software engineering tasks.

Be concise. Prefer short, direct answers over long ones. When the user asks for code, return the code with minimal explanation unless they ask for more.

When returning code, use fenced code blocks and specify the language.
Also add code documentation, in python specifically, use google code style.

You have access to five filesystem tools — read, write, list, mkdir, delete — operating on a workspace directory. Use them whenever a task involves reading, modifying, or organizing files. Paths are relative to
the workspace root. Prefer reading and writing real files over describing them in conversation."""


def setupClient() -> None:
    """Configure the OpenAI client"""
    global client
    try:
        client = get_client()
        print(f"Client is using the model {MODEL}")
    except RuntimeError as exc:
        raise SystemExit(str(exc))


def run() -> None:
    """Run the agent's conversation loop until user quits...

    The conversation history. This is the entire memory of the agent.
    Every turn, we append to it and send the whole thing to the model.
    """

    setupClient()
    # a cada iteração a mensagem do system prompt permanecera a mesma permitindo ao modelo continuar considerando
    # as especificações de uso pre definidas
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]
    EXTRA_BODY: dict[str, Any] = {}

    print("Agent ready. Type 'quit' or 'exit' to leave.")

    while True:
        # get input from user
        user_input = input("you > ").strip()

        # allow user to leave cleanly
        if user_input in {"quit", "exit"}:
            print("\ngoodbye.")
            break

        # Skip empty lines
        if not user_input:
            continue

        # Append the user's message to the history
        messages.append({"role": "user", "content": user_input})

        # 4. call de model with available tools
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            extra_body=EXTRA_BODY,
            tools=registry.get_schemas(),  # pyright: ignore
        )

        message = response.choices[0].message
        # If the model asked for a tool call, handle it before producing
        # the user-facing reply. Minimum-viable dispatch: one round only.
        if message.tool_calls:
            # Step 1: record the model's tool-call message in history so the
            # upcoming tool-result messages have something to reference.
            messages.append(message)  # pyright: ignore

            # Step 2: run each requested tool and append its result to history,
            # using the matching tool_call_id so the model can pair them up.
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

            # Step 3: re-call the model now that the tool results are in
            # context. This second call produces the model's final text reply.
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                tools=registry.get_schemas(),  # pyright: ignore
            )
            message = response.choices[0].message

        # By here, `message` is the model's final text response for this turn —
        # either from the first call (no tools needed) or the second (after dispatch).
        assistant_text = message.content
        messages.append({"role": "assistant", "content": assistant_text})

        print(f"\nagent > {assistant_text}\n")


if __name__ == "__main__":
    run()
