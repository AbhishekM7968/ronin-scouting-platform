"""One-time local operator setup. Never invoke from a web request."""

import os
from pathlib import Path

from platform_store import PlatformStore


def main():
    root = os.environ.get("RONIN_DATA_DIR", "").strip()
    subject = os.environ.get("RONIN_BOOTSTRAP_GOOGLE_SUB", "").strip()
    if (
        not root
        or not Path(root).is_absolute()
        or not subject
        or not subject.isascii()
        or not subject.isdigit()
        or len(subject) > 255
    ):
        print(
            "Set the absolute data directory and your verified numeric Google subject before bootstrapping."
        )
        return 1
    try:
        PlatformStore(Path(root) / "platform.sqlite3").bootstrap_google_admin(subject)
    except (ValueError, OSError):
        print(
            "Administrator setup was not completed. Existing membership or storage must be checked."
        )
        return 1
    print("Initial administrator configured. Remove the bootstrap setting now.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
