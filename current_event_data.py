"""Keep current-event observations separate; do not rank or average reports."""

from copy import deepcopy

from current_event_client import path_identifier
from lovat_client import LovatAPIError

EVENTS = (
    "startScoring",
    "stopScoring",
    "startMatch",
    "startCamping",
    "stopCamping",
    "startDefending",
    "stopDefending",
    "intake",
    "outtake",
    "disrupt",
    "cross",
    "climb",
    "startFeeding",
    "stopFeeding",
)
LOCATIONS = (
    "leftTrench",
    "leftBump",
    "hub",
    "rightTrench",
    "rightBump",
    "neutralZone",
    "depot",
    "outpost",
    "none",
)


def decode_timeline(rows):
    """Unknown/malformed rows survive unchanged and get explicit warnings."""
    if not isinstance(rows, list):
        raise ValueError("Timeline must be an array.")
    decoded = []
    for row in rows:
        item = {
            "raw": deepcopy(row),
            "time": None,
            "eventCode": None,
            "event": None,
            "locationCode": None,
            "location": None,
            "quantity": None,
            "quantityPresent": False,
            "warnings": [],
        }
        if not isinstance(row, list) or len(row) < 3:
            item["warnings"].append(
                "Expected at least time, event code and location code."
            )
        else:
            item.update(
                time=row[0],
                eventCode=row[1],
                locationCode=row[2],
                quantity=row[3] if len(row) > 3 else None,
                quantityPresent=len(row) > 3,
            )
            for name, code, labels in (
                ("event", row[1], EVENTS),
                ("location", row[2], LOCATIONS),
            ):
                if type(code) is int and 0 <= code < len(labels):
                    item[name] = labels[code]
                else:
                    item["warnings"].append(f"Unknown {name} code; raw value retained.")
            if len(row) > 4:
                item["warnings"].append("Extra timeline columns retained in raw row.")
        decoded.append(item)
    return decoded


# Verified in dashboard.lovat.app/main.dart.js on 2026-10-29:
# B.hM=[qualifier(0), elimination(1)], j8 maps them to qm/em, and aZA
# constructs tournament_prefixNumber_position for all six schedule slots.
# Unknown future types still require verification, never a guessed prefix.
MATCH_TYPE_PREFIXES = {0: "qm", 1: "em"}


def team_match_identity(tournament_key, match, position):
    path_identifier(tournament_key)
    if type(position) is not int or position not in range(6):
        raise ValueError("Team position must be between 0 and 5.")
    number, kind = match.get("matchNumber"), match.get("matchType")
    if type(number) is not int or number <= 0:
        raise ValueError("Missing or invalid match number; identity not constructed.")
    if type(kind) is not int or kind not in MATCH_TYPE_PREFIXES:
        raise ValueError(
            "Unverified matchType identity mapping; no report request sent."
        )
    return f"{tournament_key}_{MATCH_TYPE_PREFIXES[kind]}{number}_{position}"


def fetch_current_event(client, tournament_key, team_number, include_notes=False):
    """Fetch independent reports, retaining partial successes and safe errors.

    An empty reports array means zero returned reports. A failed request has an
    unknown count (None). Neither implies anything about robot capability.
    """
    path_identifier(tournament_key)
    if type(team_number) is not int or team_number <= 0:
        raise ValueError("Team number must be a positive integer.")
    event = {
        "tournamentKey": tournament_key,
        "teamNumber": team_number,
        "scheduleRaw": None,
        "matches": [],
        "errors": [],
        "notesRequested": include_notes,
        "complete": False,
    }
    try:
        schedule = client.get_event_schedule(tournament_key)
    except LovatAPIError:
        event["errors"].append(
            "Schedule request failed; event match coverage is unknown."
        )
        return event
    event["scheduleRaw"] = deepcopy(schedule)
    if not isinstance(schedule, list):
        event["errors"].append("Unexpected schedule shape; expected an array.")
        return event

    for match in schedule:
        if not isinstance(match, dict):
            event["errors"].append("Non-object schedule entry retained in scheduleRaw.")
            continue
        for position in range(6):
            slot = match.get(f"team{position + 1}")
            if not isinstance(slot, dict):
                event["errors"].append(
                    "Missing or malformed team slot; schedule coverage may be incomplete."
                )
                continue
            if slot.get("number") != team_number:
                continue
            entry = {
                "matchIdentity": None,
                "matchNumber": match.get("matchNumber"),
                "matchType": match.get("matchType"),
                "position": position,
                "alliance": "red" if position < 3 else "blue",
                "finished": match.get("finished"),
                "scouted": match.get("scouted"),
                "externalReports": deepcopy(slot.get("externalReports")),
                "teamScheduleRaw": deepcopy(slot),
                "reportCount": None,
                "reportHeadersRaw": None,
                "reports": [],
                "notes": [],
                "errors": [],
            }
            event["matches"].append(entry)
            try:
                identity = team_match_identity(tournament_key, match, position)
            except ValueError as error:
                entry["errors"].append(str(error))
                continue
            entry["matchIdentity"] = identity
            try:
                headers = client.get_scout_reports(identity)
            except LovatAPIError:
                entry["errors"].append(
                    "Scout-report request failed; report count is unknown."
                )
                continue
            entry["reportHeadersRaw"] = deepcopy(headers)
            if not isinstance(headers, list) or not all(
                isinstance(h, dict) for h in headers
            ):
                entry["errors"].append(
                    "Unexpected scout-report shape; exact report count unavailable."
                )
                continue
            entry["reportCount"] = len(headers)
            for header in headers:
                # Keep header in its own namespace to avoid collisions with future API fields.
                report = {
                    "uuid": header.get("uuid"),
                    "headerRaw": deepcopy(header),
                    "metrics": None,
                    "timelineRaw": None,
                    "timelineDecoded": None,
                    "errors": [],
                }
                entry["reports"].append(report)
                try:
                    uuid = path_identifier(header.get("uuid"))
                except ValueError:
                    report["errors"].append(
                        "Missing or invalid report UUID; details not requested."
                    )
                    continue
                try:
                    report["metrics"] = deepcopy(client.get_report_metrics(uuid))
                except LovatAPIError:
                    report["errors"].append(
                        "Metrics request failed; other report data retained."
                    )
                try:
                    timeline = client.get_report_timeline(uuid)
                    report["timelineRaw"] = deepcopy(timeline)
                    report["timelineDecoded"] = decode_timeline(timeline)
                except LovatAPIError:
                    report["errors"].append(
                        "Timeline request failed; other report data retained."
                    )
                except ValueError:
                    report["errors"].append(
                        "Unexpected timeline shape retained in timelineRaw."
                    )

    if include_notes:
        try:
            notes = client.get_team_notes(team_number)
            if not isinstance(notes, list) or not all(
                isinstance(n, dict) for n in notes
            ):
                event["errors"].append("Unexpected notes shape; no notes attached.")
            else:
                # Full event+match+robot-position equality; names alone are insufficient.
                for entry in event["matches"]:
                    if entry["matchIdentity"] is not None:
                        entry["notes"] = deepcopy(
                            [
                                note
                                for note in notes
                                if note.get("match") == entry["matchIdentity"]
                            ]
                        )
        except LovatAPIError:
            event["errors"].append(
                "Notes request failed; report headers and metrics may still contain notes."
            )
    event["complete"] = not (
        event["errors"]
        or any(
            match["errors"] or any(report["errors"] for report in match["reports"])
            for match in event["matches"]
        )
    )
    return event


def separate_team_evidence(historical, current_event):
    """Optional container only; never modify or feed this into the Phase 5 payload."""
    if historical.get("teamNumber") != current_event.get("teamNumber"):
        raise ValueError("Historical and current-event team numbers must match.")
    return {
        "teamNumber": current_event["teamNumber"],
        "historical": deepcopy(historical),
        "currentEvent": deepcopy(current_event),
    }
