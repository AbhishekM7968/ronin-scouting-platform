"""Offline Results composition and presentation boundaries; no live generation."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from combined_evidence_verifier import verify_strategy_evidence
from competition_analysis import build_analysis
from competition_results_view import overview, alliance_workspace, analysis_workspace
from competition_strategy_report import build_competition_strategy
from team_strength_summaries import build_team_strength_summaries
from test_combined_llm_payload import package_fixture
from test_combined_strategy import combined_fixture


class ResultsWorkstationTests(unittest.TestCase):
    def setUp(self):
        self.payload = package_fixture()["payload"]
        self.strategy, _ = verify_strategy_evidence(combined_fixture(), self.payload)

    def data(self):
        return (
            build_competition_strategy(self.strategy, self.payload),
            build_analysis(self.strategy, self.payload),
            build_team_strength_summaries(self.strategy, self.payload),
        )

    def page(self):
        brief, data, summaries = self.data()
        return overview(brief, data, summaries)

    def test_six_clickable_hero_robots_and_correct_our_alliance(self):
        page = self.page().split('class="overview-command"')[0]
        self.assertEqual(page.count('data-hero="true"'), 6)
        self.assertIn('data-ours="true"', page)
        self.assertIn("VS", page)
        self.payload["matchContext"]["ourAlliance"] = "blue"
        page = self.page().split('class="overview-command"')[0]
        self.assertIn('hero-roster blue" data-ours="true"', page)

    def test_primary_teleop_replaces_artificial_phase_layout(self):
        page = self.page()
        for key in ("auto", "teleop", "endgame"):
            self.assertIn('data-rplan="' + key + '"', page)
            self.assertIn('data-rplan-panel="' + key + '"', page)
        self.assertNotIn("Early Teleop", page)
        self.assertNotIn("Mid Match", page)
        self.assertNotIn("Opponent response", page)

    def test_default_has_no_fabricated_condition_diagram(self):
        page = self.page()
        self.assertIn("No structured adjustment supplied", page)
        self.assertNotIn('class="condition-node"', page)

    def test_explicit_condition_becomes_expandable_if_then(self):
        self.strategy["teleopPlan"]["plan"] += (
            "\nIF: The drive team confirms a fault THEN: Follow the supplied fallback plan."
        )
        page = self.page()
        self.assertIn('class="condition-node"', page)
        self.assertIn("<span>IF</span>The drive team confirms a fault", page)
        self.assertIn("<strong>THEN</strong>Follow the supplied fallback plan.", page)

    def test_failed_evidence_cannot_leak_plan_or_adjustment(self):
        self.strategy["teleopPlan"]["verificationIssues"] = ["invalid"]
        self.strategy["teleopPlan"]["plan"] = (
            "FAILED_CANARY\nIF: BAD_TRIGGER THEN: BAD_RESPONSE"
        )
        page = self.page()
        for token in ("FAILED_CANARY", "BAD_TRIGGER", "BAD_RESPONSE"):
            self.assertNotIn(token, page)

    def test_metrics_have_units_and_switch_hooks(self):
        page = self.page()
        for i in range(3):
            self.assertIn('data-rmetric="' + str(i) + '"', page)
            self.assertIn('data-rmetric-panel="' + str(i) + '"', page)
        self.assertIn("Historical · fuel/sec while actively scoring", page)

    def test_alliance_studios_use_one_selected_robot_workspace_each(self):
        brief, data, summaries = self.data()
        for friendly, name in ((True, "our"), (False, "opponent")):
            page = alliance_workspace(data, summaries, friendly)
            self.assertEqual(page.count('data-roster="' + name + '"'), 3)
            self.assertEqual(page.count("data-focus-team="), 3)
            self.assertIn('class="profile-story"', page)
            self.assertIn('data-rdeep="true"', page)
            self.assertIn("Nearest same-alliance scoring value", page)

    def test_alliance_without_calibrated_summary_is_honest(self):
        brief, data, summaries = self.data()
        page = alliance_workspace(data, [], False)
        self.assertIn("Calibrated capability summary is unavailable", page)
        self.assertNotIn("Primary opposing scoring threat", page)

    def test_analysis_has_shared_metric_figures_coverage_and_separate_observations(
        self,
    ):
        brief, data, summaries = self.data()
        page = analysis_workspace(data, summaries)
        self.assertEqual(page.count('class="analysis-figure"'), 3)
        self.assertIn('class="coverage-figure"', page)
        self.assertIn("No averaging or confidence intervals", page)
        self.assertIn('data-focus-scope="disputes"', page)
        self.assertNotIn("reportUuid", page)

    def test_rendering_is_offline_deterministic_and_nonmutating(self):
        before = deepcopy((self.strategy, self.payload))
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            self.assertEqual(self.page(), self.page())
        self.assertEqual(before, (self.strategy, self.payload))

    def test_javascript_is_presentation_only_and_reduced_motion_supported(self):
        script = Path("competition_results.js").read_text()
        for token in (
            "fetch(",
            "XMLHttpRequest",
            "localStorage",
            "OPENAI_API_KEY",
            "LOVAT_TOKEN",
        ):
            self.assertNotIn(token, script)
        self.assertIn("focusResultRobot", script)
        self.assertIn("pointerenter", script)
        self.assertIn(
            "prefers-reduced-motion", Path("competition_results.css").read_text()
        )
