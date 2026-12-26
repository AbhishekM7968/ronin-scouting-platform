"""Offline role-led presentation contracts; no claim of live model compliance."""

from copy import deepcopy
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch
from combined_evidence_verifier import verify_strategy_evidence
from combined_strategy_prompt import COMBINED_INSTRUCTIONS
from competition_analysis import build_analysis
from competition_analysis_view import render_analysis, render_alliance
from competition_overview_view import render_overview
from competition_strategy_report import build_competition_strategy
from test_combined_strategy import combined_fixture
from test_combined_llm_payload import package_fixture


class ResultsOverviewTests(unittest.TestCase):
    def setUp(self):
        self.payload = package_fixture()["payload"]
        self.strategy, _ = verify_strategy_evidence(combined_fixture(), self.payload)

    def render(self):
        return render_overview(
            build_competition_strategy(self.strategy, self.payload),
            build_analysis(self.strategy, self.payload),
        )

    def test_role_led_sections_and_no_artificial_time_phases(self):
        page = self.render()
        for label in (
            "Auto",
            "Our alliance plan",
            "Teammate strengths",
            "Primary teleop plan",
            "Adjust if…",
            "Opponent response",
            "Endgame",
            "Before the match",
            "Matchup at a glance",
        ):
            self.assertIn("<h2>" + label + "</h2>", page)
        self.assertNotIn("Early Teleop", page)
        self.assertNotIn("Mid Match", page)
        self.assertEqual(page.count('class="strength-summary '), 3)

    def test_no_invented_adjustments_in_legacy_prose(self):
        self.strategy["teleopPlan"]["plan"] = "If scoring stalls, ask the drive team."
        self.assertEqual(build_analysis(self.strategy, self.payload)["adjustments"], [])
        self.assertIn("No supported tactical adjustment specified", self.render())

    def test_explicit_condition_is_retained_without_interpretation(self):
        self.strategy["teleopPlan"]["plan"] += (
            "\nIF: The drive team confirms a fault THEN: Follow the supplied fallback plan."
        )
        data = build_analysis(self.strategy, self.payload)
        self.assertEqual(
            data["adjustments"],
            [
                {
                    "condition": "The drive team confirms a fault",
                    "response": "Follow the supplied fallback plan.",
                }
            ],
        )
        self.assertIn("Follow the supplied fallback plan.", self.render())

    def test_invalid_plan_and_adjustments_cannot_leak(self):
        self.strategy["teleopPlan"]["plan"] = (
            "SECRET_BAD_PLAN\nIF: BAD_TRIGGER THEN: BAD_RESPONSE"
        )
        self.strategy["teleopPlan"]["verificationIssues"] = ["invalid"]
        page = self.render()
        for canary in ("SECRET_BAD_PLAN", "BAD_TRIGGER", "BAD_RESPONSE"):
            self.assertNotIn(canary, page)

    def test_invalid_role_does_not_leak_contribution(self):
        self.strategy["robotAssignments"][0]["reason"] = "BAD_ROLE_REASON"
        self.strategy["robotAssignments"][0]["verificationIssues"] = ["invalid"]
        self.assertNotIn("BAD_ROLE_REASON", self.render())

    def test_dependency_failure_blocks_default_plan_and_conditions(self):
        self.strategy["teleopPlan"]["plan"] = (
            "DEPENDENT_PLAN\nIF: DEPENDENT_TRIGGER THEN: DEPENDENT_RESPONSE"
        )
        self.strategy["defensivePlan"]["verificationIssues"] = ["invalid"]
        page = self.render()
        self.assertNotIn("DEPENDENT_", page)

    def test_endgame_failure_does_not_suppress_auto(self):
        self.strategy["endgamePlan"]["verificationIssues"] = ["invalid"]
        self.strategy["endgamePlan"]["plan"] = "BAD_CLIMB"
        self.strategy["autonomousPlan"]["plan"] = "Retained autonomous instruction."
        page = self.render()
        self.assertNotIn("BAD_CLIMB", page)
        self.assertIn("Retained autonomous instruction.", page)

    def test_three_visible_charts_and_separate_defense_scales(self):
        page = render_analysis(build_analysis(self.strategy, self.payload))
        self.assertEqual(page.count('class="comparison-plot"'), 3)
        self.assertNotIn("data-metric-panel=", page)
        self.assertIn("Subjective effectiveness", page)
        self.assertIn("Activity / role selection", page)

    def test_fluent_qualification_not_truncated(self):
        reason = (
            " ".join(["Supported instruction."] * 110)
            + " Confirm capability before acting."
        )
        self.strategy["robotAssignments"][0]["reason"] = reason
        self.assertIn(reason, self.render())

    def test_technical_prose_stays_out_of_overview(self):
        self.strategy["robotAssignments"][0]["reason"] = (
            "Read /source/metrics/privateField."
        )
        self.assertNotIn("/source/", self.render())

    def test_deterministic_nonmutating_offline(self):
        before = deepcopy((self.strategy, self.payload))
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            self.assertEqual(self.render(), self.render())
        self.assertEqual((self.strategy, self.payload), before)

    def test_prompt_contract_for_default_roles_and_explicit_conditions(self):
        prompt = " ".join(COMBINED_INSTRUCTIONS.split())
        for rule in (
            "not artificial early/mid-match tactical changes",
            "contribution, concrete action",
            "IF: <observable condition> THEN: <supported response>",
            "Do not invent triggers",
            "No supported adjustment is preferable",
        ):
            self.assertIn(rule, prompt)


ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "output/phase6g/qm70-rematch/combined"


@unittest.skipUnless(
    (FOLDER / "combined_strategy.json").exists(), "Saved local fixture unavailable"
)
class SavedOverviewTests(unittest.TestCase):
    def test_qm70_audit_unchanged_and_disagreement_visible(self):
        from competition_saved_preview import load_qm70_preview

        paths = [
            FOLDER / "combined_strategy_report.txt",
            FOLDER / "combined_strategy.json",
        ]
        before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        backend = load_qm70_preview(ROOT)
        page = render_overview(backend.result, backend.details["analysis"])
        self.assertIn("Scouts disagree", page)
        self.assertIn("2658", page)
        self.assertIn("No supported tactical adjustment specified", page)
        self.assertEqual(
            before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        )
        for identifier in ("reportUuid", "metricPath", "/source/", "/derived/"):
            self.assertNotIn(identifier, page)

    def test_cited_current_observation_is_resolved_and_labeled(self):
        from competition_saved_preview import load_qm70_preview

        backend = load_qm70_preview(ROOT)
        robot = next(
            r for r in backend.details["analysis"]["robots"] if r["team"] == 4414
        )
        self.assertTrue(robot["citedObservations"])
        self.assertEqual(robot["citedObservations"][0]["match"], "QM70")
        page = render_overview(backend.result, backend.details["analysis"])
        self.assertIn("Strategy-cited event report:", page)
        self.assertNotIn("reportUuid", page)

    def test_coverage_and_disagreement_are_literal_visuals(self):
        from competition_saved_preview import load_qm70_preview

        data = load_qm70_preview(ROOT).details["analysis"]
        page = render_analysis(data)
        self.assertIn("11 of 12 identified matches have reports; not confidence", page)
        self.assertIn('class="observation-row"', page)
        self.assertIn("Separate subjective ratings", page)

    def test_six_equal_alliance_profiles_with_details_secondary(self):
        from competition_saved_preview import load_qm70_preview

        data = load_qm70_preview(ROOT).details["analysis"]
        for friendly in (True, False):
            page = render_alliance(data, friendly)
            self.assertEqual(page.count('class="alliance-robot"'), 3)
            self.assertEqual(page.count('class="robot-depth"'), 3)
