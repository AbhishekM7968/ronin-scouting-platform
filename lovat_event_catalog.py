"""Verified, read-only Lovat event discovery with a last-good local cache.

The deployed dashboard calls GET /v1/manager/tournaments?filter= and reads
`tournaments` and `count`. We retain only event identity and calendar fields.
An event listing is never a claim of participation, scouting, or schedule coverage.
"""

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import tempfile

from current_event_client import CurrentEventClient, path_identifier
from data_safety import ensure_no_credentials, DataSafetyError
from lovat_client import LovatAPIError

SOURCE = "https://api.lovat.app/v1/manager/tournaments?filter="
CACHE_VERSION = 1
MAX_AGE = timedelta(hours=24)


def calendar_date(value):
    """Keep the supplied calendar day; do not shift midnight dates by timezone."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}(?:T[0-9:.]+(?:Z|[+-]\d{2}:\d{2})?)?", value
    ):
        return None
    try:
        if "T" in value:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def date_label(start, end, listed=None, *, start_known=True):
    def label(value):
        d = date.fromisoformat(value)
        return d.strftime("%b") + " " + str(d.day)

    if start and end:
        return (
            label(start)
            if start == end
            else label(start)
            + " – "
            + label(end)
            + ((" " + end[:4]) if end[:4] != start[:4] else "")
        )
    if start:
        return ("Starts " if start_known else "Listed date: ") + label(start)
    return "Listed date: " + label(listed) if listed else "Dates not supplied"


def normalize_response(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("tournaments"), list):
        raise ValueError("Unexpected event-list format.")
    entries = raw["tournaments"]
    if not entries or len(entries) > 5000:
        raise ValueError("Empty or oversized event list; keeping the previous catalog.")
    count = raw.get("count")
    if type(count) is not int or count < 0 or count < len(entries):
        raise ValueError("Unexpected event count.")
    rows = []
    seen = set()
    omitted = 0
    for entry in entries:
        if not isinstance(entry, dict):
            omitted += 1
            continue
        key, name = entry.get("key"), entry.get("name")
        try:
            path_identifier(key)
        except ValueError:
            omitted += 1
            continue
        if (
            len(key) > 100
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > 400
            or any(ord(c) < 32 for c in name)
        ):
            omitted += 1
            continue
        if key in seen:
            raise ValueError(
                "Duplicate event identifiers; keeping the previous catalog."
            )
        seen.add(key)
        listed = calendar_date(entry.get("date"))
        start = calendar_date(entry.get("startDate"))
        end = calendar_date(entry.get("endDate"))
        # A lone legacy `date` is not a verified date range or event end date.
        if not start or not end or end < start:
            end = None
        year = entry.get("seasonYear")
        if type(year) is not int or not 1990 <= year <= 2200:
            year = int((start or listed)[:4]) if start or listed else None
        row = {
            "key": key,
            "name": name.strip(),
            "year": year,
            "heading": ((str(year) + " ") if year else "") + name.strip(),
            "context": "Listed by Lovat",
            "dateSource": SOURCE,
            "dates": date_label(start, end, listed),
            "listedDate": listed,
        }
        if start:
            row["start"] = start
        if end:
            row["end"] = end
        rows.append(row)
    if not rows:
        raise ValueError("No usable event identities; keeping the previous catalog.")
    ensure_no_credentials(rows)
    return rows, {
        "returnedCount": len(entries),
        "declaredCount": count,
        "omittedCount": omitted,
    }


class LovatEventCatalog:
    """Construction and rendering are offline; only refresh performs a GET."""

    def __init__(self, path=None, client_factory=CurrentEventClient):
        self.path = Path(path) if path else None
        self.client_factory = client_factory
        self.events = []
        self.fetched_at = None
        self.counts = {}
        self.error = None
        if self.path and self.path.exists():
            try:
                if self.path.is_symlink() or self.path.stat().st_size > 4_000_000:
                    raise ValueError("Invalid cache file.")
                cached = json.loads(self.path.read_text())
                if (
                    cached.get("version") != CACHE_VERSION
                    or cached.get("source") != SOURCE
                ):
                    raise ValueError("Unknown catalog cache.")
                stamp = datetime.fromisoformat(cached["fetchedAt"])
                if stamp.tzinfo is None:
                    raise ValueError("Missing cache timezone.")
                # Revalidate the stored allowlisted data through the same parser.
                entries = [
                    {
                        "key": e["key"],
                        "name": e["name"],
                        "seasonYear": e["year"],
                        "date": e.get("listedDate"),
                        "startDate": e.get("start"),
                        "endDate": e.get("end"),
                    }
                    for e in cached["events"]
                ]
                rows, _ = normalize_response(
                    {"tournaments": entries, "count": len(entries)}
                )
                counts = cached["counts"]
                if any(
                    type(counts.get(k)) is not int or counts[k] < 0
                    for k in ("returnedCount", "declaredCount", "omittedCount")
                ):
                    raise ValueError("Invalid cache counts.")
                if (
                    counts["returnedCount"] - counts["omittedCount"] != len(rows)
                    or counts["declaredCount"] < counts["returnedCount"]
                ):
                    raise ValueError("Inconsistent cache counts.")
                self.events = rows
                self.fetched_at = stamp
                self.counts = counts
            except (OSError, ValueError, KeyError, TypeError, DataSafetyError):
                self.error = "Saved event list could not be read. The project catalog is still available."

    def refresh_if_due(self, now=None):
        now = now or datetime.now(timezone.utc)
        if self.fetched_at and timedelta(0) <= now - self.fetched_at < MAX_AGE:
            return False
        return self.refresh(now)

    def refresh(self, now=None):
        now = now or datetime.now(timezone.utc)
        try:
            rows, counts = normalize_response(self.client_factory().get_event_catalog())
            cache = {
                "version": CACHE_VERSION,
                "source": SOURCE,
                "fetchedAt": now.isoformat(),
                "events": rows,
                "counts": counts,
            }
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.is_symlink():
                    raise OSError("Refuse symlink.")
                # Replace atomically so interruption cannot destroy a last-good cache.
                temp = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w", encoding="utf-8", dir=self.path.parent, delete=False
                    ) as output:
                        temp = Path(output.name)
                        json.dump(cache, output, indent=2, ensure_ascii=False)
                    temp.replace(self.path)
                finally:
                    if temp is not None and temp.exists():
                        temp.unlink()
            self.events = rows
            self.counts = counts
            self.fetched_at = now
            self.error = None
            return True
        except (LovatAPIError, OSError, ValueError, TypeError, DataSafetyError):
            self.error = "Could not refresh events from Lovat. Check the local token or connection, then try Refresh events. The previous catalog is kept."
            return False

    def name(self, key):
        from event_catalog import event_name

        return event_name(key, self.events)

    def title(self, key):
        """Official discovered heading, or the existing short project label."""
        from event_catalog import EVENTS

        return next(
            (e["heading"] for e in self.events if e["key"] == key),
            next(
                (str(e["year"]) + " " + e["name"] for e in EVENTS if e["key"] == key),
                key,
            ),
        )
