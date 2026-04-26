import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY")

QWEN_MODEL = "qwen3.6-plus"


def main(query: str = "Hi!"):
    if not DASHSCOPE_API_KEY:
        raise ValueError("DASHSCOPE_API_KEY is empty.")

    client = OpenAI(
        api_key=DASHSCOPE_API_KEY,
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

    response = client.chat.completions.create(
        model=QWEN_MODEL,
        messages=[{"role": "user", "content": query}],
        extra_body={"enable_thinking": False},
    )

    print("=" * 60)
    print("Full response object:")
    print("=" * 60)
    print(response)

    print("\n" + "=" * 60)
    print("LLM output (message content):")
    print("=" * 60)
    print(response.choices[0].message.content)


if __name__ == "__main__":
    query = ""  # We add prompt here.
    main(query)
