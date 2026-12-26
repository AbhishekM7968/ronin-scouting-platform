"""Independent local pit observations. Append-only facts, never inferred robot ability."""

from datetime import date, datetime, timezone
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

from data_safety import ensure_no_credentials, DataSafetyError

FIELDS = {
    "mechanism": {
        "label": "Scoring mechanism",
        "options": ("shooter", "dumper", "hybrid", "other", "unknown"),
    },
    "intake": {
        "label": "Intake",
        "options": ("ground", "human-player", "both", "other", "unknown"),
    },
    "aiming": {
        "label": "Shooter / aiming",
        "options": (
            "fixed",
            "turreted",
            "adjustable",
            "other",
            "not-applicable",
            "unknown",
        ),
    },
    "drivetrain": {"label": "Drivetrain", "type": "text"},
    "hopper": {"label": "Hopper capacity (game pieces)", "type": "integer"},
    "climb": {"label": "Climbing information", "type": "text"},
    "notes": {"label": "Operating strengths / limitations", "type": "text"},
}
STATUSES = ("confirmed", "unverified", "disputed", "reported", "sourced")
SCHEMA_VERSION = 1


def identity(team, season, event_key):
    if type(team) is not int or not 0 < team <= 1_000_000:
        raise ValueError("Team number must be a positive integer.")
    if type(season) is not int or not 1990 <= season <= 2200:
        raise ValueError("Season must be a year between 1990 and 2200.")
    event_key = event_key or None
    if event_key is not None and (
        not isinstance(event_key, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", event_key)
    ):
        raise ValueError(
            "Use a valid event key or leave event blank for season-wide observations."
        )
    return team, season, event_key


def validate_value(field, value):
    if field not in FIELDS:
        raise ValueError("Unknown hardware field.")
    if value is None:
        return None
    spec = FIELDS[field]
    if "options" in spec:
        if value not in spec["options"]:
            raise ValueError("Choose one of the listed hardware options.")
        return value
    if spec["type"] == "integer":
        if type(value) is not int or not 0 <= value <= 100_000:
            raise ValueError(
                "Hopper capacity must be a nonnegative integer, or unknown."
            )
        return value
    if not isinstance(value, str) or len(value) > 3000:
        raise ValueError("Hardware observations must be text up to 3000 characters.")
    return value.strip() or None


def validate_claim(
    team,
    season,
    event_key,
    field,
    value,
    status,
    source,
    observed_at,
    scout="",
    supersedes=None,
):
    """Shared validation for manual and explicitly reviewed imported claims."""
    team, season, event_key = identity(team, season, event_key)
    value = validate_value(field, value)
    if status not in STATUSES:
        raise ValueError("Choose confirmed, unverified, or disputed.")
    if not isinstance(source, str) or not source.strip() or len(source) > 2000:
        raise ValueError("Add a source for this observation (up to 2000 characters).")
    if not isinstance(scout, str) or len(scout) > 160:
        raise ValueError("Scout name must be text up to 160 characters.")
    try:
        if (
            not isinstance(observed_at, str)
            or date.fromisoformat(observed_at).isoformat() != observed_at
        ):
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("Observation date must be a valid YYYY-MM-DD date.") from None
    if supersedes is not None and (
        not isinstance(supersedes, str) or not re.fullmatch(r"[a-f0-9]{32}", supersedes)
    ):
        raise ValueError("Invalid revision reference.")
    try:
        ensure_no_credentials({"value": value, "source": source, "scout": scout})
    except DataSafetyError:
        raise ValueError(
            "Credential-like text is not allowed in scouting observations."
        ) from None
    return {
        "teamNumber": team,
        "season": season,
        "eventKey": event_key,
        "field": field,
        "value": value,
        "status": status,
        "source": source.strip(),
        "observedAt": observed_at,
        "scout": scout.strip(),
        "supersedes": supersedes,
    }


class HardwareStore:
    """One SQLite store on the team laptop; no Lovat or model dependency."""

    def __init__(self, path):
        self.path = Path(path)
        if self.path.is_symlink():
            raise ValueError("Hardware store cannot be a symbolic link.")

    def _initialize(self):
        if self.path.is_symlink():
            raise ValueError("Hardware store cannot be a symbolic link.")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        is_new = not self.path.exists()
        if is_new:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            except FileExistsError:
                is_new = False  # Another writer initialized the same local store.
        if self.path.is_symlink():
            raise ValueError("Hardware store cannot be a symbolic link.")
        # SQLite derives WAL/SHM permissions from the database file at creation.
        os.chmod(self.path, 0o600)
        with self._connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError(
                    "This hardware database needs a newer application version."
                )
            # WAL permits readers while a short append transaction is in progress.
            # Keep this database on one host's local disk, never a shared/network drive.
            if db.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS claims (
                claim_id TEXT PRIMARY KEY, team INTEGER NOT NULL, season INTEGER NOT NULL,
                event_key TEXT, field TEXT NOT NULL, value_json TEXT NOT NULL,
                status TEXT NOT NULL, source TEXT NOT NULL, observed_at TEXT NOT NULL,
                recorded_at TEXT NOT NULL, scout TEXT NOT NULL, supersedes TEXT,
                FOREIGN KEY(supersedes) REFERENCES claims(claim_id))""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS hardware_identity ON claims(team, season, event_key, field)"
            )
            # Existing stores retain their schema marker until an operator explicitly
            # runs the backed-up migration command. No existing claim is rewritten.
            if is_new:
                db.execute("PRAGMA user_version=1")
        os.chmod(self.path, 0o600)

    @contextmanager
    def _connect(self, read_only=False):
        if self.path.is_symlink():
            raise ValueError("Hardware store cannot be a symbolic link.")
        target = self.path.resolve().as_uri() + "?mode=ro" if read_only else self.path
        db = sqlite3.connect(target, timeout=5, uri=read_only)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        try:
            with db:
                yield db
        finally:
            db.close()

    def backup(self, destination):
        """Create a complete, consistent SQLite snapshot without copying WAL files."""
        destination = Path(destination)
        if not self.path.is_file() or self.path.is_symlink():
            raise ValueError("Choose an existing local hardware database.")
        if destination.is_symlink() or destination.resolve() == self.path.resolve():
            raise ValueError("Backup must be a separate new local file.")
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Exclusive creation prevents replacing an earlier backup or following a link.
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            with self._connect(read_only=True) as source:
                target = sqlite3.connect(destination)
                try:
                    source.backup(target)
                    if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise ValueError("Backup validation failed.")
                    if (
                        target.execute("PRAGMA foreign_key_check").fetchone()
                        is not None
                    ):
                        raise ValueError(
                            "Backup contains invalid observation references."
                        )
                finally:
                    target.close()
            os.chmod(destination, 0o600)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return destination

    def migrate(self, backup_path):
        """Explicit v0→v1 metadata migration; backup first, preserve every row."""
        if not self.path.is_file():
            raise ValueError("Choose an existing local hardware database.")
        with self._connect(read_only=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            required = {
                "claim_id",
                "team",
                "season",
                "event_key",
                "field",
                "value_json",
                "status",
                "source",
                "observed_at",
                "recorded_at",
                "scout",
                "supersedes",
            }
            if version not in (0, SCHEMA_VERSION) or not required <= {
                r["name"] for r in db.execute("PRAGMA table_info(claims)")
            }:
                raise ValueError("Unsupported hardware schema; nothing was migrated.")
        if version == SCHEMA_VERSION:
            return False
        self.backup(backup_path)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] != 0:
                raise ValueError(
                    "Database version changed; inspect it before trying again."
                )
            db.execute("PRAGMA user_version=1")
        return True

    @staticmethod
    def _claim(row):
        return {
            "claimId": row["claim_id"],
            "teamNumber": row["team"],
            "season": row["season"],
            "eventKey": row["event_key"],
            "field": row["field"],
            "value": json.loads(row["value_json"]),
            "status": row["status"],
            "source": row["source"],
            "observedAt": row["observed_at"],
            "recordedAt": row["recorded_at"],
            "scout": row["scout"],
            "supersedes": row["supersedes"],
        }

    def add_claim(
        self,
        team,
        season,
        event_key,
        field,
        value,
        status,
        source,
        observed_at,
        scout="",
        supersedes=None,
    ):
        checked = validate_claim(
            team,
            season,
            event_key,
            field,
            value,
            status,
            source,
            observed_at,
            scout,
            supersedes,
        )
        team, season, event_key = (
            checked["teamNumber"],
            checked["season"],
            checked["eventKey"],
        )
        value, source, scout = checked["value"], checked["source"], checked["scout"]
        self._initialize()
        claim_id = uuid.uuid4().hex
        recorded_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            # Serialize checks and append: concurrent edits cannot revise an already revised fact.
            db.execute("BEGIN IMMEDIATE")
            if supersedes:
                previous = db.execute(
                    "SELECT * FROM claims WHERE claim_id=?", (supersedes,)
                ).fetchone()
                if previous is None or (
                    previous["team"],
                    previous["season"],
                    previous["event_key"],
                    previous["field"],
                ) != (team, season, event_key, field):
                    raise ValueError(
                        "A revision must refer to the same team, season, event and field."
                    )
                if db.execute(
                    "SELECT 1 FROM claims WHERE supersedes=?", (supersedes,)
                ).fetchone():
                    raise ValueError(
                        "This observation was already revised. Reload before saving another revision."
                    )
            db.execute(
                "INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    claim_id,
                    team,
                    season,
                    event_key,
                    field,
                    json.dumps(value, allow_nan=False),
                    status,
                    source.strip(),
                    observed_at,
                    recorded_at,
                    scout.strip(),
                    supersedes,
                ),
            )
            return self._claim(
                db.execute(
                    "SELECT * FROM claims WHERE claim_id=?", (claim_id,)
                ).fetchone()
            )

    def read_profile(self, team, season, event_key=None):
        team, season, event_key = identity(team, season, event_key)
        history = []
        if self.path.exists():
            with self._connect(read_only=True) as db:
                history = [
                    self._claim(row)
                    for row in db.execute(
                        "SELECT * FROM claims WHERE team=? AND season=? ORDER BY recorded_at,claim_id",
                        (team, season),
                    )
                ]
        retired = {c["supersedes"] for c in history if c["supersedes"]}
        active = [c for c in history if c["claimId"] not in retired]
        fields = {}
        for field in FIELDS:
            scoped = [
                c for c in active if c["field"] == field and c["eventKey"] == event_key
            ]
            if not scoped and event_key is not None:
                scoped = [
                    c for c in active if c["field"] == field and c["eventKey"] is None
                ]
            confirmed = [
                c
                for c in scoped
                if c["status"] == "confirmed" and c["value"] not in (None, "unknown")
            ]
            reports = [
                c
                for c in scoped
                if c["status"] == "reported" and c["value"] not in (None, "unknown")
            ]
            sourced = [
                c
                for c in scoped
                if c["status"] == "sourced" and c["value"] not in (None, "unknown")
            ]
            pending = [
                c
                for c in scoped
                if c["status"] == "unverified" and c["value"] not in (None, "unknown")
            ]
            values = {
                json.dumps(c["value"], sort_keys=True)
                for c in confirmed + reports + sourced + pending
            }
            if any(c["status"] == "disputed" for c in scoped) or len(values) > 1:
                status, value = "disputed", None
            elif confirmed:
                status, value = "confirmed", confirmed[-1]["value"]
            elif reports:
                status, value = "reported", reports[-1]["value"]
            elif sourced:
                status, value = "sourced", sourced[-1]["value"]
            else:
                known = [c for c in scoped if c["value"] not in (None, "unknown")]
                status = "unverified" if known else "unknown"
                raw = {json.dumps(c["value"], sort_keys=True) for c in known}
                value = known[-1]["value"] if len(raw) == 1 else None
            fields[field] = {"value": value, "status": status, "claims": scoped}
        return {
            "teamNumber": team,
            "season": season,
            "eventKey": event_key,
            "fields": fields,
            "history": history,
        }
