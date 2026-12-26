"""Deterministic presentation of model reasoning and resolved source values."""

import json

from evidence_verifier import has_evidence_issues


UNITS = {
    "estimatedTotalPointsPerMatch": "estimated points/match",
    "estimatedAutoPointsPerMatch": "estimated points/match",
    "estimatedTeleopPointsPerMatch": "estimated points/match",
    "fuelPerSecond": "fuel/sec while scoring",
    "lovatAccuracyEstimatePercent": "Lovat accuracy estimate (not measured shot accuracy)",
    "feedingRate": "fuel/sec while feeding",
    "totalFuelOutputtedPerMatch": "fuel/match (scoring + feeding)",
    "totalBallsFedPerMatch": "fuel/match fed",
    "driverAbility": "subjective rating",
    "defenseEffectiveness": "subjective rating",
}


def evidence_lines(items):
    lines = []
    for item in items:
        path = item["metricPath"]
        label = f"Team {item['teamNumber']} / {path}"
        if item["status"] != "verified":
            lines.append(f"- UNVERIFIED / UNAVAILABLE: {label}. {item['issue']}")
            continue
        unit = UNITS.get(path.split(".")[-1], "")
        if path.startswith("tendencies."):
            unit = "% of relevant observations/selections"
        elif "SecondsPerMatch" in path:
            unit = "seconds/match"
        lines.append(
            f"- {label}: {json.dumps(item['value'], ensure_ascii=False)} {unit}".rstrip()
        )
        lines.append(f"  Model rationale: {item['whyRelevant']}")
    return lines or ["- Insufficient scouting evidence."]


def format_report(strategy, payload, warnings):
    ours = payload["matchContext"]["ourAlliance"]
    theirs = "blue" if ours == "red" else "red"
    event = payload["matchContext"].get("event") or "FRC"
    lines = [
        f"{event.upper()} MATCH STRATEGY",
        "=" * 50,
        "OUR ALLIANCE: " + " / ".join(payload[ours]),
        "OPPONENT ALLIANCE: " + " / ".join(payload[theirs]),
        "Historical Lovat aggregates; source coverage and sample counts unknown.",
        "Evidence verification checks source paths/values, not strategic correctness.",
    ]
    if warnings:
        lines += [
            "",
            "REVIEW REQUIRED — evidence issues; do not treat all recommendations as supported.",
        ]
        lines += ["- " + warning for warning in warnings]

    def section(title, text, node):
        if has_evidence_issues(node):
            text = "Withheld pending evidence review for this section; see structured JSON for the unverified draft."
        lines.extend(["", title, text, "Source evidence (values resolved by Python):"])
        lines.extend(evidence_lines(node["evidence"]))

    summary = strategy["matchSummary"]
    section(
        "ALLIANCE OVERVIEW",
        "\n".join(
            summary[key]
            for key in (
                "ourAllianceSummary",
                "opponentAllianceSummary",
                "keyStrategicDynamic",
            )
        ),
        summary,
    )
    for assignment in strategy["robotAssignments"]:
        section(
            f"ROBOT ASSIGNMENT: {assignment['teamNumber']} — {assignment['role']}",
            assignment["reason"],
            assignment,
        )
    auto = strategy["autonomousPlan"]
    section("AUTONOMOUS", auto["plan"], auto)
    lines += ["Manual check: " + check for check in auto["manualChecksRequired"]]
    path_check = "Autonomous path coordination must be confirmed manually because path data is not currently available."
    if path_check not in auto["manualChecksRequired"]:
        lines.append("Manual check: " + path_check)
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
            f"Consider {assignment['defenderTeamNumber']} defending {assignment['targetTeamNumber']}",
            assignment["reason"],
            assignment,
        )
    endgame = strategy["endgamePlan"]
    section("ENDGAME", endgame["plan"], endgame)
    if not has_evidence_issues(endgame):
        lines += ["Limitation: " + limitation for limitation in endgame["limitations"]]
    lines += ["", "RISKS / UNCERTAINTY"] + [
        "- " + risk for risk in strategy["risksAndUncertainty"]
    ]
    lines += ["", "DRIVE TEAM QUICK PLAN"]
    # Fixed phase dependencies avoid guessing which global warning matters.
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
            section
            for section in dependencies[key]
            if has_evidence_issues(strategy[section])
        ]
        if affected:
            lines.append(
                label
                + ": Withheld pending evidence review of "
                + ", ".join(affected)
                + "."
            )
        else:
            lines.append(label + ": " + strategy["driveTeamQuickPlan"][key])
    return "\n".join(lines) + "\n"


def format_usage(usage):
    labels = {
        "model": "Model",
        "inputTokens": "Input tokens",
        "cachedInputTokens": "Cached input tokens",
        "outputTokens": "Output tokens",
        "reasoningTokens": "Reasoning tokens",
        "totalTokens": "Total tokens",
    }
    return "\n".join(
        f"{label}: {usage.get(key) if usage.get(key) is not None else 'unavailable'}"
        for key, label in labels.items()
    )
