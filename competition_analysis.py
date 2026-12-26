"""Deterministic UI facts. Resolve existing evidence; never create strategy or scores."""

from combined_evidence_verifier import resolve_evidence
from competition_strategy_report import survives, build_competition_strategy, WITHHELD
import re

# Labels follow the existing glossary. Historical and raw report units stay separate.
METRICS = {
    "scoring": (
        "Scoring rate",
        "fuel/sec while actively scoring",
        "performance.scoring.fuelPerSecond",
    ),
    "auto": (
        "Autonomous output",
        "estimated points/match",
        "performance.estimatedAutoPointsPerMatch",
    ),
    "feeding": (
        "Feeding quantity",
        "fuel fed/match",
        "performance.feeding.totalBallsFedPerMatch",
    ),
    "feedRate": (
        "Feeding rate",
        "fuel/sec while feeding",
        "performance.feeding.feedingRate",
    ),
    "output": (
        "Total fuel output",
        "fuel/match · scoring + feeding",
        "performance.fuelOutput.totalFuelOutputtedPerMatch",
    ),
    "defenseRating": (
        "Defense effectiveness",
        "subjective scout rating",
        "performance.subjectiveRatings.defenseEffectiveness",
    ),
    "roleScoring": (
        "Scoring role tendency",
        "historical role-selection %",
        "tendencies.robotRolePercent.SCORING",
    ),
    "roleFeeding": (
        "Feeding role tendency",
        "historical role-selection %",
        "tendencies.robotRolePercent.FEEDING",
    ),
    "roleDefending": (
        "Defending role tendency",
        "historical role-selection %",
        "tendencies.robotRolePercent.DEFENDING",
    ),
}
CONFLICTS = {
    "contactDefenseTime": ("Contact-defense time", "raw report units"),
    "totalDefenseTime": ("Total defense time", "raw report units"),
    "defenseEffectiveness": ("Defense effectiveness", "subjective scout rating"),
    "autoPath.autoPoints": ("Autonomous points", "reported points"),
    "totalPoints": ("Total points", "reported points"),
}


# Only verified display semantics are promoted to the brief. Notes/timestamps and
# arbitrary scalar identifiers stay in audit; raw report units stay unconverted.
REPORT_LABELS = {metric: label for metric, (label, unit) in CONFLICTS.items()}
REPORT_LABELS.update(
    {
        "scoringRate": "Scoring-specific rate (raw report value)",
        "feedingRate": "Feeding-specific rate (raw report value)",
        "totalBallsFed": "Feeding quantity (raw report value)",
        "totalFuelOutputted": "Total fuel output: scoring + feeding (raw report value)",
        "driverAbility": "Driver ability (subjective scout rating)",
        "accuracy": "Accuracy (subjective scout rating)",
    }
)


def evidence_nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from evidence_nodes(item)
    elif isinstance(value, dict):
        if "evidence" in value:
            if survives(value):
                yield value
            # Do not promote child decisions from a section that was withheld.
            if not survives(value):
                return
        for key, item in value.items():
            if key != "evidence":
                yield from evidence_nodes(item)


def build_analysis(strategy, payload):
    """Use annotated surviving prose; every numeric evidence fact is resolved anew."""
    refs = [r for node in evidence_nodes(strategy) for r in node["evidence"]]
    cited = {
        (r["teamNumber"], r.get("metricPath"))
        for r in refs
        if r["source"] == "historical"
    }
    cited_matches = {
        (r["teamNumber"], r.get("matchIdentity"))
        for r in refs
        if r["source"] != "historical"
    }

    def historical(team, key):
        label, unit, path = METRICS[key]
        ref = {
            "source": "historical",
            "teamNumber": team,
            "metricPath": path,
            "whyRelevant": "Additional scouting context.",
        }
        out = resolve_evidence(ref, payload)
        return {
            "team": team,
            "label": label,
            "unit": unit,
            "value": out.get("value") if out["status"] == "verified" else None,
            "state": out["status"],
            "cited": (team, path) in cited,
        }

    def current(team, match, metric, *, observation=None, leaf=None):
        ref = {
            "source": "currentEventReport"
            if observation
            else "currentEventMatchDerived",
            "teamNumber": team,
            "tournamentKey": payload["matchContext"]["tournamentKey"],
            "matchIdentity": match["matchIdentity"],
            "whyRelevant": "Additional event observation.",
        }
        if observation:
            ref.update(
                reportUuid=observation["reportUuid"],
                fieldPath="/source/metrics/" + metric.replace(".", "/"),
            )
        else:
            ref["fieldPath"] = "/derived/metricComparisons/" + metric + "/" + leaf
        return resolve_evidence(ref, payload)

    # Only an explicit whole-line convention becomes a condition/response widget.
    # Never infer a trigger from a number, split arbitrary prose, or create tactics.
    teleop_ok = (
        build_competition_strategy(strategy, payload)["quickPlan"]["earlyTeleop"]
        != WITHHELD
    )
    adjustments = []
    if teleop_ok:
        for node in evidence_nodes(
            {
                key: strategy[key]
                for key in (
                    "teleopPlan",
                    "robotAssignments",
                    "defensivePlan",
                    "opponentThreats",
                )
            }
        ):
            for field in ("plan", "reason", "whyItMatters"):
                for line in node.get(field, "").splitlines():
                    match = re.fullmatch(r"IF: ([^\n]+?) THEN: ([^\n]+)", line.strip())
                    if match:
                        item = {"condition": match[1], "response": match[2]}
                        if item not in adjustments:
                            adjustments.append(item)

    teams = []
    for alliance in ("red", "blue"):
        for key, entry in payload[alliance].items():
            team = int(key)
            event = entry["currentEvent"]
            data = event.get("data", {})
            counts = data.get("coverage", {}).get("derivedCounts", {})
            teams.append(
                {
                    "team": team,
                    "alliance": alliance,
                    "state": event["state"],
                    "matches": counts.get("matchesWithReports"),
                    "identified": counts.get("uniqueIdentifiedMatches"),
                    "reports": counts.get("retainedReportObjects"),
                    "unresolved": counts.get("unresolvedMatchEntries"),
                    "historicalUnavailable": "error" in entry["historical"],
                }
            )
    comparisons = [
        {
            "key": key,
            "label": METRICS[key][0],
            "unit": METRICS[key][1],
            "facts": [
                dict(historical(t["team"], key), alliance=t["alliance"]) for t in teams
            ],
        }
        for key in ("scoring", "auto", "feeding")
    ]
    our_teams = {
        t["team"]
        for t in teams
        if t["alliance"] == payload["matchContext"]["ourAlliance"]
    }
    opponent_teams = {t["team"] for t in teams if t["team"] not in our_teams}
    profiles = []
    for assignment in strategy["robotAssignments"]:
        if not survives(assignment) or assignment["teamNumber"] not in our_teams:
            continue
        team = assignment["teamNumber"]
        # Cited metrics lead; fill remaining spaces in fixed glossary order, never rank robots.
        keys = sorted(
            ("scoring", "auto", "feeding", "feedRate", "output", "defenseRating"),
            key=lambda k: (
                not ((team, METRICS[k][2]) in cited),
                list(METRICS).index(k),
            ),
        )
        facts = [historical(team, k) for k in keys]
        profiles.append(
            {
                "team": team,
                "role": assignment["role"],
                "reason": assignment["reason"],
                "facts": [f for f in facts if f["value"] is not None][:3],
                "coverage": next(t for t in teams if t["team"] == team),
            }
        )
    opponents = []
    for threat in strategy["opponentThreats"]:
        if survives(threat) and threat["teamNumber"] in opponent_teams:
            opponents.append(
                {
                    "team": threat["teamNumber"],
                    "threat": threat["threat"],
                    "reason": threat["whyItMatters"],
                    "facts": [
                        historical(threat["teamNumber"], k)
                        for k in ("scoring", "auto", "feeding")
                    ],
                }
            )
    conflicts = []
    auto_observations = []
    report_observations = []
    for alliance in ("red", "blue"):
        for key, entry in payload[alliance].items():
            team = int(key)
            for match in entry["currentEvent"].get("data", {}).get("matches", []):
                if not match.get("matchIdentity"):
                    continue
                match_label = (
                    f"QM{match['matchNumber']}" if match["matchType"] == 0 else "Match"
                )
                observations = match["observations"]
                for metric, (label, unit) in CONFLICTS.items():
                    status = current(team, match, metric, leaf="status")
                    if (
                        status["status"] != "verified"
                        or status["value"] != "disagreement"
                    ):
                        continue
                    dots = []
                    for index, observation in enumerate(observations, 1):
                        out = current(team, match, metric, observation=observation)
                        if out["status"] == "verified" and type(out["value"]) in (
                            int,
                            float,
                        ):
                            dots.append({"observation": index, "value": out["value"]})
                    endpoints = {}
                    for leaf in ("min", "max"):
                        out = current(team, match, metric, leaf=leaf)
                        endpoints[leaf] = (
                            out["value"] if out["status"] == "verified" else None
                        )
                    conflicts.append(
                        {
                            "team": team,
                            "match": match_label,
                            "label": label,
                            "unit": unit,
                            "observations": dots,
                            **endpoints,
                            "strategyMatch": (team, match["matchIdentity"])
                            in cited_matches,
                        }
                    )
                for index, observation in enumerate(observations, 1):
                    facts = []
                    for metric, (label, unit) in CONFLICTS.items():
                        fact = current(team, match, metric, observation=observation)
                        if fact["status"] == "verified" and type(fact["value"]) in (
                            int,
                            float,
                        ):
                            facts.append(
                                {"label": label, "unit": unit, "value": fact["value"]}
                            )
                    if facts:
                        report_observations.append(
                            {
                                "team": team,
                                "match": match_label,
                                "observation": index,
                                "facts": facts,
                            }
                        )
                    out = current(
                        team, match, "autoPath.autoPoints", observation=observation
                    )
                    if out["status"] == "verified" and type(out["value"]) in (
                        int,
                        float,
                    ):
                        auto_observations.append(
                            {
                                "team": team,
                                "match": match_label,
                                "observation": index,
                                "value": out["value"],
                                "strategyMatch": (team, match["matchIdentity"])
                                in cited_matches,
                            }
                        )
    conflicts.sort(
        key=lambda c: (
            not c["strategyMatch"],
            c["team"],
            c["match"],
            list(CONFLICTS.values()).index((c["label"], c["unit"])),
        )
    )
    auto_observations.sort(
        key=lambda c: (not c["strategyMatch"], c["team"], c["match"], c["observation"])
    )
    endgame = strategy["endgamePlan"]
    climb = []
    if survives(endgame):
        for ref in endgame["evidence"]:
            if (
                ref["source"] == "historical"
                and ref.get("metricPath")
                == "tendencies.climbResultPercent.NOT_ATTEMPTED"
            ):
                out = resolve_evidence(ref, payload)
                if out["status"] == "verified":
                    climb.append({"team": ref["teamNumber"], "value": out["value"]})
    robots = []
    defense = strategy["defensivePlan"]
    for row in teams:
        team = row["team"]
        assignments = [p for p in profiles if p["team"] == team]
        threats = [p for p in opponents if p["team"] == team]
        robot = {
            "team": team,
            "alliance": row["alliance"],
            "friendly": team in our_teams,
            "coverage": row,
            "assignment": assignments[0] if len(assignments) == 1 else None,
            "threats": threats,
            "facts": [historical(team, k) for k in ("scoring", "auto", "feeding")],
            "conflicts": [c for c in conflicts if c["team"] == team],
            "observations": [o for o in report_observations if o["team"] == team],
            "responses": [],
        }
        robot["defenseRating"] = historical(team, "defenseRating")
        robot["tendencies"] = [
            f
            for f in (
                historical(team, k)
                for k in ("roleScoring", "roleFeeding", "roleDefending")
            )
            if f["value"] is not None
        ]
        if survives(defense):
            robot["responses"] = [
                {
                    "defender": a["defenderTeamNumber"],
                    "target": a["targetTeamNumber"],
                    "reason": a["reason"],
                }
                for a in defense["assignments"]
                if survives(a)
                and team in (a["defenderTeamNumber"], a["targetTeamNumber"])
                and a["defenderTeamNumber"] in our_teams
                and a["targetTeamNumber"] in opponent_teams
            ]
        # Highlight only actual cited report leaves, not an arbitrarily selected scout.
        cited_observations = []
        for match in (
            payload[row["alliance"]][str(team)]["currentEvent"]
            .get("data", {})
            .get("matches", [])
        ):
            for index, observation in enumerate(match.get("observations", []), 1):
                for ref in refs:
                    if (
                        ref["source"] == "currentEventReport"
                        and ref["teamNumber"] == team
                        and ref.get("reportUuid") == observation["reportUuid"]
                        and ref.get("matchIdentity") == match.get("matchIdentity")
                    ):
                        # Verifier annotations are not part of the strict evidence union.
                        clean_ref = {
                            key: ref[key]
                            for key in (
                                "source",
                                "teamNumber",
                                "tournamentKey",
                                "matchIdentity",
                                "reportUuid",
                                "fieldPath",
                                "whyRelevant",
                            )
                        }
                        fact = resolve_evidence(clean_ref, payload)
                        label = next(
                            (
                                label
                                for metric, label in REPORT_LABELS.items()
                                if ref["fieldPath"]
                                == "/source/metrics/" + metric.replace(".", "/")
                            ),
                            None,
                        )
                        if (
                            fact["status"] == "verified"
                            and type(fact.get("value")) in (int, float)
                            and label
                        ):
                            cited_observations.append(
                                {
                                    "match": f"QM{match['matchNumber']}"
                                    if match["matchType"] == 0
                                    else "Match",
                                    "observation": index,
                                    "value": fact["value"],
                                    "label": label,
                                }
                            )
        robot["citedObservations"] = cited_observations
        robots.append(robot)
    return {
        "alliancePlan": strategy["matchSummary"]["ourAllianceSummary"]
        if teleop_ok and survives(strategy["matchSummary"])
        else None,
        "adjustments": adjustments,
        "teleopAvailable": teleop_ok,
        "comparisons": comparisons,
        "profiles": profiles,
        "opponents": opponents,
        "coverage": teams,
        "robots": robots,
        "teleopPlan": strategy["teleopPlan"]["plan"]
        if survives(strategy["teleopPlan"])
        else None,
        "defensePlan": defense["plan"] if survives(defense) else None,
        "conflicts": conflicts,
        "autoObservations": auto_observations,
        "endgame": {
            "plan": endgame["plan"],
            "limitations": endgame["limitations"],
            "notAttempted": climb,
        }
        if survives(endgame)
        else None,
        "autoPlan": strategy["autonomousPlan"]["plan"]
        if survives(strategy["autonomousPlan"])
        else None,
        "opponentCandidates": [
            {"team": t["team"], "fact": historical(t["team"], "scoring")}
            for t in teams
            if t["alliance"] != payload["matchContext"]["ourAlliance"]
        ],
        "ourAlliance": payload["matchContext"]["ourAlliance"],
    }
