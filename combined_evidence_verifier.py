"""Offline source lookup, not general tactical/semantic verification.

Verification does not prove comparability, scout correctness, capability, freshness,
or the validity of a tactical inference. Derived fields use frozen Python rules.
"""

from copy import deepcopy
import math
import re

from pydantic import ValidationError

from combined_evidence_schema import EVIDENCE_ADAPTER, EVIDENCE_VERSION
from combined_llm_payload import SCHEMA_VERSION, validate_alliances
from current_event_llm_payload import (
    COMPARISON_RULES,
    VIEW_VERSION,
    reconstruct_comparisons,
)
from current_event_strategy import FIELDS, field_state
from hardware_strategy import validate_hardware_for_payload, resolve_hardware_evidence


class LookupFailure(ValueError):
    def __init__(self, issue, status="invalid"):
        super().__init__(issue)
        self.status = status


def pointer_parts(path):
    if not path.startswith("/") or re.search(r"~(?![01])", path):
        raise LookupFailure("Expected a valid JSON Pointer with ~0/~1 escaping.")
    return [part.replace("~1", "/").replace("~0", "~") for part in path[1:].split("/")]


def lookup_pointer(value, parts):
    traversed = []
    for part in parts:
        if isinstance(value, dict):
            if part not in value:
                raise LookupFailure("Source field is missing.", "missing")
            value = value[part]
        elif isinstance(value, list):
            # Only verified structural arrays; no arbitrary traversal through audit/derived data.
            allowed = traversed in (
                ["source", "metrics", "robotRoles"],
                ["source", "metrics", "feederType"],
                ["source", "metrics", "autoPath", "positions"],
            )
            if not allowed or not re.fullmatch(r"0|[1-9][0-9]*", part):
                raise LookupFailure("Array indexing is not permitted at this path.")
            if int(part) >= len(value):
                raise LookupFailure("Array element is missing.", "missing")
            value = value[int(part)]
        else:
            if value is None:
                raise LookupFailure(
                    "Source container is explicitly null; field is unavailable.",
                    "unavailable",
                )
            raise LookupFailure("Path traverses a non-container value.")
        traversed.append(part)
    return value


def unique(items, key, value, label):
    matches = [item for item in items if item.get(key) == value]
    if len(matches) != 1:
        raise LookupFailure(f"{label} is missing or ambiguous.")
    return matches[0]


def resolve_evidence(reference, payload):
    """Only resolve facts in the submitted payload or approved reconstructions from it."""
    result = {
        "status": "invalid",
        "value": None,
        "alliance": None,
        "evidenceVersion": EVIDENCE_VERSION,
    }
    try:
        ref = EVIDENCE_ADAPTER.validate_python(reference).model_dump()
        result.update(ref)
        if payload.get("schemaVersion") != SCHEMA_VERSION:
            raise LookupFailure("Unsupported combined payload version.")
        validate_alliances(payload)
        located = [
            (a, t)
            for a in ("red", "blue")
            for t in payload[a].values()
            if t["teamNumber"] == ref["teamNumber"]
        ]
        if len(located) != 1:
            raise LookupFailure("Team is not uniquely present in this match.")
        alliance, team = located[0]
        result["alliance"] = alliance
        if ref["source"] == "hardware":
            snapshot = payload.get("hardwareSnapshot")
            validate_hardware_for_payload(snapshot, payload)
            hardware = resolve_hardware_evidence(ref, snapshot)
            if hardware["status"] != "verified":
                raise LookupFailure(hardware["issue"])
            result.update(hardware)
            result["alliance"] = alliance
            return result
        if ref["source"] == "historical":
            parts = ref["metricPath"].split(".")
            if parts[0] not in ("performance", "tendencies"):
                raise LookupFailure(
                    "Historical path must start with performance or tendencies."
                )
            value = team["historical"]
            for part in parts:
                if not isinstance(value, dict) or part not in value:
                    raise LookupFailure("Historical metric is missing.", "missing")
                value = value[part]
        else:
            event = team["currentEvent"]
            if event["state"] not in ("available", "partial"):
                raise LookupFailure(
                    "Current-event data is not available for citation.", "unavailable"
                )
            view = event["data"]
            if (
                view.get("schemaVersion") != VIEW_VERSION
                or view.get("comparisonRepresentation") != COMPARISON_RULES
            ):
                raise LookupFailure(
                    "Unsupported current-event view or comparison rules."
                )
            if (
                ref["tournamentKey"] != payload["matchContext"]["tournamentKey"]
                or ref["tournamentKey"] != view["tournamentKey"]
                or view["teamNumber"] != ref["teamNumber"]
            ):
                raise LookupFailure("Current-event team or tournament mismatch.")
            match = unique(
                view["matches"], "matchIdentity", ref["matchIdentity"], "Match"
            )
            parts = pointer_parts(ref["fieldPath"])
            if ref["source"] == "currentEventReport":
                # Check event-wide UUID uniqueness, even if a stale eligibility flag says true.
                all_reports = [o for m in view["matches"] for o in m["observations"]]
                unique(all_reports, "reportUuid", ref["reportUuid"], "Report UUID")
                observation = unique(
                    match["observations"], "reportUuid", ref["reportUuid"], "Report"
                )
                if observation.get("referenceEligible") is not True:
                    raise LookupFailure("Report reference is ineligible.")
                allowed = parts[:2] == ["source", "metrics"] or parts in (
                    ["source", "headerNotes"],
                    ["source", "headerBreakDescription"],
                    ["timestamps", "headerStartTime"],
                    ["timestamps", "metricsTimeStamp"],
                )
                if not allowed:
                    raise LookupFailure(
                        "Report evidence must identify an allowed source fact."
                    )
                value = lookup_pointer(observation, parts)
                if parts[:2] == ["source", "metrics"]:
                    metric_path = ".".join(parts[2:])
                    for field in FIELDS:
                        if metric_path == field or metric_path.startswith(field + "."):
                            if (
                                field_state(observation["source"]["metrics"], field)[0]
                                == "invalid"
                            ):
                                raise LookupFailure(
                                    "Source metric has an invalid type/value."
                                )
                    if metric_path in observation.get("fieldStatus", {}).get(
                        "invalid", []
                    ):
                        raise LookupFailure("Source field is marked invalid.")
            else:
                if len(parts) != 4 or parts[:2] != ["derived", "metricComparisons"]:
                    raise LookupFailure(
                        "Only scalar metric-comparison derivations are permitted."
                    )
                field, leaf = parts[2:]
                if field not in FIELDS or leaf not in (
                    "status",
                    "min",
                    "max",
                    "availableObservationCount",
                ):
                    raise LookupFailure("Derived field is not allowlisted.")
                ids = [
                    o.get("reportUuid")
                    for m in view["matches"]
                    for o in m["observations"]
                ]
                if any(
                    o.get("referenceEligible") is not True
                    or ids.count(o.get("reportUuid")) != 1
                    for o in match["observations"]
                ):
                    raise LookupFailure(
                        "Derived inputs contain ineligible or ambiguous reports."
                    )
                comparisons = reconstruct_comparisons(view, match)
                comparison = comparisons[field]
                if leaf == "availableObservationCount":
                    value = len(comparison["observationIndices"])
                elif leaf in comparison:
                    value = comparison[leaf]
                else:
                    raise LookupFailure("Derived scalar is unavailable.", "unavailable")
                result["rulesVersion"] = "6C.1"
                result["contributingReportUuids"] = [
                    match["observations"][i]["reportUuid"]
                    for i in comparison["observationIndices"]
                ]
                result["reconstructed"] = True
        if isinstance(value, (dict, list)):
            raise LookupFailure("Evidence must resolve to a scalar leaf.")
        if isinstance(value, float) and not math.isfinite(value):
            raise LookupFailure("Non-finite source value.")
        result.update(
            value=value, status="unavailable" if value is None else "verified"
        )
        if value is None:
            result["issue"] = (
                "Explicit null is unavailable evidence, not zero or lack of capability."
            )
    except LookupFailure as error:
        result.update(status=error.status, issue=str(error))
    except (
        ValidationError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
    ):
        result.update(
            status="invalid",
            issue="Invalid evidence, payload structure, or reconstruction rules.",
        )
    return result


def verify_strategy_evidence(strategy, payload):
    """Annotate only affected nodes; this does not invoke the frozen report renderer."""
    warnings = []

    def walk(value, location):
        if isinstance(value, list):
            return [walk(v, f"{location}[{i}]") for i, v in enumerate(value)]
        if not isinstance(value, dict):
            return deepcopy(value)
        out = {
            k: walk(v, f"{location}.{k}") for k, v in value.items() if k != "evidence"
        }
        if "evidence" in value:
            references = (
                value["evidence"] if isinstance(value["evidence"], list) else [None]
            )
            out["evidence"] = [resolve_evidence(r, payload) for r in references]
            issues = [r["issue"] for r in out["evidence"] if r["status"] != "verified"]
            if not any(r["status"] == "verified" for r in out["evidence"]):
                issues.append(
                    "No available verified evidence; conclusions require review."
                )
            supported = {
                r.get("teamNumber")
                for r in out["evidence"]
                if r["status"] == "verified"
            }
            required = {
                value[k]
                for k in ("teamNumber", "defenderTeamNumber", "targetTeamNumber")
                if k in value
            }
            if not required <= supported:
                issues.append("Assignment lacks evidence for its referenced robots.")
            if payload.get("hardwareSnapshot") is not None:
                # Narrow deterministic vocabulary guard, not general semantic proof.
                # Generic scoring/feeding/climb evidence may remain performance-only.
                text = " ".join(
                    item
                    for key, item in value.items()
                    if key != "evidence" and isinstance(item, str)
                )
                hardware_terms = r"\b(turret(?:ed)?|dumper|hopper|swerve|fixed[- ]shooter|ground[- ]intake|human[- ]player[- ]intake)\b"
                if re.search(hardware_terms, text, re.IGNORECASE) and not any(
                    reference.get("source") == "hardware"
                    and reference["status"] == "verified"
                    for reference in out["evidence"]
                ):
                    issues.append(
                        "Hardware-dependent wording lacks verified hardware evidence in this section."
                    )
            out["verificationIssues"] = issues
            warnings.extend(f"{location}: {issue}" for issue in issues)
        return out

    return walk(strategy, "strategy"), warnings
