"""Verify team membership, metric paths, and exact source-value lookup.

Successful verification does not establish that metrics have comparable scales,
that tactical inferences are valid, that correlation implies capability, or that
historical behavior remains current. strategy_prompt.py supplies those semantic
rules; this verifier is not a semantic validator of model-generated prose.
"""

from copy import deepcopy


def resolve_evidence(reference, payload):
    result = deepcopy(reference)
    result.update({"alliance": None, "value": None, "status": "invalid"})
    team_number = reference["teamNumber"]
    matches = [
        (alliance, team)
        for alliance in ("red", "blue")
        for team in payload[alliance].values()
        if team["teamNumber"] == team_number
    ]
    if len(matches) != 1:
        result["issue"] = "Team is not uniquely present in this match."
        return result
    alliance, team = matches[0]
    result["alliance"] = alliance
    parts = reference["metricPath"].split(".")
    if parts[0] not in ("performance", "tendencies"):
        result["issue"] = (
            "Evidence must reference a scouting metric under performance or tendencies."
        )
        return result
    value = team
    for part in parts:
        if not isinstance(value, dict) or part not in value:
            result["issue"] = "Metric path does not exist in the submitted payload."
            return result
        value = value[part]
    if isinstance(value, (dict, list)):
        result["issue"] = "Reference must identify a scalar metric, not a whole object."
        return result
    result["value"] = value
    result["status"] = "unavailable" if value is None else "verified"
    if value is None:
        result["issue"] = "The source value is null; it cannot establish capability."
    return result


def verify_strategy_evidence(strategy, payload):
    """Annotate every evidence item and flag unsupported sections without retries."""
    warnings = []

    def walk(value, location):
        if isinstance(value, list):
            return [
                walk(item, f"{location}[{index}]") for index, item in enumerate(value)
            ]
        if not isinstance(value, dict):
            return value
        result = {}
        issues = []
        for key, item in value.items():
            if key == "evidence":
                result[key] = [resolve_evidence(ref, payload) for ref in item]
                for ref in result[key]:
                    if ref["status"] != "verified":
                        issues.append(
                            f"team {ref['teamNumber']} / {ref['metricPath']}: {ref['issue']}"
                        )
                if not any(ref["status"] == "verified" for ref in result[key]):
                    issues.append(
                        "no available verified evidence; conclusions require review."
                    )
            else:
                result[key] = walk(item, f"{location}.{key}")
        if "evidence" in result:
            result["verificationIssues"] = issues
            warnings.extend(f"{location}: {issue}" for issue in issues)
        return result

    annotated = walk(strategy, "strategy")
    for assignment in annotated["robotAssignments"]:
        if not any(
            ref["teamNumber"] == assignment["teamNumber"]
            and ref["status"] == "verified"
            for ref in assignment["evidence"]
        ):
            issue = f"Team {assignment['teamNumber']} assignment lacks available evidence for that robot."
            assignment["verificationIssues"].append(issue)
            warnings.append(issue)
    for assignment in annotated["defensivePlan"]["assignments"]:
        supported = {
            ref["teamNumber"]
            for ref in assignment["evidence"]
            if ref["status"] == "verified"
        }
        if (
            not {assignment["defenderTeamNumber"], assignment["targetTeamNumber"]}
            <= supported
        ):
            issue = "Defense assignment lacks available evidence for both defender and target."
            assignment["verificationIssues"].append(issue)
            warnings.append(issue)
    return annotated, warnings


def has_evidence_issues(value):
    """Check one section (including child assignments), not global warnings."""
    if isinstance(value, list):
        return any(has_evidence_issues(item) for item in value)
    if isinstance(value, dict):
        return bool(value.get("verificationIssues")) or any(
            has_evidence_issues(item)
            for key, item in value.items()
            if key != "verificationIssues"
        )
    return False
