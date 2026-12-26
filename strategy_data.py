"""Label supplied Lovat values without recalculating scouting statistics."""

from copy import deepcopy
import math


# Each destination name maps directly to one supplied category field.
PERFORMANCE_FIELDS = {
    "scoring": {
        "fuelPerSecond": "fuelPerSecond",
        "lovatAccuracyEstimatePercent": "accuracy",
        "volleysPerMatch": "volleysPerMatch",
    },
    "fuelOutput": {"totalFuelOutputtedPerMatch": "totalFuelOutputted"},
    "feeding": {
        "feedingRate": "feedingRate",
        "feedsPerMatch": "feedsPerMatch",
        "totalBallsFedPerMatch": "totalBallsFed",
        "timeFeedingSecondsPerMatch": "timeFeeding",
    },
    "defense": {
        "contactDefenseSecondsPerMatch": "contactDefenseTime",
        "campingDefenseSecondsPerMatch": "campingDefenseTime",
        "totalDefenseSecondsPerMatch": "totalDefenseTime",
    },
    "intake": {"outpostIntakesPerMatch": "outpostIntakes"},
    "subjectiveRatings": {
        "driverAbility": "driverAbility",
        "defenseEffectiveness": "defenseEffectiveness",
    },
    "climbTiming": {
        name: name
        for name in ("l1StartTime", "l2StartTime", "l3StartTime", "autoClimbStartTime")
    },
}
POINT_FIELDS = {
    "estimatedTotalPointsPerMatch": "totalPoints",
    "estimatedAutoPointsPerMatch": "autoPoints",
    "estimatedTeleopPointsPerMatch": "teleopPoints",
}
TENDENCY_FIELDS = (
    "robotRole",
    "fieldTraversal",
    "climbResult",
    "beached",
    "scoresWhileMoving",
    "disrupts",
    "autoClimb",
    "feederType",
    "intakeType",
)
INTERPRETATION_NOTES = [
    "Scouting sources are all available tournaments configured in the Lovat account; "
    "pre-event analysis uses historical data wherever available. Source coverage is not verified here.",
    "Category and breakdown aggregation, weighting, and sampling may differ. "
    "No common denominator or observation count is inferred.",
    "Point metrics are Lovat-estimated points per match, not necessarily official FRC scores.",
    "lovatAccuracyEstimatePercent is an observed rating converted by Lovat to a "
    "percentage-like value, not exact measured shot accuracy. Its value is copied unchanged.",
    "driverAbility and defenseEffectiveness are subjective ratings, not percentages "
    "or precise objective measurements.",
    "fuelPerSecond measures output while actively scoring; feedingRate is fuel per "
    "second while feeding. These rates are copied, not recomputed.",
    "totalFuelOutputtedPerMatch includes scoring AND feeding; it is not fuel scored. "
    "totalBallsFedPerMatch is fuel passed through feeding actions.",
    "Volleys, feeds, and outpost intakes are average actions/sequences per match. "
    "Defense and feeding durations are seconds per match.",
    "Climb timing zero is ambiguous and becomes null only in strategy data. "
    "Nonzero timing is preserved without inferring its clock reference.",
    "Breakdown proportions describe relevant observations/selections, not automatically "
    "percentages of matches. robotRole and feederType may be multi-select. "
    "Distributions are not renormalized.",
    "Primary tendencies identify a unique largest positive supplied proportion only; "
    "they are not certain roles or recommendations. Ties yield null.",
    "Null means missing, invalid, or ambiguous data, not zero performance. "
    "Unknown fields remain available in raw data.",
]


def _number(value):
    """Accept finite JSON numbers, without coercing ratings or booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isinstance(value, int) or math.isfinite(value)


def _category_value(category, field, warnings):
    value = category.get(field)
    if value is not None and not _number(value):
        warnings.append(f"category.{field}: expected a number; raw value preserved.")
        return None
    return value


def build_tendency(distribution, field, warnings):
    """Preserve every supplied selection, with an optional readable percent."""
    if distribution is None:
        return None
    if not isinstance(distribution, dict):
        warnings.append(
            f"breakdown.{field}: expected a selection-to-proportion object."
        )
        return None
    result = {}
    for selection, value in distribution.items():
        valid = _number(value) and 0 <= value <= 1
        if value is not None and not valid:
            warnings.append(
                f"breakdown.{field}.{selection}: invalid proportion; raw value preserved."
            )
        result[selection] = {
            "proportion": value if valid else None,
            "percent": round(value * 100, 10) if valid else None,
        }
    return result


def primary_tendency(distribution):
    """Return no label for missing, invalid, tied, or all-zero distributions."""
    if not distribution or any(
        item["proportion"] is None for item in distribution.values()
    ):
        return None
    largest = max(item["proportion"] for item in distribution.values())
    winners = [
        name for name, item in distribution.items() if item["proportion"] == largest
    ]
    if largest <= 0 or len(winners) != 1:
        return None
    return {"value": winners[0], "proportion": largest}


def build_strategy_team_data(raw_team):
    """Create independent strategy data; never mutate the raw team response."""
    warnings = []
    category = raw_team.get("category")
    breakdown = raw_team.get("breakdown")
    if not isinstance(category, dict):
        if category is not None:
            warnings.append(
                "category: expected an object of named metrics; raw response preserved."
            )
        category = {}
    if not isinstance(breakdown, dict):
        if breakdown is not None:
            warnings.append(
                "breakdown: expected an object of named distributions; raw response preserved."
            )
        breakdown = {}

    performance = {
        name: _category_value(category, source, warnings)
        for name, source in POINT_FIELDS.items()
    }
    for group, fields in PERFORMANCE_FIELDS.items():
        performance[group] = {
            name: _category_value(category, source, warnings)
            for name, source in fields.items()
        }
    for name, value in performance["climbTiming"].items():
        if value == 0:
            performance["climbTiming"][name] = None
            warnings.append(f"category.{name}: ambiguous zero normalized to null.")

    tendencies = {
        field: build_tendency(breakdown.get(field), field, warnings)
        for field in TENDENCY_FIELDS
    }
    primary = {
        label: primary_tendency(tendencies[field])
        for label, field in (
            ("primaryRole", "robotRole"),
            ("preferredTraversal", "fieldTraversal"),
            ("primaryIntakeType", "intakeType"),
            ("primaryFeederType", "feederType"),
        )
    }
    result = {
        "teamNumber": raw_team.get("teamNumber"),
        "performance": performance,
        "tendencies": tendencies,
        "primaryTendencies": primary,
        "interpretationNotes": list(INTERPRETATION_NOTES),
        "dataWarnings": warnings,
    }
    if "error" in raw_team:
        result["error"] = deepcopy(raw_team["error"])
    return result


def build_strategy_match_data(raw_match):
    """Retain alliance membership and actual team identifiers, including failures."""
    return {
        alliance: {
            team: build_strategy_team_data(raw)
            for team, raw in raw_match.get(alliance, {}).items()
        }
        for alliance in ("red", "blue")
    }
