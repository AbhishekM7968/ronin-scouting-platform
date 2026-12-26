"""Explicit one-time vocabulary download; never calls OpenAI or Lovat APIs."""

import os
from pathlib import Path


def main():
    import tiktoken

    folder = Path(__file__).resolve().parent / ".venv/tokenizer-cache"
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(folder))
    encoding = tiktoken.get_encoding("o200k_base")
    print(f"Tokenizer ready: {encoding.name}. Vocabulary cached locally.")


if __name__ == "__main__":
    main()
