"""Pure Phase 6C compaction. No fetching, report selection, or performance averages."""

from collections import Counter
from copy import deepcopy
import hashlib
import json
import math

from current_event_data import EVENTS, LOCATIONS

PERFORMANCE = (
    "totalPoints",
    "totalBallsFed",
    "volleys",
    "feeds",
    "scoringRate",
    "feedingRate",
    "contactDefenseTime",
    "campingDefenseTime",
    "totalDefenseTime",
    "autoPath.autoPoints",
)
RATINGS = ("accuracy", "driverAbility", "defenseEffectiveness")
CATEGORIES = ("robotRoles", "feederType", "climb", "climbResult", "autoClimb")
TIMINGS = ("autoClimbStartTime", "climbStartTime")
FIELDS = PERFORMANCE + RATINGS + CATEGORIES + TIMINGS
PRIVATE_FIELDS = {"scouterUuid", "scouterName", "canModify"}


def canonical_json(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def source_hash(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def finite_number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def lookup(value, path):
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return "missing", None
        value = value[key]
    return ("null" if value is None else "present"), value


def field_state(metrics, path):
    state, value = lookup(metrics, path)
    if state != "present":
        return state, value
    if path in ("robotRoles", "feederType"):
        valid = isinstance(value, list) and all(type(code) is int for code in value)
    elif path in CATEGORIES:
        valid = type(value) is int
    else:
        valid = finite_number(value)
    return ("present" if valid else "invalid"), value


def public_copy(value, path, omitted):
    """Retain metric fields, including new ones; identity metadata is audit-only."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key in PRIVATE_FIELDS or key == "scouter":
                omitted.append(f"{path}.{key}")
            else:
                result[key] = public_copy(item, f"{path}.{key}", omitted)
        return result
    if isinstance(value, list):
        return [
            public_copy(item, f"{path}[{i}]", omitted) for i, item in enumerate(value)
        ]
    return deepcopy(value)


def summarize_timeline(rows):
    """Pair verified event codes conservatively, never decode autoPath here.

    All row references are zero-based into the audit report's timelineRaw.
    Invalid/misordered times disable window derivation for the whole report.
    """
    result = {
        "available": isinstance(rows, list),
        "rowCount": len(rows) if isinstance(rows, list) else None,
        "eventCounts": {},
        "locationsUsed": [],
        "quantityEvents": [],
        "climbRows": [],
        "scoringWindows": [],
        "feedingWindows": [],
        "defendingWindows": [],
        "campingWindows": [],
        "warnings": [],
    }
    if not isinstance(rows, list):
        result["warnings"].append(
            "Timeline missing or malformed; no behavior inferred."
        )
        return result
    starts = {
        0: ("scoringWindows", 1),
        12: ("feedingWindows", 13),
        5: ("defendingWindows", 6),
        3: ("campingWindows", 4),
    }
    stops = {stop: start for start, (_, stop) in starts.items()}
    pending = {}
    counts, locations = Counter(), set()
    previous_time = None
    ordered = True
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) < 3:
            result["warnings"].append(
                f"Row {index}: malformed; open windows invalidated."
            )
            pending.clear()
            continue
        time, event, location = row[:3]
        if (
            not finite_number(time)
            or time < 0
            or (previous_time is not None and time < previous_time)
        ):
            ordered = False
            result["warnings"].append(
                f"Row {index}: invalid or decreasing time; windows withheld."
            )
        if finite_number(time):
            previous_time = time
        known_event = type(event) is int and 0 <= event < len(EVENTS)
        if known_event:
            counts[EVENTS[event]] += 1
        else:
            result["warnings"].append(
                f"Row {index}: unknown event; open windows invalidated."
            )
            pending.clear()
        if type(location) is int and 0 <= location < len(LOCATIONS):
            locations.add(location)
        else:
            result["warnings"].append(
                f"Row {index}: unknown location retained in audit."
            )
        if len(row) > 3:
            result["quantityEvents"].append({"row": index, "value": deepcopy(row[3])})
        if len(row) > 4:
            result["warnings"].append(f"Row {index}: extra columns retained in audit.")
        if known_event and event == 11:
            result["climbRows"].append(index)
        if not known_event:
            continue
        if event == 2 and pending:
            result["warnings"].append(
                f"Row {index}: match-start boundary invalidated open windows."
            )
            pending.clear()
        if event in starts:
            if event in pending:
                result["warnings"].append(
                    f"Row {index}: repeated start; ambiguous window withheld."
                )
                pending[event] = None
            else:
                pending[event] = (index, time)
        elif event in stops:
            start_code = stops[event]
            if start_code not in pending:
                result["warnings"].append(f"Row {index}: stop without start.")
                continue
            start = pending.pop(start_code)
            if start is not None and ordered:
                start_row, start_time = start
                result[starts[start_code][0]].append(
                    {
                        "rows": [start_row, index],
                        "start": start_time,
                        "end": time,
                        "duration": time - start_time,
                    }
                )
    if pending:
        result["warnings"].append(
            "Unclosed or ambiguous windows retained only in audit; no end time invented."
        )
    if not ordered:
        for name, _ in starts.values():
            result[name] = []
    result["eventCounts"] = dict(sorted(counts.items()))
    result["locationsUsed"] = sorted(locations)
    return result


def metric_comparisons(observations):
    comparisons = {}
    for field in FIELDS:
        available, missing = [], Counter()
        for index, observation in enumerate(observations):
            state, value = field_state(observation["source"]["metrics"], field)
            if state == "present":
                available.append((index, value))
            else:
                missing[state] += 1
        if not available:
            status = "noComparableValues"
        elif len(available) == 1:
            status = "singleObservation"
        elif all(value == available[0][1] for _, value in available):
            status = "agreementAmongAvailable"
        else:
            status = "disagreement"
        summary = {
            "status": status,
            "observationIndices": [i for i, _ in available],
            "unavailableCounts": dict(sorted(missing.items())),
        }
        # Ratings, category codes and ambiguous timings never get performance ranges.
        if available and field in PERFORMANCE:
            summary.update(
                min=min(v for _, v in available), max=max(v for _, v in available)
            )
        comparisons[field] = summary
    return comparisons


def build_current_event_strategy(raw_event, scouting_team_number=None):
    """Build a detached representation; raw snapshot hash anchors all source indices."""
    if not isinstance(raw_event, dict) or not isinstance(
        raw_event.get("matches"), list
    ):
        raise ValueError("Expected a Phase 6B object with a matches array.")
    if scouting_team_number is not None and (
        type(scouting_team_number) is not int or scouting_team_number <= 0
    ):
        raise ValueError("Scouting team number must be a positive integer.")
    omitted = []
    result = {
        "schemaVersion": "6C.1",
        "teamNumber": raw_event.get("teamNumber"),
        "tournamentKey": raw_event.get("tournamentKey"),
        "audit": {"sourceSha256": source_hash(raw_event)},
        "compaction": {
            "rulesVersion": 1,
            "auditOnlySections": [
                "scheduleRaw",
                "matches[].teamScheduleRaw",
                "matches[].reportHeadersRaw",
                "matches[].reports[].headerRaw.scouterUuid",
                "matches[].reports[].headerRaw.scouter",
                "matches[].reports[].headerRaw.canModify",
                "matches[].reports[].timelineRaw",
                "matches[].reports[].timelineDecoded",
            ],
            "omittedPaths": omitted,
        },
        "coverage": {
            "sourceComplete": raw_event.get("complete"),
            "errors": deepcopy(raw_event.get("errors", [])),
            "notesRequested": raw_event.get("notesRequested"),
            "scoutingTeamNumber": scouting_team_number,
        },
        "metricClasses": {
            "performance": list(PERFORMANCE),
            "subjectiveRatings": list(RATINGS),
            "categoricalCodes": list(CATEGORIES),
            "ambiguousTimings": list(TIMINGS),
        },
        "matches": [],
        "derivedEventSummary": {},
        "warnings": [],
    }
    root_fields = {
        "teamNumber",
        "tournamentKey",
        "complete",
        "errors",
        "notesRequested",
        "scheduleRaw",
        "matches",
    }
    omitted.extend(sorted(set(raw_event) - root_fields))
    match_ids, report_ids = Counter(), Counter()
    source_counts = Counter({"ownTeam": 0, "externalSource": 0, "unknownSource": 0})
    metrics_available = timelines_available = report_objects = 0
    for mi, match in enumerate(raw_event["matches"]):
        if not isinstance(match, dict):
            result["matches"].append(
                {
                    "sourceIndex": mi,
                    "matchIdentity": None,
                    "errors": ["Malformed match; see audit."],
                    "coverage": {"reportedReportCount": None},
                    "observations": [],
                    "derived": {},
                }
            )
            result["warnings"].append(f"Match index {mi} is malformed.")
            continue
        entry = {
            key: deepcopy(match.get(key))
            for key in (
                "matchIdentity",
                "matchNumber",
                "matchType",
                "position",
                "alliance",
                "finished",
                "scouted",
                "externalReports",
            )
        }
        identity = entry["matchIdentity"]
        if isinstance(identity, str) and identity:
            match_ids[identity] += 1
        entry.update(
            sourceIndex=mi,
            errors=deepcopy(match.get("errors", [])),
            coverage={"reportedReportCount": match.get("reportCount")},
            observations=[],
            derived={},
        )
        entry["matchNotes"] = public_copy(
            match.get("notes", []), f"matches[{mi}].notes", omitted
        )
        match_fields = {
            "matchIdentity",
            "matchNumber",
            "matchType",
            "position",
            "alliance",
            "finished",
            "scouted",
            "externalReports",
            "reportCount",
            "reports",
            "notes",
            "errors",
            "reportHeadersRaw",
            "teamScheduleRaw",
        }
        omitted.extend(
            f"matches[{mi}].{key}" for key in sorted(set(match) - match_fields)
        )
        reports = match.get("reports")
        if not isinstance(reports, list):
            reports = []
            result["warnings"].append(
                f"Match index {mi}: reports array missing or malformed."
            )
        for ri, report in enumerate(reports):
            is_report_object = isinstance(report, dict)
            if not is_report_object:
                report = {"errors": ["Malformed report; see audit."]}
                result["warnings"].append(
                    f"Match index {mi}, report index {ri}: malformed entry retained."
                )
            else:
                report_objects += 1
            report_fields = {
                "uuid",
                "headerRaw",
                "metrics",
                "timelineRaw",
                "timelineDecoded",
                "errors",
            }
            omitted.extend(
                f"matches[{mi}].reports[{ri}].{key}"
                for key in sorted(set(report) - report_fields)
            )
            header = (
                report.get("headerRaw")
                if isinstance(report.get("headerRaw"), dict)
                else {}
            )
            scouter = (
                header.get("scouter") if isinstance(header.get("scouter"), dict) else {}
            )
            source_team = scouter.get("sourceTeamNumber")
            source_class = (
                "unknownSource"
                if scouting_team_number is None
                or type(source_team) is not int
                or source_team <= 0
                else "ownTeam"
                if source_team == scouting_team_number
                else "externalSource"
            )
            if is_report_object:
                source_counts[source_class] += 1
            uuid = report.get("uuid")
            if isinstance(uuid, str) and uuid:
                report_ids[uuid] += 1
            metrics = report.get("metrics")
            source = {
                "metrics": public_copy(
                    metrics, f"matches[{mi}].reports[{ri}].metrics", omitted
                )
            }
            for old, new in [
                ("notes", "headerNotes"),
                ("robotBrokeDescription", "headerBreakDescription"),
            ]:
                if old in header:
                    source[new] = deepcopy(header[old])
            known_header = {
                "uuid",
                "scouterUuid",
                "scouter",
                "canModify",
                "startTime",
                "notes",
                "robotBrokeDescription",
            }
            omitted.extend(
                f"matches[{mi}].reports[{ri}].headerRaw.{key}"
                for key in sorted(set(header) - known_header)
            )
            states = {
                state: [
                    field for field in FIELDS if field_state(metrics, field)[0] == state
                ]
                for state in ("missing", "null", "invalid")
            }
            observation = {
                "sourceIndex": ri,
                "reportUuid": uuid,
                "sourceTeamNumber": source_team,
                "sourceClassification": source_class,
                "timestamps": {},
                "source": source,
                "fieldStatus": {key: value for key, value in states.items() if value},
                "errors": deepcopy(report.get("errors", [])),
                "derived": {
                    "timelineSummary": summarize_timeline(report.get("timelineRaw"))
                },
            }
            if header.get("uuid") != uuid:
                observation["errors"].append(
                    "Report UUID disagrees with header UUID or header UUID is missing."
                )
            if "startTime" in header:
                observation["timestamps"]["headerStartTime"] = deepcopy(
                    header["startTime"]
                )
            if isinstance(metrics, dict) and "timeStamp" in metrics:
                observation["timestamps"]["metricsTimeStamp"] = deepcopy(
                    metrics["timeStamp"]
                )
            if isinstance(metrics, dict):
                metrics_available += 1
            if isinstance(report.get("timelineRaw"), list):
                timelines_available += 1
            entry["observations"].append(observation)
        entry["coverage"]["retainedObservationCount"] = len(reports)
        count = match.get("reportCount")
        if type(count) is int and count != len(reports):
            result["warnings"].append(
                f"Match index {mi}: report count and retained observations disagree."
            )
        entry["derived"]["metricComparisons"] = metric_comparisons(
            entry["observations"]
        )
        result["matches"].append(entry)

    duplicate_matches = {key for key, count in match_ids.items() if count > 1}
    duplicate_reports = {key for key, count in report_ids.items() if count > 1}
    if duplicate_matches or duplicate_reports:
        result["warnings"].append(
            "Duplicate match/report identifiers: observations retained; ambiguous references are ineligible."
        )
    for entry in result["matches"]:
        identity = entry["matchIdentity"]
        for observation in entry["observations"]:
            uuid = observation["reportUuid"]
            observation["referenceEligible"] = (
                isinstance(identity, str)
                and bool(identity)
                and identity not in duplicate_matches
                and isinstance(uuid, str)
                and bool(uuid)
                and uuid not in duplicate_reports
                and not any(
                    "UUID" in error
                    for error in observation["errors"]
                    if isinstance(error, str)
                )
            )
    identified = [
        m
        for m in result["matches"]
        if isinstance(m["matchIdentity"], str) and m["matchIdentity"]
    ]
    result["coverage"]["derivedCounts"] = {
        "scheduleEntriesRetained": len(result["matches"]),
        "uniqueIdentifiedMatches": len(match_ids),
        "unresolvedMatchEntries": len(result["matches"]) - len(identified),
        "matchesWithReports": len(
            {m["matchIdentity"] for m in identified if m["observations"]}
        ),
        "entriesWithConfirmedEmptyReports": sum(
            type(m["coverage"]["reportedReportCount"]) is int
            and m["coverage"]["reportedReportCount"] == 0
            and not m["observations"]
            for m in result["matches"]
        ),
        "entriesWithUnknownReportCount": sum(
            type(m["coverage"]["reportedReportCount"]) is not int
            or m["coverage"]["reportedReportCount"] < 0
            for m in result["matches"]
        ),
        "retainedReportObjects": report_objects,
        "uniqueReportUuids": len(report_ids),
        "duplicateMatchIdentities": len(duplicate_matches),
        "duplicateReportUuids": len(duplicate_reports),
        "reportsWithMetricsObjects": metrics_available,
        "reportsWithTimelineArrays": timelines_available,
        "sourceReportObjects": dict(source_counts),
    }
    for field in FIELDS:
        available_matches, disagreements = set(), set()
        for match in identified:
            comparison = match["derived"].get("metricComparisons", {}).get(field, {})
            if comparison.get("observationIndices"):
                available_matches.add(match["matchIdentity"])
            if comparison.get("status") == "disagreement":
                disagreements.add(match["matchIdentity"])
        result["derivedEventSummary"][field] = {
            "matchesWithValue": len(available_matches),
            "matchesWithDisagreement": len(disagreements),
        }
    return result
