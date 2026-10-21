from harness.config import MODEL
from harness.llm import get_client


def main() -> None:
    try:
        client = get_client()
    except RuntimeError as exc:
        raise SystemExit(str(exc))

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": "Say 'setup' works and nothing else.",
            }
        ],
    )

    print(response.choices[0].message.content)


if __name__ == "__main__":
    main()
