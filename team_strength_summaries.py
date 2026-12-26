"""Offline capability context for a future UI, never a second strategy generator.

Relative descriptions compare one verified historical metric at a time. They do
not establish global strength, sampling equivalence, effectiveness or scout truth.
No networking, file writes, schema changes or presentation wiring happen here.
"""

from decimal import Decimal
import math
import re

from competition_analysis import build_analysis, evidence_nodes, REPORT_LABELS
from combined_evidence_verifier import resolve_evidence
from competition_strategy_report import short_text

# Descriptive magnitude classes have no calibrated thresholds in this project.
# Do not promote those labels from old model prose into the new summary surface.
UNSUPPORTED_STRENGTH = re.compile(
    r"\b(elite|dominant|dominates|world[- ]class|top[- ]tier|strong(?:est)?|"
    r"weak(?:est)?|moderate|modest|excellent|poor|exceptional|good|great|superior|inferior|proven effective|"
    r"best|worst|reliable|unreliable)\b",
    re.I,
)

METRIC_CONTEXT = {
    "Scoring rate": ("scoring rate", "fuel/sec while actively scoring"),
    "Autonomous output": ("estimated auto output", "estimated points/match"),
    "Feeding quantity": ("feeding quantity", "fuel fed/match"),
    "Feeding rate": ("feeding rate", "fuel/sec while feeding"),
    "Total fuel output": (
        "total fuel output, including scoring and feeding",
        "fuel/match",
    ),
    "Defense effectiveness": (
        "defense-effectiveness rating",
        "subjective scout rating",
    ),
}


def readable(text):
    """Keep surviving prose verbatim or withhold it, never repair its tactics.

    Source verification alone cannot validate an adjective's semantic calibration.
    This conservative lexical screen is not a complete semantic verifier.
    """
    text = short_text(text, 200)
    if (
        text == "See detailed report; confirm before acting."
        or UNSUPPORTED_STRENGTH.search(text)
    ):
        return None
    return text


def valid_number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def display(value):
    # Preserve supplied precision; comparisons never round a missing value to zero.
    return str(value)


def difference(left, right):
    return format(Decimal(str(left)) - Decimal(str(right)), "f")


def historical_context(robot, robots, label):
    """Metric-local roster comparison, not a capability ranking or prediction."""

    def value(row):
        return next(
            (
                fact["value"]
                for fact in row["facts"]
                if fact["label"] == label
                and fact["state"] == "verified"
                and valid_number(fact["value"])
            ),
            None,
        )

    own_value = value(robot)
    if own_value is None:
        return None
    partners = [
        (row, value(row)) for row in robots if row["alliance"] == robot["alliance"]
    ]
    others = [
        (row, value(row)) for row in robots if row["alliance"] != robot["alliance"]
    ]
    available = [(row, number) for row, number in partners if number is not None]
    opposing = [(row, number) for row, number in others if number is not None]
    name, unit = METRIC_CONTEXT[label]
    prefix = f"Historical {name}: {display(own_value)} {unit}."
    if len(available) != 3:
        return (
            prefix
            + f" The {robot['alliance'].title()} comparison is incomplete; no alliance-leading claim is established."
        )
    peak = max(number for _, number in available)
    leaders = [row for row, number in available if number == peak]
    alliance = robot["alliance"].title()
    if own_value == peak and len(leaders) == 1:
        sentence = f"This is the highest supplied value on {alliance}"
        runners = [
            (row, number) for row, number in available if row["team"] != robot["team"]
        ]
        runner_value = max(number for _, number in runners)
        runners = [row for row, number in runners if number == runner_value]
        runner_names = " / ".join(str(row["team"]) for row in runners)
        sentence += f", ahead of {runner_names} at {display(runner_value)}."
    elif own_value == peak:
        sentence = f"This is tied for the highest supplied value on {alliance}; there is no unique leader."
    else:
        names = " / ".join(str(row["team"]) for row in leaders)
        sentence = f"It is below {alliance}'s {names} at {display(peak)}."
    if len(opposing) != 3:
        return prefix + " " + sentence + " Opposing-alliance comparison is incomplete."
    other_peak = max(number for _, number in opposing)
    other_leaders = [row for row, number in opposing if number == other_peak]
    names = " / ".join(str(row["team"]) for row in other_leaders)
    other_alliance = other_leaders[0]["alliance"].title()
    sentence += f" {other_alliance}'s highest supplied value is {display(other_peak)} for {names}."
    if own_value == peak and len(leaders) == 1 and own_value < other_peak:
        lead = Decimal(str(own_value)) - Decimal(str(runner_value))
        gap = Decimal(str(other_peak)) - Decimal(str(own_value))
        sentence += f" The lead on {alliance} is {difference(own_value, runner_value)}; the gap to {names} is {difference(other_peak, own_value)} {unit}."
        if lead < gap:
            sentence += (
                f" The lead within {alliance} is smaller than that cross-alliance gap."
            )
    return prefix + " " + sentence


def material_disagreements(nodes, team, payload):
    """Check the exact cited team/match/metric, not every dispute in the event.

    Verification and approved comparison reconstruction remain the existing
    verifier's job. Internal identifiers never enter the human-facing result.
    """
    affected = []
    for node in evidence_nodes(nodes):
        for reference in node["evidence"]:
            if reference["teamNumber"] != team:
                continue
            if reference["source"] == "currentEventReport":
                pointer = reference.get("fieldPath", "")
                if not pointer.startswith("/source/metrics/"):
                    continue
                metric = pointer[len("/source/metrics/") :].replace("/", ".")
            elif reference["source"] == "currentEventMatchDerived":
                parts = reference.get("fieldPath", "").split("/")
                if len(parts) != 5 or parts[1:3] != ["derived", "metricComparisons"]:
                    continue
                metric = parts[3]
            else:
                continue
            if metric not in REPORT_LABELS:
                continue
            status = resolve_evidence(
                {
                    "source": "currentEventMatchDerived",
                    "teamNumber": team,
                    "tournamentKey": reference["tournamentKey"],
                    "matchIdentity": reference["matchIdentity"],
                    "fieldPath": "/derived/metricComparisons/" + metric + "/status",
                    "whyRelevant": "Check disagreement on the exact cited current-event metric.",
                },
                payload,
            )
            if status["status"] == "verified" and status["value"] == "disagreement":
                label = REPORT_LABELS[metric].lower()
                if label not in affected:
                    affected.append(label)
    return affected


def build_team_strength_summaries(strategy, payload):
    """Accept verifier-annotated strategy and the exact combined request payload.

    All six robots receive metric context regardless of named model threats.
    Existing roles/responses are attributed, never selected from metric comparisons.
    The new structure is deliberately not wired into the current Results UI yet.
    """
    analysis = build_analysis(strategy, payload)
    summaries = []
    for robot in analysis["robots"]:
        alliance = robot["alliance"].title()
        uncertainty = []
        assignment = robot["assignment"]
        retained = (
            assignment is not None if robot["friendly"] else bool(robot["threats"])
        )
        raw_role = assignment["role"] if assignment else None
        role = readable(raw_role) if raw_role else None
        if robot["friendly"]:
            role_or_threat = (
                f"Assigned on {alliance}: {role}"
                if role
                else f"Role on {alliance} requires confirmation."
            )
            why = readable(assignment["reason"]) if assignment else None
            if not why:
                why = "A sufficiently scoped role explanation is not available; confirm the contribution with the strategy lead."
        else:
            # Do not promote a legacy 'primary threat' label to absolute strength.
            role_or_threat = (
                f"Strategy-identified {alliance} concern in this matchup."
                if retained
                else f"No robot-specific response supplied for {alliance} {robot['team']}."
            )
            reasons = [readable(threat["reason"]) for threat in robot["threats"]]
            why = " ".join(reason for reason in reasons if reason)
            if not why:
                why = f"The supplied strategy does not establish a robot-specific response for {robot['team']}. Available scouting describes capability context, not opponent intentions."

        facts = assignment["facts"] if assignment else robot["facts"]
        metrics = [
            {
                "label": fact["label"],
                "value": fact["value"],
                "unit": fact["unit"],
                "source": "historical",
                "strategyCited": fact["cited"],
            }
            for fact in facts
            if fact["state"] == "verified" and valid_number(fact["value"])
        ][:3]
        # A rate/quantity is a fact, not proof that the assigned role will work.
        strengths = []
        for fact in metrics:
            name = METRIC_CONTEXT[fact["label"]][0]
            strengths.append(f"{name}: {display(fact['value'])} {fact['unit']}")
        strength_summary = (
            "Historical scouting records " + "; ".join(strengths) + "."
            if strengths
            else "Insufficient verified historical metrics to describe this robot’s contribution."
        )
        context = [
            historical_context(robot, analysis["robots"], label)
            for label in ("Scoring rate", "Feeding quantity")
        ]
        context = " ".join(sentence for sentence in context if sentence)
        if not context:
            context = "Insufficient comparable historical metrics for matchup context."

        responses = []
        # Retain an assignment only with the same dependency state used by the UI.
        if analysis["teleopAvailable"]:
            if robot["friendly"] and assignment:
                text = readable(assignment["reason"])
                if text:
                    responses.append(text)
            for response in robot["responses"]:
                text = readable(response["reason"])
                if text:
                    responses.append(
                        f"{response['defender']} → {response['target']}: {text}"
                    )
        if not robot["friendly"] and analysis["teleopAvailable"]:
            responses += [
                text
                for threat in robot["threats"]
                if (text := readable(threat["reason"]))
            ]
        if not responses:
            responses = [
                "No additional robot-specific tactical response is established; confirm before changing assignments."
            ]
        conflicts = robot["conflicts"]
        if conflicts:
            labels = list(
                dict.fromkeys(conflict["label"].lower() for conflict in conflicts)
            )
            uncertainty.append(
                "Scouts disagree on "
                + ", ".join(labels)
                + "; reports remain separate. Confirm affected capability before relying on it."
            )
        source_nodes = (
            strategy["robotAssignments"]
            if robot["friendly"]
            else strategy["opponentThreats"]
        )
        role_nodes = [
            node for node in source_nodes if node["teamNumber"] == robot["team"]
        ]
        # A defensive assignment can materially concern either end of the pairing.
        defense = strategy["defensivePlan"]
        if analysis["teleopAvailable"]:
            role_nodes.append(defense)
        affected = material_disagreements(role_nodes, robot["team"], payload)
        if affected:
            qualification = (
                " The strategy cites disputed "
                + ", ".join(affected)
                + "; keep the affected recommendation conditional and confirm capability before acting."
            )
            why += qualification
            responses.append(qualification.strip())
            uncertainty.insert(
                0,
                "Material disagreement in the cited evidence: "
                + ", ".join(affected)
                + ".",
            )
        coverage = robot["coverage"]
        if coverage["state"] != "available":
            uncertainty.append(
                f"Current-event data is {coverage['state']}; this is not evidence of no capability."
            )
        if coverage["unresolved"]:
            uncertainty.append(
                f"{coverage['unresolved']} event entries have unresolved identity; they do not support match-specific conclusions."
            )
        if coverage["matches"] is None or coverage["identified"] is None:
            uncertainty.append("Current-event match coverage is unknown.")
        elif coverage["matches"] < coverage["identified"]:
            uncertainty.append(
                f"Reports cover {coverage['matches']} of {coverage['identified']} identified matches."
            )
        if len(metrics) < 3:
            uncertainty.append(
                "Some historical supporting metrics are unavailable; missing is not zero."
            )
        if any(m["label"] == "Autonomous output" and m["value"] == 0 for m in metrics):
            uncertainty.append(
                "A zero historical auto estimate does not establish no autonomous capability."
            )
        uncertainty.append(
            "Historical source coverage and sampling are unknown; historical and current-event data may overlap."
        )
        if retained and (
            (robot["friendly"] and (not role or not readable(assignment["reason"])))
            or (
                not robot["friendly"]
                and any(not readable(t["reason"]) for t in robot["threats"])
            )
        ):
            uncertainty.append(
                "Uncalibrated or technical strategy wording was withheld here; the saved audit is unchanged."
            )
        summaries.append(
            {
                "teamNumber": robot["team"],
                "alliance": robot["alliance"],
                "roleOrThreat": role_or_threat,
                "strengthSummary": strength_summary,
                "matchupContext": context,
                "whyItMatters": why,
                "tacticalResponse": " ".join(dict.fromkeys(responses)),
                "keyMetrics": metrics,
                "uncertainties": uncertainty,
            }
        )
    return summaries
