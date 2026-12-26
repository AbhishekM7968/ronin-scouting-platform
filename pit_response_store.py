"""Store original pit responses without merging or claiming verification."""

import hashlib
import json
import re
from datetime import datetime, timezone

from data_safety import ensure_no_credentials
from hardware_store import identity


def team_number(value):
    """Accept a number, optionally followed by a human-readable team name."""
    text = str(value).strip()
    match = re.fullmatch(
        r"(\d{1,6})(?:\s*(?:-\s*|\s+)[A-Za-z][A-Za-z0-9 .&\'-]*)?", text
    )
    if not match or int(match.group(1)) <= 0:
        raise ValueError("Team number is missing or ambiguous.")
    return int(match.group(1))


class PitResponseStore:
    def __init__(self, hardware):
        self.hardware = hardware

    def _initialize(self):
        self.hardware._initialize()
        with self.hardware._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pit_source_responses (
                fingerprint TEXT PRIMARY KEY, source TEXT NOT NULL, season INTEGER NOT NULL,
                event_key TEXT NOT NULL, team INTEGER NOT NULL, submitted TEXT,
                original_json TEXT NOT NULL, imported_at TEXT NOT NULL)""")

    def import_rows(self, values, source, season, event_key):
        identity(1, season, event_key)
        if not event_key or not isinstance(values, list) or not values:
            raise ValueError("Select an event and a nonempty response sheet.")
        headers = values[0]
        if (
            not isinstance(headers, list)
            or len(headers) != len(set(headers))
            or "Team Number" not in headers
        ):
            raise ValueError("Response sheet needs unique headers and Team Number.")
        if len(values) > 501:
            raise ValueError("More than 500 rows; no responses imported.")
        prepared = []
        invalid = []
        for rownum, row in enumerate(values[1:], 2):
            if not isinstance(row, list) or len(row) > len(headers):
                raise ValueError("Unexpected response format.")
            if not any(str(v).strip() for v in row):
                continue
            original = {
                h: str(row[i]) if i < len(row) else "" for i, h in enumerate(headers)
            }
            ensure_no_credentials(original)
            try:
                team = team_number(original["Team Number"])
            except ValueError:
                invalid.append(rownum)
                continue
            text = json.dumps(
                original, sort_keys=True, ensure_ascii=False, separators=(",", ":")
            )
            fingerprint = hashlib.sha256(
                json.dumps(
                    [source, season, event_key, original],
                    sort_keys=True,
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            prepared.append(
                (
                    fingerprint,
                    source,
                    season,
                    event_key,
                    team,
                    original.get("Timestamp", ""),
                    text,
                    datetime.now(timezone.utc).isoformat(),
                )
            )
        self._initialize()
        with self.hardware._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            before = db.total_changes
            db.executemany(
                "INSERT OR IGNORE INTO pit_source_responses VALUES (?,?,?,?,?,?,?,?)",
                prepared,
            )
            added = db.total_changes - before
        return {
            "received": len(prepared) + len(invalid),
            "added": added,
            "duplicates": len(prepared) - added,
            "invalidRows": invalid,
        }

    def for_team(self, team, season):
        identity(team, season, None)
        self._initialize()
        with self.hardware._connect() as db:
            rows = db.execute(
                "SELECT event_key, submitted, original_json FROM pit_source_responses WHERE team=? AND season=? ORDER BY submitted, fingerprint",
                (team, season),
            ).fetchall()
        return [
            {
                "event": r["event_key"],
                "submitted": r["submitted"],
                "answers": json.loads(r["original_json"]),
            }
            for r in rows
        ]
