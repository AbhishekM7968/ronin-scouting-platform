"""Synthetic fixtures only: these numbers are not live team statistics."""

from copy import deepcopy
import unittest

from strategy_data import build_strategy_match_data, build_strategy_team_data


class StrategyDataTests(unittest.TestCase):
    def test_category_labels_and_values(self):
        category = {
            "totalPoints": 100,
            "autoPoints": 20,
            "teleopPoints": 80,
            "accuracy": 90.42,
            "fuelPerSecond": 9.33,
            "volleysPerMatch": 18,
            "totalFuelOutputted": 201,
            "feedingRate": 64.49,
            "feedsPerMatch": 6,
            "totalBallsFed": 36,
            "timeFeeding": 4.67,
            "contactDefenseTime": 0.04,
            "campingDefenseTime": 0.02,
            "totalDefenseTime": 0.06,
            "driverAbility": 4.21,
            "defenseEffectiveness": 2.05,
            "outpostIntakes": 3,
        }
        result = build_strategy_team_data({"teamNumber": 7447, "category": category})
        self.assertEqual(
            result["performance"],
            {
                "estimatedTotalPointsPerMatch": 100,
                "estimatedAutoPointsPerMatch": 20,
                "estimatedTeleopPointsPerMatch": 80,
                "scoring": {
                    "fuelPerSecond": 9.33,
                    "lovatAccuracyEstimatePercent": 90.42,
                    "volleysPerMatch": 18,
                },
                "fuelOutput": {"totalFuelOutputtedPerMatch": 201},
                "feeding": {
                    "feedingRate": 64.49,
                    "feedsPerMatch": 6,
                    "totalBallsFedPerMatch": 36,
                    "timeFeedingSecondsPerMatch": 4.67,
                },
                "defense": {
                    "contactDefenseSecondsPerMatch": 0.04,
                    "campingDefenseSecondsPerMatch": 0.02,
                    "totalDefenseSecondsPerMatch": 0.06,
                },
                "intake": {"outpostIntakesPerMatch": 3},
                "subjectiveRatings": {
                    "driverAbility": 4.21,
                    "defenseEffectiveness": 2.05,
                },
                "climbTiming": {
                    "l1StartTime": None,
                    "l2StartTime": None,
                    "l3StartTime": None,
                    "autoClimbStartTime": None,
                },
            },
        )

    def test_climb_zero_is_null_but_other_zeros_stay_zero(self):
        raw = {
            "category": {
                "l1StartTime": 0,
                "l2StartTime": 0.0,
                "l3StartTime": 12,
                "autoClimbStartTime": 0,
                "accuracy": 0,
                "totalPoints": 0,
                "driverAbility": 0,
                "totalDefenseTime": 0,
            }
        }
        result = build_strategy_team_data(raw)["performance"]
        self.assertEqual(
            result["climbTiming"],
            {
                "l1StartTime": None,
                "l2StartTime": None,
                "l3StartTime": 12,
                "autoClimbStartTime": None,
            },
        )
        self.assertEqual(raw["category"]["l1StartTime"], 0)
        self.assertEqual(result["scoring"]["lovatAccuracyEstimatePercent"], 0)
        self.assertEqual(result["estimatedTotalPointsPerMatch"], 0)
        self.assertEqual(result["subjectiveRatings"]["driverAbility"], 0)
        self.assertEqual(result["defense"]["totalDefenseSecondsPerMatch"], 0)

    def test_missing_fields(self):
        result = build_strategy_team_data({"teamNumber": 7447})
        self.assertIsNone(result["performance"]["estimatedTotalPointsPerMatch"])
        self.assertTrue(all(value is None for value in result["tendencies"].values()))
        self.assertTrue(
            all(value is None for value in result["primaryTendencies"].values())
        )

    def test_breakdown_proportions_are_not_renormalized(self):
        raw = {
            "breakdown": {"robotRole": {"SCORING": 0.76, "FEEDING": 0.6, "NEW_ROLE": 0}}
        }
        result = build_strategy_team_data(raw)
        self.assertEqual(
            result["tendencies"]["robotRole"],
            {
                "SCORING": {"proportion": 0.76, "percent": 76},
                "FEEDING": {"proportion": 0.6, "percent": 60},
                "NEW_ROLE": {"proportion": 0, "percent": 0},
            },
        )
        self.assertEqual(
            result["primaryTendencies"]["primaryRole"],
            {"value": "SCORING", "proportion": 0.76},
        )

    def test_boolean_style_distributions_remain_selection_names(self):
        result = build_strategy_team_data(
            {
                "breakdown": {
                    "scoresWhileMoving": {"TRUE": 0.2, "FALSE": 0.8},
                    "disrupts": {"TRUE": 0, "FALSE": 1},
                }
            }
        )["tendencies"]
        self.assertEqual(
            result["scoresWhileMoving"]["FALSE"], {"proportion": 0.8, "percent": 80}
        )
        self.assertEqual(result["disrupts"]["TRUE"], {"proportion": 0, "percent": 0})

    def test_primary_labels_and_ties(self):
        result = build_strategy_team_data(
            {
                "breakdown": {
                    "fieldTraversal": {"BUMP": 0.5, "TRENCH": 0.5},
                    "intakeType": {"GROUND": 0.7, "OUTPOST": 0.3},
                    "feederType": {"DUMP": 0, "CONTINUOUS": 0},
                }
            }
        )["primaryTendencies"]
        self.assertIsNone(result["preferredTraversal"])
        self.assertIsNone(result["primaryFeederType"])
        self.assertEqual(
            result["primaryIntakeType"], {"value": "GROUND", "proportion": 0.7}
        )

    def test_invalid_values_are_null_with_warnings(self):
        for value in ("90", True, [], {}, float("inf"), float("nan")):
            with self.subTest(value=value):
                result = build_strategy_team_data(
                    {
                        "category": {"accuracy": value},
                        "breakdown": {"robotRole": {"SCORING": value}},
                    }
                )
                self.assertIsNone(
                    result["performance"]["scoring"]["lovatAccuracyEstimatePercent"]
                )
                self.assertIsNone(
                    result["tendencies"]["robotRole"]["SCORING"]["proportion"]
                )
                self.assertTrue(result["dataWarnings"])
        for value in (-0.1, 1.1):
            result = build_strategy_team_data(
                {"breakdown": {"robotRole": {"SCORING": value}}}
            )
            self.assertIsNone(result["primaryTendencies"]["primaryRole"])

    def test_unexpected_response_shape_does_not_guess(self):
        result = build_strategy_team_data({"category": [1, 2], "breakdown": "unknown"})
        self.assertEqual(len(result["dataWarnings"]), 2)
        self.assertIsNone(result["performance"]["estimatedTotalPointsPerMatch"])
        result = build_strategy_team_data({"breakdown": {"robotRole": [0.5]}})
        self.assertIsNone(result["tendencies"]["robotRole"])
        self.assertTrue(result["dataWarnings"])

    def test_six_team_conversion_preserves_raw_and_error(self):
        raw = {
            alliance: {
                str(team): {
                    "teamNumber": team,
                    "category": {"l1StartTime": 0},
                    "breakdown": {"robotRole": {"SCORING": 0.8}},
                    "unknown": {"future": [1, None]},
                }
                for team in teams
            }
            for alliance, teams in (
                ("red", [7447, 8033, 254]),
                ("blue", [1678, 4414, 5940]),
            )
        }
        raw["blue"]["5940"] = {"teamNumber": 5940, "error": "Safe API failure"}
        original = deepcopy(raw)
        clean = build_strategy_match_data(raw)
        self.assertEqual(raw, original)
        for alliance in raw:
            self.assertEqual(list(clean[alliance]), list(raw[alliance]))
            for team in raw[alliance]:
                self.assertEqual(clean[alliance][team]["teamNumber"], int(team))
        self.assertEqual(clean["blue"]["5940"]["error"], "Safe API failure")
        self.assertIsNone(
            clean["blue"]["5940"]["performance"]["estimatedTotalPointsPerMatch"]
        )
        clean["red"]["7447"]["tendencies"]["robotRole"]["SCORING"]["proportion"] = 0
        clean["red"]["7447"]["interpretationNotes"].clear()
        self.assertEqual(raw, original)
        self.assertTrue(clean["red"]["8033"]["interpretationNotes"])


if __name__ == "__main__":
    unittest.main()
