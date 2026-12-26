"""Offline Variant 1 view; the frozen Phase 6C snapshot remains the audit source."""

from copy import deepcopy

from current_event_strategy import canonical_json, metric_comparisons, source_hash
from data_safety import ensure_no_credentials

VIEW_VERSION = "6D.currentEvent.1"
COMPARISON_RULES = {
    "mode": "sparseDisagreements",
    "rulesVersion": "6C.1",
    "reconstructionOwner": "Python",
}


def reconstruct_comparisons(view, match):
    """Never trust supplied derived numbers without checking the retained inputs."""
    if (
        view.get("schemaVersion") != VIEW_VERSION
        or view.get("comparisonRepresentation") != COMPARISON_RULES
    ):
        raise ValueError("Unsupported current-event view or comparison rules.")
    full = metric_comparisons(match["observations"])
    expected = {k: v for k, v in full.items() if v["status"] == "disagreement"}
    if match.get("derived", {}).get("metricComparisons") != expected:
        raise ValueError("Sparse comparisons disagree with retained observations.")
    return full


def build_current_event_llm_payload(phase6c):
    """Copy all observations; omit only audit metadata and reconstructible comparisons."""
    if (
        phase6c.get("schemaVersion") != "6C.1"
        or phase6c.get("compaction", {}).get("rulesVersion") != 1
    ):
        raise ValueError("Expected a supported Phase 6C.1 snapshot.")
    ensure_no_credentials(phase6c)
    view = deepcopy(phase6c)
    view.pop("audit", None)
    view.pop("compaction", None)
    view["schemaVersion"] = VIEW_VERSION
    view["comparisonRepresentation"] = deepcopy(COMPARISON_RULES)
    for match in view["matches"]:
        full = metric_comparisons(match["observations"])
        supplied = match.get("derived", {}).get("metricComparisons")
        # Phase 6C retains malformed matches as placeholders without comparisons.
        if (
            supplied is None
            and match.get("matchIdentity") is None
            and not match["observations"]
        ):
            full = {}
        elif supplied != full:
            raise ValueError("Phase 6C comparisons do not match retained observations.")
        match.setdefault("derived", {})["metricComparisons"] = {
            k: v for k, v in full.items() if v["status"] == "disagreement"
        }
    canonical_json(
        view
    )  # Reject non-JSON/non-finite values before returning a package.
    return view


def current_event_manifest(phase6c, view):
    """Sidecar only: hashes bind the view to an unchanged, separately retained snapshot."""
    return {
        "phase6cSha256": source_hash(phase6c),
        "requestViewSha256": source_hash(view),
        "rawAuditSha256": phase6c.get("audit", {}).get("sourceSha256"),
        "sourceVersion": "6C.1",
        "viewVersion": VIEW_VERSION,
        "auditOnly": ["audit", "compaction"],
        "omittedComparisonStatuses": [
            "agreementAmongAvailable",
            "singleObservation",
            "noComparableValues",
        ],
        "sourceIndexMapping": "matches and observations retain their original array order and sourceIndex",
    }
