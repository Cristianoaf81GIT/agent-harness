from harness.config import MODEL
from harness.llm import get_client
from openai import OpenAI


client: OpenAI

def setupClient() -> None:
    """Configure the OpenAI client
    """
    global client
    try:
        client = get_client()
        print(f"Client is using the model {MODEL}")
    except RuntimeError as re:
        raise SystemExit(str(re))


def run() -> None:
    """Run the agent's conversation loop until user quits...

    The conversation history. This is the entire memory of the agent.
    Every turn, we append to it and send the whole thing to the model.
    """

    setupClient()

    messages: list[dict[str, str]] = []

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
        messages.append({
            "role": "user",
            "content": user_input
        })

        response = client.chat.completions.create(
            model=MODEL,
            messages=messages
        )

        # Extract the assistant's reply
        assistant_message = response.choices[0].message.content

        messages.append({
            "role": "assistant",
            "content": assistant_message
        })

        print(f"\nagent > {assistant_message}\n")



if __name__ == '__main__':
    run()

