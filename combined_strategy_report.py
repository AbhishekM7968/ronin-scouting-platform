"""Human-readable combined evidence, with technical identities retained in JSON."""

import json

from evidence_verifier import has_evidence_issues
from strategy_report import evidence_lines as historical_evidence_lines


def evidence_lines(items, payload):
    lines = []
    for ref in items:
        if ref["status"] != "verified":
            lines.append(
                f"- UNVERIFIED / UNAVAILABLE: Team {ref.get('teamNumber', '?')}: {ref['issue']}"
            )
            continue
        if ref["source"] == "historical":
            rendered = historical_evidence_lines([ref])
            rendered[0] = rendered[0].replace(
                "- Team", "- Historical baseline — Team", 1
            )
            lines.extend(rendered)
            continue
        if ref["source"] == "hardware":
            snapshot = payload["hardwareSnapshot"]
            claim = next(
                claim
                for claim in snapshot["teams"][str(ref["teamNumber"])]["claims"]
                if claim["claimId"] == ref["claimId"]
            )
            lines.append(
                f"- Hardware — Team {ref['teamNumber']}: {claim['field']} = "
                + json.dumps(ref["value"], ensure_ascii=False)
            )
            lines.append(
                "  Source: " + claim["source"] + "; observed: " + claim["observedAt"]
            )
            lines.append("  Model rationale: " + ref["whyRelevant"])
            continue
        team = payload[ref["alliance"]][str(ref["teamNumber"])]
        matches = team["currentEvent"]["data"]["matches"]
        match = next(m for m in matches if m["matchIdentity"] == ref["matchIdentity"])
        label = (
            f"QM{match['matchNumber']}"
            if match["matchType"] == 0
            else f"match {match['matchNumber']} (type {match['matchType']})"
        )
        heading = f"Team {ref['teamNumber']} — {ref['tournamentKey']} {label}"
        value = json.dumps(ref["value"], ensure_ascii=False)
        if ref["source"] == "currentEventReport":
            index, observation = next(
                (i, o)
                for i, o in enumerate(match["observations"], 1)
                if o["reportUuid"] == ref["reportUuid"]
            )
            lines.append(
                f"- {heading}, observation {index}: {ref['fieldPath']} = {value} (raw report value)"
            )
            source_team = observation.get("sourceTeamNumber")
            timestamps = observation.get("timestamps", {})
            lines.append(
                f"  Source team: {source_team if source_team is not None else 'unknown'}; "
                f"source timestamps: {json.dumps(timestamps, ensure_ascii=False)}"
            )
        else:
            count = len(ref.get("contributingReportUuids", []))
            lines.append(
                f"- {heading}: Python-derived {ref['fieldPath']} = {value}; "
                f"{count} available observations in this one match."
            )
        lines.append("  Model rationale: " + ref["whyRelevant"])
    return lines or ["- Insufficient scouting evidence."]


def format_report(strategy, payload, warnings):
    ours = payload["matchContext"]["ourAlliance"]
    theirs = "blue" if ours == "red" else "red"
    event = (
        payload["matchContext"].get("event") or payload["matchContext"]["tournamentKey"]
    )
    lines = [
        f"{event.upper()} MATCH STRATEGY",
        "=" * 50,
        "OUR ALLIANCE: " + " / ".join(payload[ours]),
        "OPPONENT ALLIANCE: " + " / ".join(payload[theirs]),
        "Historical baseline + event-specific observations; sources may overlap.",
        "One match is one performance; multiple scout reports are separate observations.",
        "Verification checks source lookup/derivation, not tactical correctness.",
        "Current-event availability: "
        + "; ".join(
            f"{key}: {entry['currentEvent']['state']}"
            for a in ("red", "blue")
            for key, entry in payload[a].items()
        ),
    ]
    if warnings:
        lines += ["REVIEW REQUIRED: affected sections are withheld."] + [
            "- " + w for w in warnings
        ]

    def section(title, text, node):
        if has_evidence_issues(node):
            text = "Withheld pending evidence review for this section; unverified draft retained in JSON."
        lines.extend(["", title, text, "Source evidence (resolved by Python):"])
        lines.extend(evidence_lines(node["evidence"], payload))

    summary = strategy["matchSummary"]
    section(
        "ALLIANCE OVERVIEW",
        "\n".join(
            summary[k]
            for k in (
                "ourAllianceSummary",
                "opponentAllianceSummary",
                "keyStrategicDynamic",
            )
        ),
        summary,
    )
    for assignment in strategy["robotAssignments"]:
        section(
            f"ROBOT ASSIGNMENT: {assignment['teamNumber']}",
            assignment["role"] + "\n" + assignment["reason"],
            assignment,
        )
    auto = strategy["autonomousPlan"]
    section("AUTONOMOUS", auto["plan"], auto)
    if not has_evidence_issues(auto):
        lines += ["Manual check: " + check for check in auto["manualChecksRequired"]]
    lines.append(
        "Manual check: Confirm autonomous routines and path coordination with the drive teams; raw path codes do not establish compatible routes."
    )
    section("TELEOP", strategy["teleopPlan"]["plan"], strategy["teleopPlan"])
    for threat in strategy["opponentThreats"]:
        section(
            f"OPPONENT THREAT: {threat['teamNumber']}",
            threat["threat"] + "\n" + threat["whyItMatters"],
            threat,
        )
    defense = strategy["defensivePlan"]
    section("DEFENSIVE PLAN", defense["plan"], defense)
    for assignment in defense["assignments"]:
        section(
            "DEFENSIVE ASSIGNMENT",
            f"Consider {assignment['defenderTeamNumber']} defending "
            f"{assignment['targetTeamNumber']}: {assignment['reason']}",
            assignment,
        )
    endgame = strategy["endgamePlan"]
    section("ENDGAME", endgame["plan"], endgame)
    if not has_evidence_issues(endgame):
        lines += ["Limitation: " + item for item in endgame["limitations"]]
    lines += ["", "RISKS / UNCERTAINTY"] + [
        "- " + item for item in strategy["risksAndUncertainty"]
    ]
    lines += ["", "DRIVE TEAM QUICK PLAN"]
    dependencies = {
        "auto": ["autonomousPlan"],
        "earlyTeleop": [
            "teleopPlan",
            "robotAssignments",
            "defensivePlan",
            "opponentThreats",
        ],
        "midMatch": [
            "teleopPlan",
            "robotAssignments",
            "defensivePlan",
            "opponentThreats",
        ],
        "finalPhase": ["endgamePlan"],
    }
    for label, key in (
        ("AUTO", "auto"),
        ("EARLY TELEOP", "earlyTeleop"),
        ("MID MATCH", "midMatch"),
        ("FINAL PHASE", "finalPhase"),
    ):
        affected = [
            name for name in dependencies[key] if has_evidence_issues(strategy[name])
        ]
        lines.append(
            label
            + ": "
            + (
                "Withheld pending evidence review of " + ", ".join(affected)
                if affected
                else strategy["driveTeamQuickPlan"][key]
            )
        )
    lines.append(
        "\nFull match/report identifiers and derivation provenance are retained in combined_strategy.json."
    )
    return "\n".join(lines) + "\n"
