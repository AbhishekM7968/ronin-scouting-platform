"""Prepare Phase 6C from a saved Phase 6B file; never fetch or call a model."""

import argparse
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import load_dotenv
from current_event_client import path_identifier
from current_event_strategy import (
    build_current_event_strategy,
    canonical_json,
    source_hash,
)
from data_safety import DataSafetyError, ensure_no_credentials
from fetch_current_event import save_event
from inspect_lovat_event_data import sanitize

ROOT = Path(__file__).resolve().parent


def save_prepared(raw, compact, output_dir):
    """Write the immutable audit snapshot first, then atomically replace compact output."""
    for value in (raw, compact):
        ensure_no_credentials(value)
        if sanitize(value) != value:
            raise DataSafetyError("Possible credentials; output refused.")
    digest = source_hash(raw)
    if compact["audit"]["sourceSha256"] != digest:
        raise ValueError("Audit hash mismatch.")
    event = path_identifier(compact["tournamentKey"])
    team = compact["teamNumber"]
    if type(team) is not int or team <= 0:
        raise ValueError("Invalid team number.")
    folder = output_dir / "audit"
    folder.mkdir(parents=True, exist_ok=True)
    audit = folder / f"{digest}.json"
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=folder, delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(canonical_json(raw))
        try:
            # A hard link publishes a complete file but cannot overwrite an existing snapshot.
            os.link(temporary, audit)
        except FileExistsError:
            if audit.is_symlink() or audit.read_text(
                encoding="utf-8"
            ) != canonical_json(raw):
                raise ValueError(
                    "Existing audit snapshot does not match its hash."
                ) from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    destination = output_dir / f"{event}-team-{team}-strategy.json"
    save_event(compact, destination)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="Saved Phase 6B JSON file")
    parser.add_argument(
        "--scouting-team",
        type=int,
        help="Team providing scouting, not necessarily the robot being analyzed",
    )
    args = parser.parse_args(argv)
    load_dotenv(
        ROOT / ".env"
    )  # Existing secrets are used only to block accidental output, never for a request.
    try:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        compact = build_current_event_strategy(raw, args.scouting_team)
        save_prepared(raw, compact, ROOT / "output" / "current_event")
        original_bytes = len(canonical_json(raw).encode("utf-8"))
        compact_bytes = len(canonical_json(compact).encode("utf-8"))
    except (OSError, ValueError, TypeError, KeyError, DataSafetyError):
        print(
            "Unable to prepare current-event data. Check the input, audit snapshot and output permissions. No API requests were made."
        )
        return 1
    print(
        "Saved compact strategy data and hashed audit snapshot under output/current_event/."
    )
    print(
        f"Minified UTF-8 bytes: original={original_bytes}; compact={compact_bytes}; "
        f"reduction={100 * (1 - compact_bytes / original_bytes):.1f}%."
    )
    counts = compact["coverage"]["derivedCounts"]
    print(
        f"Retained {counts['scheduleEntriesRetained']} match entries and {counts['retainedReportObjects']} report objects."
    )
    if compact["coverage"]["sourceComplete"] is not True:
        print(
            "Source retrieval was partial; its errors and unresolved entries remain visible."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
