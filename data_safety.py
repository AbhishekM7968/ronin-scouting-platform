"""Prevent configured credentials from entering prompts, reports, or JSON files."""

import json
import os
import re


class DataSafetyError(Exception):
    pass


def ensure_no_credentials(data):
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    for name in ("LOVAT_TOKEN", "OPENAI_API_KEY"):
        secret = os.environ.get(name, "").strip()
        if secret and not secret.startswith("your_") and secret in text:
            raise DataSafetyError(
                "Credential detected in output/context; operation stopped without displaying it."
            )
    if re.search(r"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b", text):
        raise DataSafetyError(
            "Credential-like value detected; operation stopped without displaying it."
        )
