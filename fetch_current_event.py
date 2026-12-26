"""Independent Phase 6B CLI. No source-setting changes or OpenAI integration."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import load_dotenv
from current_event_client import CurrentEventClient, path_identifier
from current_event_data import fetch_current_event
from data_safety import DataSafetyError, ensure_no_credentials
from inspect_lovat_event_data import sanitize
from lovat_client import LovatAPIError

ROOT = Path(__file__).resolve().parent


def save_event(event, destination):
    """Reject credential-bearing output rather than silently changing raw values."""
    ensure_no_credentials(event)
    if sanitize(event) != event:
        raise DataSafetyError(
            "Possible credentials in event response; output not saved."
        )
    text = json.dumps(event, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(text)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tournament", required=True)
    parser.add_argument("--team", type=int, required=True)
    parser.add_argument("--include-notes", action="store_true")
    args = parser.parse_args(argv)
    load_dotenv(ROOT / ".env")
    try:
        path_identifier(args.tournament)
        event = fetch_current_event(
            CurrentEventClient(), args.tournament, args.team, args.include_notes
        )
        filename = f"{args.tournament}-team-{args.team}.json"
        save_event(event, ROOT / "output" / "current_event" / filename)
    except (LovatAPIError, ValueError, OSError, DataSafetyError):
        print(
            "Unable to fetch or save current-event data. Check inputs, local credentials and output permissions."
        )
        return 1
    print(f"Saved current-event data to output/current_event/{filename}")
    print(
        f"Team {args.team}: {len(event['matches'])} scheduled team-matches; "
        f"{sum(len(m['reports']) for m in event['matches'])} report headers retrieved."
    )
    if not event["complete"]:
        print(
            "Partial retrieval: inspect errors in the saved JSON. Missing data is not zero."
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
