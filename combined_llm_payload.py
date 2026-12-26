"""Build an offline six-team package; never connected to the live Phase 5 path."""

from copy import deepcopy

from current_event_llm_payload import (
    build_current_event_llm_payload,
    current_event_manifest,
)
from current_event_strategy import source_hash
from data_safety import ensure_no_credentials
from measure_strategy_payload import enforce_budget

SCHEMA_VERSION = "6D.1"
EVIDENCE_ROLES = {
    "historical": {
        "role": "broader aggregate baseline",
        "sourceCoverage": "unknown",
        "overlapWithCurrentEvent": "unknown",
    },
    "currentEvent": {
        "role": "event-specific match observations",
        "performanceUnit": "match",
        "observationUnit": "scoutReport",
        "mayOverlapHistoricalAggregate": True,
    },
}


def validate_alliances(payload):
    """Validate dictionary keys and values together; booleans are not team numbers."""
    teams = []
    for alliance in ("red", "blue"):
        entries = payload.get(alliance)
        if not isinstance(entries, dict) or len(entries) != 3:
            raise ValueError("Expected exactly three teams per alliance.")
        for key, entry in entries.items():
            number = entry.get("teamNumber") if isinstance(entry, dict) else None
            if type(number) is not int or number <= 0 or key != str(number):
                raise ValueError(
                    "Team keys must match positive integer teamNumber values."
                )
            teams.append(number)
    if len(set(teams)) != 6:
        raise ValueError("Expected six distinct teams.")
    return teams


def build_combined_package(
    historical_payload,
    current_events,
    tournament_key,
    *,
    max_bytes=None,
    max_tokens=None,
    tokenizer=None,
):
    """current_events maps team strings to 6C objects; absent=notRequested, None=unavailable.

    Returns payload + audit sidecar + size. The caller retains input snapshots.
    No event data is copied under a mismatching tournament identity.
    """
    teams = validate_alliances(historical_payload)
    if not isinstance(tournament_key, str) or not tournament_key.strip():
        raise ValueError("An explicit tournament key is required.")
    if not isinstance(current_events, dict) or set(current_events) - {
        str(t) for t in teams
    }:
        raise ValueError("Current-event inputs must identify teams in this match only.")
    context = deepcopy(historical_payload.get("matchContext", {}))
    if context.get("ourAlliance") not in ("red", "blue"):
        raise ValueError("ourAlliance must be red or blue.")
    if context.get("tournamentKey") not in (None, tournament_key):
        raise ValueError(
            "Match context tournament key conflicts with requested tournament."
        )
    context["tournamentKey"] = tournament_key
    context.pop("dataType", None)
    payload = {
        "schemaVersion": SCHEMA_VERSION,
        "matchContext": context,
        "evidenceRoles": deepcopy(EVIDENCE_ROLES),
        "red": {},
        "blue": {},
    }
    manifest = {
        "historicalPayloadSha256": source_hash(historical_payload),
        "currentEvents": {},
    }
    for alliance in ("red", "blue"):
        for key, historical in historical_payload[alliance].items():
            number = historical["teamNumber"]
            hist = deepcopy(historical)
            del hist["teamNumber"]
            if key not in current_events:
                event = {"state": "notRequested"}
            elif current_events[key] is None:
                event = {"state": "unavailable"}
            else:
                original = current_events[key]
                if (
                    original.get("teamNumber") != number
                    or type(original.get("teamNumber")) is not int
                ):
                    raise ValueError(
                        "Current-event team identity does not match its input key."
                    )
                if original.get("tournamentKey") != tournament_key:
                    event = {
                        "state": "eventMismatch",
                        "providedTournamentKey": original.get("tournamentKey"),
                    }
                    manifest["currentEvents"][key] = {
                        "phase6cSha256": source_hash(original),
                        "excluded": "eventMismatch",
                    }
                else:
                    view = build_current_event_llm_payload(original)
                    counts = view["coverage"]["derivedCounts"]
                    partial = (
                        view["coverage"].get("sourceComplete") is not True
                        or bool(view["coverage"].get("errors"))
                        or bool(view.get("warnings"))
                        or counts.get("unresolvedMatchEntries", 0) > 0
                        or counts.get("entriesWithUnknownReportCount", 0) > 0
                        or any(
                            m.get("errors")
                            or any(
                                o.get("errors")
                                or o.get("derived", {})
                                .get("timelineSummary", {})
                                .get("warnings")
                                for o in m["observations"]
                            )
                            for m in view["matches"]
                        )
                    )
                    event = {
                        "state": "partial" if partial else "available",
                        "data": view,
                    }
                    manifest["currentEvents"][key] = current_event_manifest(
                        original, view
                    )
            payload[alliance][key] = {
                "teamNumber": number,
                "historical": hist,
                "currentEvent": event,
            }
    ensure_no_credentials(payload)
    measured = enforce_budget(
        payload, max_bytes=max_bytes, max_tokens=max_tokens, tokenizer=tokenizer
    )
    manifest["payloadSha256"] = source_hash(payload)
    return {"payload": payload, "auditManifest": manifest, "size": measured}
