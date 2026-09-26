"""Phase 2: fetch and display the raw Team 7447 analysis."""

import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from lovat_client import LovatAPIError, LovatClient


def main():
    # Load .env beside this file, even when launched from another directory.
    load_dotenv(Path(__file__).resolve().parent / ".env")
    try:
        raw_analysis = LovatClient().get_team_analysis(7447)
    except LovatAPIError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(json.dumps(raw_analysis, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
