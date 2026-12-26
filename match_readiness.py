"""Transparent source readiness; never a capability score or outcome prediction."""

from datetime import datetime, timezone
import math
from competition_web_backend import coverage


def numeric_leaves(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from numeric_leaves(item)
    elif isinstance(value, list):
        for item in value:
            yield from numeric_leaves(item)
    elif type(value) in (int, float) and math.isfinite(value):
        yield value


def assess_readiness(prepared):
    payload = prepared["package"]["payload"]
    context = payload.get("matchContext", {})
    teams = [
        (alliance, key, entry)
        for alliance in ("red", "blue")
        for key, entry in payload.get(alliance, {}).items()
    ]
    valid = (
        all(len(payload.get(a, {})) == 3 for a in ("red", "blue"))
        and len({k for _, k, _ in teams}) == 6
        and bool(context.get("tournamentKey"))
        and all(str(e.get("teamNumber")) == k for _, k, e in teams)
    )
    rows = coverage(prepared)
    findings = []
    usable = 0
    partial = False
    access_error = False
    for alliance, key, entry in teams:
        historical = entry.get("historical", {})
        values = list(numeric_leaves(historical.get("performance", {})))
        historical_present = any(value != 0 for value in values)
        row = rows[key]
        counts = row["counts"]
        event_metrics = counts.get("reportsWithUsableMetrics", 0)
        known = historical_present or event_metrics > 0
        usable += known
        error = bool(historical.get("error")) or row["state"] == "unavailable"
        access_error |= error
        gaps = (
            row["state"] != "available" or counts.get("unresolvedMatchEntries", 0) > 0
        )
        partial |= gaps or not known or error
        messages = []
        if values and not historical_present:
            messages.append(
                "Historical metrics are all zero; they do not establish poor capability or useful observation coverage."
            )
        if not values:
            messages.append("No historical numeric performance fields available.")
        if not event_metrics:
            messages.append("No current-event reports containing usable known metrics.")
        if counts.get("retainedReportObjects", 0) and not event_metrics:
            messages.append(
                "Returned report listings alone are not usable match observations."
            )
        if error:
            messages.append(
                "A scouting source was unavailable; check access before relying on it."
            )
        if gaps:
            messages.append("Current-event coverage has gaps or was not loaded.")
        findings.append(
            {
                "teamNumber": entry["teamNumber"],
                "alliance": alliance,
                "hasUsableEvidence": known,
                "historicalNumericFields": len(values),
                "historicalAllZero": bool(values) and not historical_present,
                "eventReportsWithMetrics": event_metrics,
                "coverageState": row["state"],
                "messages": messages,
            }
        )
    blocked = not valid or usable == 0
    status = (
        "SOURCE ACCESS ERROR"
        if blocked and access_error
        else "INSUFFICIENT EVIDENCE"
        if blocked
        else "PARTIAL DATA"
        if partial
        else "READY"
    )
    return {
        "version": "10.readiness.1",
        "status": status,
        "blockPaid": blocked,
        "validSixTeamLineup": valid,
        "teamsWithUsableEvidence": usable,
        "teams": findings,
        "collectedAtUtc": prepared.get("collectedAtUtc")
        or prepared.get("sourceSnapshot", {}).get("after", {}).get("capturedAtUtc"),
        "freshnessNote": "Collection time is when this app retrieved data, not proof of when scouts updated it.",
        "checkedAtUtc": datetime.now(timezone.utc).isoformat(),
    }
