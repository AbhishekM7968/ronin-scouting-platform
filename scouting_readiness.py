"""Read-only collection checks, separate from strategy and evidence interpretation."""

from datetime import datetime, timezone

from current_event_strategy import FIELDS, field_state
from current_event_client import path_identifier


def source_selection(client):
    """Read the observed settings route; never change account source settings."""
    keys = client.get_tournament_sources()
    if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
        raise ValueError("Unexpected tournament-source response.")
    keys = sorted(set(path_identifier(key) for key in keys))
    return {
        "tournamentKeys": keys,
        "capturedAtUtc": datetime.now(timezone.utc).isoformat(),
    }


def usable_report_counts(data):
    """Count content, not just containers. Zero is valid; unknown-only fields are not.

    These are collection counts, not confidence scores or performance estimates.
    A nonempty timeline is not proof that its events are valid or useful.
    """
    counts = dict(
        reportsWithPopulatedMetrics=0,
        reportsWithUsableMetrics=0,
        reportsWithPopulatedTimelines=0,
        matchesWithUsableMetrics=0,
    )
    for match in data.get("matches", []):
        match_usable = False
        for observation in match.get("observations", []):
            metrics = observation.get("source", {}).get("metrics")
            populated = isinstance(metrics, dict) and bool(metrics)
            usable = populated and any(
                field_state(metrics, field)[0] == "present"
                and field_state(metrics, field)[1] != []
                for field in FIELDS
            )
            counts["reportsWithPopulatedMetrics"] += populated
            counts["reportsWithUsableMetrics"] += bool(usable)
            match_usable |= bool(usable)
            timeline = observation.get("derived", {}).get("timelineSummary", {})
            # rowCount is computed from the retained raw timeline by Phase 6C.
            rows = timeline.get("rowCount")
            counts["reportsWithPopulatedTimelines"] += type(rows) is int and rows > 0
        counts["matchesWithUsableMetrics"] += match_usable
    return counts
