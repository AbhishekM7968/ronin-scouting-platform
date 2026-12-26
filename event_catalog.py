"""Explicit project-confirmed events, not an inferred Ronin participation history.

Add entries only after verifying the Lovat key and human name. Dates need an
authoritative source; unknown dates stay absent. Discovered Lovat metadata may extend these offline fallbacks.
"""

from datetime import date
from recent_tournaments import clean_keys


EVENTS = (
    {
        "key": "2026cabl",
        "name": "Beach Blitz",
        "year": 2026,
        "heading": "2026 Beach Blitz",
        "context": "Team-planned event",
        "start": "2026-10-30",
        "end": "2026-11-01",
        "dates": "Oct 30 – Nov 1",
        "dateSource": "https://beachblitz.org/event/",
    },
    {
        "key": "2026caoec",
        "name": "Orange County",
        "year": 2026,
        "heading": "2026 CA District Orange County Event",
        "context": "Historical source",
    },
    {
        "key": "2026casgv",
        "name": "San Gabriel Valley",
        "year": 2026,
        "heading": "2026 CA District San Gabriel Valley Event",
        "context": "Historical source",
    },
    {
        "key": "2025cabl",
        "name": "Beach Blitz",
        "year": 2025,
        "heading": "2025 Beach Blitz",
        "context": "Historical source",
    },
)


def event_status(event, today=None):
    """Only known date ranges establish calendar status, never match readiness."""
    if not event.get("start") or not event.get("end"):
        return event["context"]
    today = today or date.today()
    start, end = date.fromisoformat(event["start"]), date.fromisoformat(event["end"])
    return (
        "Upcoming event"
        if today < start
        else "Event dates active"
        if today <= end
        else "Past event"
    )


def catalog_events(recent=(), today=None, discovered=()):
    """Known dated upcoming events first, then last-used and remaining catalog entries."""
    by_key = {event["key"]: dict(event) for event in EVENTS}
    for event in discovered:
        # Live authoritative metadata supersedes display fields, retaining only
        # explicit project relevance. Do not infer Ronin event participation.
        previous = by_key.get(event["key"], {})
        merged = dict(previous, **event)
        merged["context"] = previous.get("context", event["context"])
        if not event.get("start"):
            merged.pop("start", None)
        if not event.get("end"):
            # Don't turn a single supplied date into an invented range.
            merged.pop("end", None)
        by_key[event["key"]] = merged
    rows = [dict(event, status=event_status(event, today)) for event in by_key.values()]
    keys = clean_keys(list(recent))
    for key in keys:
        if not any(e["key"] == key for e in rows):
            rows.append(
                {
                    "key": key,
                    "name": "Saved event",
                    "year": None,
                    "heading": key,
                    "context": "Name not cataloged",
                    "status": "Recently opened",
                }
            )

    def order(event):
        live = event["status"] in ("Upcoming event", "Event dates active")
        project = {e["key"] for e in EVENTS}
        relevant = event["key"] in project or event["key"] in keys
        return (
            not (live and relevant),
            not relevant,
            keys.index(event["key"]) if event["key"] in keys else len(keys),
            event.get("start", "") if live and relevant else "",
            -(event.get("year") or 0),
            event["name"].casefold(),
        )

    return sorted(rows, key=order)


def event_name(key, discovered=()):
    return next(
        (e["heading"] for e in discovered if e["key"] == key),
        next((e["heading"] for e in EVENTS if e["key"] == key), key),
    )
