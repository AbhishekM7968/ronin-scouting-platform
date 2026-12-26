"""Prompt-contract regressions, not proof of future live-model compliance."""

import os
import unittest
from unittest.mock import patch

from evidence_verifier import verify_strategy_evidence
from strategy_llm import generate_strategy
from strategy_report import format_report
from test_phase5 import fixture_payload, fixture_strategy, mock_response


class InterpretationSafetyTests(unittest.TestCase):
    def setUp(self):
        _, self.payload = fixture_payload()
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-test-secret"}),
            patch("strategy_llm.OpenAI") as factory,
        ):
            client = factory.return_value.__enter__.return_value
            client.responses.parse.return_value = mock_response()
            generate_strategy(self.payload)
            client.responses.parse.assert_called_once()
            # Inspect the instructions actually sent, not an unused policy constant.
            request = client.responses.parse.call_args.kwargs
            self.policy = " ".join(request["input"][0]["content"][0]["text"].split())

    def test_outgoing_policy_prohibits_cross_scale_defense_comparisons(self):
        self.assertIn(
            "Never numerically compare metrics with different units, scales, or meanings",
            self.policy,
        )
        self.assertIn("tendencies.robotRolePercent.DEFENDING", self.policy)
        self.assertIn("performance.subjectiveRatings.defenseEffectiveness", self.policy)
        self.assertIn("Describe them independently", self.policy)
        self.assertIn("not as a ratio, difference, or cross-scale ranking", self.policy)

    def test_outgoing_policy_does_not_equate_activity_with_effectiveness(self):
        for field in (
            "contactDefenseSecondsPerMatch",
            "campingDefenseSecondsPerMatch",
            "totalDefenseSecondsPerMatch",
        ):
            self.assertIn(field, self.policy)
        self.assertIn(
            "Defensive activity alone does not prove an effective defender", self.policy
        )
        self.assertIn(
            "Consider both activity and effectiveness when available", self.policy
        )
        self.assertIn("rather than inferring effectiveness from activity", self.policy)
        self.assertIn(
            "Do not call a robot a 'good defender' or 'proven effective defender' solely",
            self.policy,
        )

    def test_outgoing_policy_does_not_infer_climb_inability_from_missing_data(self):
        self.assertIn(
            "Missing or weak climb evidence does not establish that a robot cannot climb",
            self.policy,
        )
        self.assertIn(
            "NOT_ATTEMPTED observations and null timing are not evidence of physical inability",
            self.policy,
        )
        self.assertIn(
            "unless supplied evidence explicitly supports that specific claim",
            self.policy,
        )
        self.assertIn("missing evidence alone never does", self.policy)

    def test_endgame_and_quick_plan_require_manual_confirmation(self):
        self.assertIn(
            "Confirm current climb capability with the drive team.", self.policy
        )
        self.assertIn(
            "planning decision under limited evidence, not a claim about physical capability",
            self.policy,
        )
        self.assertIn("endgame section AND the finalPhase quick plan", self.policy)

    def test_outgoing_policy_requires_scalar_leaves_and_target_comparisons(self):
        self.assertIn(
            "MUST identify a scalar leaf, never an entire dictionary, array, or distribution",
            self.policy,
        )
        self.assertIn("tendencies.climbResultPercent.NOT_ATTEMPTED", self.policy)
        self.assertIn(
            "explicitly compare it with the other major opponent candidates",
            self.policy,
        )
        self.assertIn("selected target AND alternatives where available", self.policy)
        self.assertIn(
            "why the selected target is strategically preferable", self.policy
        )
        self.assertIn("Account for each opponent", self.policy)

    def test_report_preserves_qualified_endgame_in_both_sections(self):
        strategy = fixture_strategy()
        wording = (
            "Insufficient scouting evidence for a reliable climb assignment. "
            "Confirm current climb capability with the drive team."
        )
        strategy["endgamePlan"]["plan"] = wording
        strategy["driveTeamQuickPlan"]["finalPhase"] = (
            "No planned climb is a planning decision under limited evidence, not a capability claim. "
            + wording
        )
        annotated, warnings = verify_strategy_evidence(strategy, self.payload)
        report = format_report(annotated, self.payload, warnings)
        self.assertEqual(report.count(wording), 2)
        self.assertNotIn("cannot climb", report)
        self.assertNotIn("proven effective defender", report)
        self.assertIn("planning decision under limited evidence", report)


class SectionEvidenceTests(unittest.TestCase):
    def test_endgame_dictionary_citations_suppress_only_endgame_and_final_phase(self):
        _, payload = fixture_payload()
        strategy = fixture_strategy()
        payload["red"]["7447"]["tendencies"]["climbResultPercent"] = {
            "NOT_ATTEMPTED": 98
        }
        strategy["endgamePlan"]["evidence"] = [
            {
                "teamNumber": 7447,
                "metricPath": "tendencies.climbResultPercent",
                "whyRelevant": "Discuss climb observations.",
            }
        ]
        annotated, warnings = verify_strategy_evidence(strategy, payload)
        report = format_report(annotated, payload, warnings)
        self.assertTrue(warnings)
        self.assertIn(
            "ENDGAME\nWithheld pending evidence review for this section", report
        )
        self.assertIn(
            "FINAL PHASE: Withheld pending evidence review of endgamePlan.", report
        )
        self.assertIn("AUTO: " + strategy["driveTeamQuickPlan"]["auto"], report)
        self.assertIn(
            "EARLY TELEOP: " + strategy["driveTeamQuickPlan"]["earlyTeleop"], report
        )
        self.assertIn(
            "MID MATCH: " + strategy["driveTeamQuickPlan"]["midMatch"], report
        )
        self.assertFalse(annotated["teleopPlan"]["verificationIssues"])

    def test_scalar_climb_leaf_is_accepted(self):
        _, payload = fixture_payload()
        strategy = fixture_strategy()
        payload["red"]["7447"]["tendencies"]["climbResultPercent"] = {
            "NOT_ATTEMPTED": 98
        }
        strategy["endgamePlan"]["evidence"] = [
            {
                "teamNumber": 7447,
                "metricPath": "tendencies.climbResultPercent.NOT_ATTEMPTED",
                "whyRelevant": "Limits climb assignment confidence.",
            }
        ]
        annotated, warnings = verify_strategy_evidence(strategy, payload)
        self.assertFalse(warnings)
        self.assertEqual(annotated["endgamePlan"]["evidence"][0]["value"], 98)

    def test_teleop_error_preserves_auto_and_final_phase(self):
        _, payload = fixture_payload()
        strategy = fixture_strategy()
        strategy["teleopPlan"]["evidence"][0]["metricPath"] = "performance.missing"
        annotated, warnings = verify_strategy_evidence(strategy, payload)
        report = format_report(annotated, payload, warnings)
        self.assertIn("EARLY TELEOP: Withheld pending evidence review", report)
        self.assertIn("MID MATCH: Withheld pending evidence review", report)
        self.assertIn("AUTO: " + strategy["driveTeamQuickPlan"]["auto"], report)
        self.assertIn(
            "FINAL PHASE: " + strategy["driveTeamQuickPlan"]["finalPhase"], report
        )

    def test_assignment_issue_suppresses_related_phases_only(self):
        _, payload = fixture_payload()
        strategy = fixture_strategy()
        # A valid reference to another robot does not support this robot's assignment.
        strategy["robotAssignments"][1]["evidence"][0]["teamNumber"] = 7447
        annotated, warnings = verify_strategy_evidence(strategy, payload)
        report = format_report(annotated, payload, warnings)
        self.assertIn(
            "MID MATCH: Withheld pending evidence review of robotAssignments.", report
        )
        self.assertIn(
            "FINAL PHASE: " + strategy["driveTeamQuickPlan"]["finalPhase"], report
        )
        self.assertIn("AUTO: " + strategy["driveTeamQuickPlan"]["auto"], report)

    def test_summary_error_does_not_hide_independently_supported_quick_plan(self):
        _, payload = fixture_payload()
        strategy = fixture_strategy()
        strategy["matchSummary"]["evidence"] = []
        annotated, warnings = verify_strategy_evidence(strategy, payload)
        report = format_report(annotated, payload, warnings)
        self.assertIn("ALLIANCE OVERVIEW\nWithheld pending evidence review", report)
        for text in strategy["driveTeamQuickPlan"].values():
            self.assertIn(text, report)


if __name__ == "__main__":
    unittest.main()
