"""Offline presentation only: build a short view of surviving combined sections."""

import argparse
import json
import re
from pathlib import Path

from dotenv import load_dotenv
from ai_workflow import write_outputs
from combined_evidence_verifier import verify_strategy_evidence
from current_event_strategy import canonical_json, source_hash
from evidence_verifier import has_evidence_issues

# Mirror the detailed renderer's dependencies without changing the Phase 6 path.
DEPENDENCIES = {
    "auto": ("autonomousPlan",),
    "earlyTeleop": (
        "teleopPlan",
        "robotAssignments",
        "defensivePlan",
        "opponentThreats",
    ),
    "midMatch": ("teleopPlan", "robotAssignments", "defensivePlan", "opponentThreats"),
    "finalPhase": ("endgamePlan",),
}
WITHHELD = "Withheld; review detailed report."
# Presentation bound for readable phase paragraphs; evidence dependencies are unchanged.
PHASE_WORD_LIMIT = 90
# Presentation labels for verified comparison fields, not new metric derivations.
DISAGREEMENT_LABELS = {
    "auto": {"autoPath.autoPoints", "autoClimb", "autoClimbStartTime"},
    "scoring": {"totalPoints", "scoringRate", "volleys"},
    "feeding": {"totalBallsFed", "feedingRate", "feeds"},
    "defense": {
        "contactDefenseTime",
        "campingDefenseTime",
        "totalDefenseTime",
        "defenseEffectiveness",
    },
    "driving": {"driverAbility"},
    "climb": {"climb", "climbResult", "climbStartTime"},
    "observations": set(),
}


def join_labels(labels):
    if len(labels) < 3:
        return " and ".join(labels)
    return ", ".join(labels[:-1]) + ", and " + labels[-1]


TECHNICAL = re.compile(
    r"/source/|/derived/|performance\.|tendencies\.|reportUuid|metricPath|fieldPath|"
    r"\b[0-9a-f]{8}-[0-9a-f-]{27,}\b|\d{4}-\d{2}-\d{2}T\d{2}:",
    re.I,
)


def short_text(text, limit):
    """Never cut a qualification off a sentence; withhold overly long/technical prose."""
    text = " ".join(text.split())
    if not text or len(text.split()) > limit or TECHNICAL.search(text):
        return "See detailed report; confirm before acting."
    return text


def survives(node):
    if isinstance(node, list):
        return all(survives(item) for item in node)
    return (
        isinstance(node, dict)
        and "verificationIssues" in node
        and not has_evidence_issues(node)
        and bool(node.get("evidence"))
        and all(ref.get("status") == "verified" for ref in node["evidence"])
    )


def build_competition_strategy(strategy, payload):
    """Accept verifier annotations, never the unannotated model draft.

    No global risk prose is copied: it lacks section-scoped verification. Threats
    retain model order (at most two); this view does not invent a threat ranking.
    """
    ours = payload["matchContext"]["ourAlliance"]
    theirs = "blue" if ours == "red" else "red"
    quick = {}
    for phase, sections in DEPENDENCIES.items():
        quick[phase] = (
            short_text(strategy["driveTeamQuickPlan"][phase], PHASE_WORD_LIMIT)
            if all(survives(strategy.get(s)) for s in sections)
            else WITHHELD
        )
    roles = []
    for team in payload[ours]:
        matches = [
            r for r in strategy["robotAssignments"] if str(r["teamNumber"]) == team
        ]
        role = (
            short_text(matches[0]["role"], 10)
            if len(matches) == 1 and survives(matches[0])
            else WITHHELD
        )
        roles.append({"teamNumber": int(team), "role": role})
    threats = [
        {"teamNumber": t["teamNumber"], "threat": short_text(t["threat"], 14)}
        for t in strategy["opponentThreats"]
        if survives(t) and str(t["teamNumber"]) in payload[theirs]
    ][:2]
    checks = []
    auto = strategy["autonomousPlan"]
    if survives(auto):
        for check in auto["manualChecksRequired"]:
            text = short_text(check, 18)
            if text not in checks:
                checks.append(text)
    # Two explicit checks, verbatim; endgame confirmation remains in finalPhase.
    checks = checks[:2]
    disputed = {}

    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if "evidence" in node and survives(node):
                for ref in node["evidence"]:
                    if (
                        ref.get("source") == "currentEventMatchDerived"
                        and ref.get("value") == "disagreement"
                    ):
                        parts = ref.get("fieldPath", "").split("/")
                        metric = (
                            parts[3]
                            if len(parts) == 5
                            and parts[1:3] == ["derived", "metricComparisons"]
                            else None
                        )
                        label = next(
                            (
                                name
                                for name, fields in DISAGREEMENT_LABELS.items()
                                if metric in fields
                            ),
                            "observations",
                        )
                        disputed.setdefault(ref["teamNumber"], set()).add(label)
            for key, value in node.items():
                if key != "evidence":
                    visit(value)

    visit(strategy)
    warnings = []
    for team, labels in sorted(disputed.items()):
        ordered = [name for name in DISAGREEMENT_LABELS if name in labels]
        warnings.append(
            f"Scouts disagree on {team} {join_labels(ordered)}; keep its role conditional."
        )
    if any(value == WITHHELD for value in quick.values()) or any(
        r["role"] == WITHHELD for r in roles
    ):
        warnings.append("Some instructions withheld pending evidence review.")
    return {
        "match": short_text(
            payload["matchContext"].get("event")
            or payload["matchContext"]["tournamentKey"],
            16,
        ),
        "ourAlliance": ours,
        "red": list(payload["red"]),
        "blue": list(payload["blue"]),
        "quickPlan": quick,
        "ourRoles": roles,
        "opponentWatch": threats,
        "checkBeforeMatch": checks,
        "warnings": warnings,
    }


def format_competition_report(data):
    lines = [
        data["match"],
        "RED: " + " / ".join(data["red"]) + " | BLUE: " + " / ".join(data["blue"]),
        "",
        "DRIVE TEAM QUICK PLAN",
    ]
    for label, key in [
        ("Auto", "auto"),
        ("Early Teleop", "earlyTeleop"),
        ("Mid Match", "midMatch"),
        ("Final Phase", "finalPhase"),
    ]:
        lines.append(label + ": " + data["quickPlan"][key])
    lines += ["", "OUR ROLES (" + data["ourAlliance"].upper() + ")"]
    lines += [str(r["teamNumber"]) + ": " + r["role"] for r in data["ourRoles"]]
    lines += ["", "OPPONENT WATCH"]
    lines += [
        str(t["teamNumber"]) + ": " + t["threat"] for t in data["opponentWatch"]
    ] or ["No verified threat summary; check detailed report."]
    lines += ["", "CHECK BEFORE MATCH"]
    lines += data["checkBeforeMatch"] or ["Review detailed report for manual checks."]
    lines += ["WARNING: " + warning for warning in data["warnings"]]
    return "\n".join(lines) + "\n"


def generate_competition_files(folder):
    """Recheck saved verification locally; never regenerate or modify the audit report."""
    folder = Path(folder)
    prepared = json.loads((folder / "combined_preflight.json").read_text())
    saved = json.loads((folder / "combined_strategy.json").read_text())
    payload = prepared["package"]["payload"]
    if (
        saved["requestSha256"] != source_hash(prepared["request"])
        or saved["requestSha256"] != prepared["requestSha256"]
        or canonical_json(payload) != prepared["request"]["input"][1]["content"]
    ):
        raise ValueError("Saved strategy and request do not match.")
    annotated, warnings = verify_strategy_evidence(saved["strategy"], payload)
    if (
        annotated != saved["evidenceVerification"]
        or warnings != saved["verificationWarnings"]
    ):
        raise ValueError("Saved evidence verification is stale or inconsistent.")
    data = build_competition_strategy(annotated, payload)
    write_outputs(
        folder,
        {
            "competition_strategy.json": data,
            "competition_strategy_report.txt": format_competition_report(data),
        },
    )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        type=Path,
        help="Folder containing combined preflight and verified strategy",
    )
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parent / ".env")
    try:
        generate_competition_files(args.folder)
    except (ValueError, KeyError, TypeError, OSError):
        parser.exit(
            1,
            "Unable to prepare competition output; check saved inputs and verification.\n",
        )
    print(
        "Saved competition_strategy_report.txt and competition_strategy.json in "
        + str(args.folder)
    )


if __name__ == "__main__":
    main()
