"""Offline CSV review queue in the existing hardware SQLite store.

Long-form rows contain one characteristic. Wide form exports explicitly map each
hardware column to its own unverified queue item. Navigation is not authentication.
"""

import csv
from datetime import date, datetime, timezone
import hashlib
import io
import json
import re
import sqlite3
import uuid

from data_safety import ensure_no_credentials, DataSafetyError
from hardware_store import FIELDS, identity, validate_value, validate_claim

MAPPING_FIELDS = (
    "team",
    "season",
    "event",
    "field",
    "value",
    "source",
    "observed_at",
    "scout",
)
REVIEW_STATES = ("unverified", "approved", "rejected", "clarification", "accepted")

# Exact choices observed in the team's real pit form. Only spelling/terminology
# is normalized; the original row is retained and still requires review.
FORM_CHOICES = {"aiming": {"turret": "turreted", "stationary single shooter": "fixed"}}


def safe_content(value):
    try:
        ensure_no_credentials(value)
    except DataSafetyError:
        raise ValueError(
            "Credential-like content is not allowed in pit submissions or review notes."
        ) from None


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def checked_text(value, label, limit, required=False):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or (required and not value.strip())
    ):
        raise ValueError(f"{label} is missing or too long.")
    return value.strip()


def observation(row, mapping, defaults):
    def get(field):
        column = mapping.get(field)
        return row.get(column, "") if column else defaults.get(field, "")

    team, season = get("team"), get("season")
    if not isinstance(team, (str, int)) or isinstance(team, bool):
        raise ValueError("Team must be a positive integer.")
    if not isinstance(season, (str, int)) or isinstance(season, bool):
        raise ValueError("Season must be a year.")
    # Reject decimal, exponent, sign and whitespace tricks instead of coercing them.
    if not str(team).strip().isdigit() or not str(season).strip().isdigit():
        raise ValueError("Team and season must be whole numbers.")
    team, season, event = identity(int(team), int(season), get("event") or None)
    field = get("field")
    if field not in FIELDS:
        raise ValueError("Characteristic must match one of the hardware fields.")
    value = get("value")
    if not isinstance(value, str):
        raise ValueError("Imported value must be text.")
    value = value.strip()
    spec = FIELDS[field]
    if not value or value.casefold() == "unknown":
        value = "unknown" if "options" in spec else None
    elif "options" in spec:
        value = value.casefold()
        value = FORM_CHOICES.get(field, {}).get(value, value)
    elif spec["type"] == "integer":
        if not value.isdigit():
            raise ValueError(
                "Hopper capacity must be a nonnegative whole number or unknown."
            )
        value = int(value)
    value = validate_value(field, value)
    checked = validate_claim(
        team,
        season,
        event,
        field,
        value,
        "unverified",
        get("source"),
        get("observed_at"),
        get("scout"),
    )
    return {
        key: checked[key]
        for key in (
            "teamNumber",
            "season",
            "eventKey",
            "field",
            "value",
            "source",
            "observedAt",
            "scout",
        )
    }


class ReviewQueue:
    def __init__(self, hardware_store):
        self.hardware = hardware_store

    def _initialize(self):
        self.hardware._initialize()
        with self.hardware._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pit_import_batches (
                batch_id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL,
                original_csv TEXT NOT NULL, mapping_json TEXT NOT NULL,
                defaults_json TEXT NOT NULL, errors_json TEXT NOT NULL,
                recorded_at TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS pit_review_items (
                item_id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL,
                batch_id TEXT NOT NULL REFERENCES pit_import_batches(batch_id),
                original_row_json TEXT NOT NULL, observation_json TEXT NOT NULL,
                state TEXT NOT NULL, reviewer TEXT NOT NULL DEFAULT '',
                review_note TEXT NOT NULL DEFAULT '', reviewed_at TEXT,
                claim_id TEXT REFERENCES claims(claim_id), recorded_at TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS pit_review_actions (
                action_id TEXT PRIMARY KEY, item_id TEXT NOT NULL REFERENCES pit_review_items(item_id),
                decision TEXT NOT NULL, reviewer TEXT NOT NULL, note TEXT NOT NULL,
                reviewed_at TEXT NOT NULL)""")

    def stage_csv(self, text, mapping, defaults=None):
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text.encode("utf-8")) > 128_000
        ):
            raise ValueError("Paste a nonempty CSV up to 128 KB.")
        if not isinstance(mapping, dict) or not set(mapping) <= set(
            MAPPING_FIELDS
        ) | set(FIELDS):
            raise ValueError("Invalid CSV column mapping.")
        defaults = defaults or {}
        if not isinstance(defaults, dict) or not set(defaults) <= set(MAPPING_FIELDS):
            raise ValueError("Invalid import defaults.")
        wide_fields = [field for field in FIELDS if field in mapping]
        if wide_fields and ({"field", "value"} & set(mapping)):
            raise ValueError(
                "Choose either wide hardware columns or long-form field/value columns, not both."
            )
        safe_content({"csv": text, "mapping": mapping, "defaults": defaults})
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
        headers = reader.fieldnames
        if (
            not headers
            or len(headers) != len(set(headers))
            or len(headers) > 100
            or any(not h for h in headers)
        ):
            raise ValueError("CSV requires unique, nonempty column headers.")
        if any(
            not isinstance(column, str) or column not in headers
            for column in mapping.values()
        ):
            raise ValueError("Mapped column does not exist in this CSV.")
        try:
            rows = list(reader)
        except csv.Error:
            raise ValueError(
                "CSV quoting is malformed. Export a fresh CSV and try again."
            ) from None
        if not rows:
            raise ValueError("CSV has no observation rows.")
        if len(rows) > 500:
            raise ValueError("Import at most 500 CSV rows at a time.")
        parsed = []
        errors = []
        skipped = 0
        for index, row in enumerate(rows, start=2):
            if None in row or any(value is None for value in row.values()):
                errors.append(
                    {
                        "row": index,
                        "message": "CSV row has a different number of columns than its header.",
                    }
                )
                continue
            if wide_fields:
                metadata_mapping = {
                    field: column
                    for field, column in mapping.items()
                    if field in MAPPING_FIELDS
                }
                for field in wide_fields:
                    column = mapping[field]
                    # Empty form answers are absence, never a negative observation.
                    if not row[column].strip():
                        skipped += 1
                        continue
                    field_mapping = dict(metadata_mapping, value=column)
                    field_defaults = dict(defaults, field=field)
                    try:
                        item = observation(row, field_mapping, field_defaults)
                        parsed.append((row, item))
                    except (ValueError, TypeError, KeyError):
                        errors.append(
                            {
                                "row": index,
                                "field": field,
                                "message": "Check this characteristic and its team, season, event, source and YYYY-MM-DD observation date.",
                            }
                        )
            else:
                try:
                    item = observation(row, mapping, defaults)
                    parsed.append((row, item))
                except (ValueError, TypeError, KeyError):
                    errors.append(
                        {
                            "row": index,
                            "message": "Check team, season, event, characteristic, value, source and YYYY-MM-DD observation date.",
                        }
                    )
        self._initialize()
        now = datetime.now(timezone.utc).isoformat()
        batch_fingerprint = digest(
            {"csv": text, "mapping": mapping, "defaults": defaults}
        )
        added = []
        duplicates = 0
        with self.hardware._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            batch = db.execute(
                "SELECT batch_id FROM pit_import_batches WHERE fingerprint=?",
                (batch_fingerprint,),
            ).fetchone()
            if batch:
                batch_id = batch["batch_id"]
            else:
                batch_id = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO pit_import_batches VALUES (?,?,?,?,?,?,?)",
                    (
                        batch_id,
                        batch_fingerprint,
                        text,
                        canonical(mapping),
                        canonical(defaults),
                        canonical(errors),
                        now,
                    ),
                )
            for original, item in parsed:
                fingerprint_input = {
                    "row": original,
                    "mapping": mapping,
                    "defaults": defaults,
                }
                if wide_fields:
                    fingerprint_input["expandedObservation"] = {
                        "field": item["field"],
                        "value": item["value"],
                    }
                fingerprint = digest(fingerprint_input)
                if db.execute(
                    "SELECT 1 FROM pit_review_items WHERE fingerprint=?", (fingerprint,)
                ).fetchone():
                    duplicates += 1
                    continue
                item_id = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO pit_review_items (item_id,fingerprint,batch_id,original_row_json,observation_json,state,recorded_at) VALUES (?,?,?,?,?,?,?)",
                    (
                        item_id,
                        fingerprint,
                        batch_id,
                        canonical(original),
                        canonical(item),
                        "unverified",
                        now,
                    ),
                )
                added.append(item_id)
        items = {item["itemId"]: item for item in self.list_items()}
        return {
            "batchId": batch_id,
            "added": len(added),
            "duplicates": duplicates,
            "invalid": len(errors),
            "errors": errors,
            "skipped": skipped,
            "items": [items[item_id] for item_id in added],
        }

    @staticmethod
    def _item(row):
        return dict(
            json.loads(row["observation_json"]),
            itemId=row["item_id"],
            batchId=row["batch_id"],
            state=row["state"],
            originalRow=json.loads(row["original_row_json"]),
            reviewer=row["reviewer"],
            reviewNote=row["review_note"],
            reviewedAt=row["reviewed_at"],
            claimId=row["claim_id"],
            recordedAt=row["recorded_at"],
        )

    def list_items(self, state=None):
        if state is not None and state not in REVIEW_STATES:
            raise ValueError("Unknown review state.")
        if not self.hardware.path.exists():
            return []
        with self.hardware._connect(read_only=True) as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pit_review_items'"
            ).fetchone()
            if not exists:
                return []
            if state:
                rows = db.execute(
                    "SELECT * FROM pit_review_items WHERE state=? ORDER BY recorded_at DESC,item_id",
                    (state,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM pit_review_items ORDER BY recorded_at DESC,item_id"
                ).fetchall()
            return [self._item(row) for row in rows]

    def accept_pit_batch(self, batch_id):
        """Legacy entry point fails closed: imports now require explicit review.

        Earlier accepted records remain readable for audit/history; this method
        cannot silently promote new form answers into hardware facts.
        """
        raise ValueError("Imported pit answers require lead review before use.")

    def review(self, item_id, decision, reviewer, note=""):
        if decision not in ("approve", "reject", "clarify"):
            raise ValueError("Choose approve, reject or clarify.")
        reviewer = checked_text(reviewer, "Reviewer", 160, required=True)
        note = checked_text(note, "Review note", 2000)
        safe_content({"reviewer": reviewer, "note": note})
        if (
            not isinstance(item_id, str)
            or len(item_id) != 32
            or any(c not in "0123456789abcdef" for c in item_id)
        ):
            raise ValueError("Invalid review item.")
        if not self.hardware.path.exists():
            raise ValueError("Review item is unavailable.")
        with self.hardware._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM pit_review_items WHERE item_id=?", (item_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Review item is unavailable.")
            if row["state"] == "accepted":
                raise ValueError(
                    "This pit report is already saved. Correct it through the robot profile to preserve its history."
                )
            if row["state"] in ("approved", "rejected"):
                # Stable final result: duplicate approval cannot append another claim.
                if (
                    row["state"]
                    != {
                        "approve": "approved",
                        "reject": "rejected",
                        "clarify": "clarification",
                    }[decision]
                ):
                    raise ValueError(
                        "Submission is already finalized. Its review cannot be silently replaced."
                    )
                return self._item(row)
            now = datetime.now(timezone.utc).isoformat()
            claim_id = None
            if decision == "approve":
                item = json.loads(row["observation_json"])
                # Revalidate persisted values before creating a confirmed claim.
                mapping = {key: key for key in MAPPING_FIELDS}
                normalized = {
                    "team": str(item["teamNumber"]),
                    "season": str(item["season"]),
                    "event": item["eventKey"] or "",
                    "field": item["field"],
                    "value": "" if item["value"] is None else str(item["value"]),
                    "source": item["source"],
                    "observed_at": item["observedAt"],
                    "scout": item["scout"],
                }
                item = observation(normalized, mapping, {})
                source = (
                    item["source"]
                    + "\nCSV submission "
                    + row["item_id"]
                    + "; reviewed by "
                    + reviewer
                )
                if len(source) > 2000:
                    raise ValueError(
                        "Source plus review attribution exceeds 2000 characters. Clarify the submission first."
                    )
                validate_claim(
                    item["teamNumber"],
                    item["season"],
                    item["eventKey"],
                    item["field"],
                    item["value"],
                    "confirmed",
                    source,
                    item["observedAt"],
                    item["scout"],
                )
                claim_id = uuid.uuid4().hex
                # Atomic with queue state. No supersedes: independent observations
                # coexist with manual claims and conflicting facts stay disputed.
                db.execute(
                    "INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        claim_id,
                        item["teamNumber"],
                        item["season"],
                        item["eventKey"],
                        item["field"],
                        json.dumps(item["value"], allow_nan=False),
                        "confirmed",
                        source,
                        item["observedAt"],
                        now,
                        item["scout"],
                        None,
                    ),
                )
            state = {
                "approve": "approved",
                "reject": "rejected",
                "clarify": "clarification",
            }[decision]
            db.execute(
                "INSERT INTO pit_review_actions VALUES (?,?,?,?,?,?)",
                (uuid.uuid4().hex, item_id, decision, reviewer, note, now),
            )
            db.execute(
                "UPDATE pit_review_items SET state=?,reviewer=?,review_note=?,reviewed_at=?,claim_id=? WHERE item_id=?",
                (state, reviewer, note, now, claim_id, item_id),
            )
            return self._item(
                db.execute(
                    "SELECT * FROM pit_review_items WHERE item_id=?", (item_id,)
                ).fetchone()
            )
