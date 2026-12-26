"""Offline desktop navigation, alliance symmetry and readable-brief boundaries."""

from pathlib import Path
import unittest
from unittest.mock import patch
from competition_analysis import build_analysis
from competition_analysis_view import render_alliance
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from competition_strategy_report import build_competition_strategy, WITHHELD
from combined_evidence_verifier import verify_strategy_evidence
from test_combined_strategy import combined_fixture
from test_combined_llm_payload import package_fixture


class DesktopWorkstationTests(unittest.TestCase):
    def setUp(self):
        self.payload = package_fixture()["payload"]
        self.strategy, _ = verify_strategy_evidence(combined_fixture(), self.payload)

    def analysis(self):
        return build_analysis(self.strategy, self.payload)

    def page(self):
        b = CompetitionBackend(Path("unused"))
        b.event = "2026caoec"
        b.result = build_competition_strategy(self.strategy, self.payload)
        b.details = {
            "analysis": self.analysis(),
            "coverage": {},
            "verificationWarnings": [],
            "report": "AUDIT_ONLY_CANARY /source/metrics/privateField",
        }
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            return CompetitionApp(b).render().decode()

    def test_four_primary_tabs_and_matching_panels(self):
        page = self.page()
        for key in ("brief", "our", "opponent", "analysis"):
            self.assertIn('id="tab-' + key + '"', page)
            self.assertIn('aria-controls="' + key + '-panel"', page)
            self.assertIn('id="' + key + '-panel" role="tabpanel"', page)
        self.assertEqual(page.count('role="tabpanel"'), 4)

    def test_match_hero_retains_match_and_all_six_teams(self):
        page = self.page()
        self.assertIn("OUR ALLIANCE", page)
        self.assertIn("Interactive six-robot matchup", page)
        for alliance in ("red", "blue"):
            for team in self.payload[alliance]:
                self.assertIn('data-rteam="' + team + '"', page)

    def test_audit_is_only_in_secondary_disclosure(self):
        page = self.page()
        normal = page.split('id="brief-panel"')[1].split('id="source-audit"')[0]
        self.assertNotIn("AUDIT_ONLY_CANARY", normal)
        self.assertIn("AUDIT_ONLY_CANARY", page.split('id="source-audit"')[1])
        self.assertNotIn('id="tab-evidence"', page)
        self.assertIn('<details class="audit">', page)

    def test_three_robot_panels_for_each_alliance_even_without_named_threats(self):
        data = self.analysis()
        for friendly in (True, False):
            page = render_alliance(data, friendly)
            self.assertEqual(page.count('class="alliance-robot"'), 3)
            self.assertEqual(page.count("Current-event report observations"), 3)
            self.assertEqual(page.count("Historical role tendencies"), 3)
        self.assertIn(
            "No strategy-specific threat identified", render_alliance(data, False)
        )

    def test_longer_fluent_phase_is_retained_verbatim(self):
        text = (
            "7447 should run the scoring cycles while 9408 performs the assigned feeding role. "
            "Keep 2601 on its verified role until the strategy lead confirms a change. "
            "If the available scout reports conflict, confirm the robot’s current readiness before switching assignments."
        )
        self.assertGreater(len(text.split()), 26)
        self.strategy["driveTeamQuickPlan"]["earlyTeleop"] = text
        data = build_competition_strategy(self.strategy, self.payload)
        self.assertEqual(data["quickPlan"]["earlyTeleop"], text)

    def test_new_paragraph_ceiling_never_cuts_a_qualification(self):
        self.strategy["driveTeamQuickPlan"]["auto"] = "Cycle " * 91 + "unless unsafe."
        data = build_competition_strategy(self.strategy, self.payload)
        self.assertEqual(
            data["quickPlan"]["auto"], "See detailed report; confirm before acting."
        )

    def test_evidence_failure_still_suppresses_long_paragraph(self):
        self.strategy["driveTeamQuickPlan"]["earlyTeleop"] = (
            "VERIFIED_LOOKING_BUT_WITHHELD " * 40
        )
        self.strategy["teleopPlan"]["verificationIssues"] = ["invalid"]
        data = build_competition_strategy(self.strategy, self.payload)
        self.assertEqual(data["quickPlan"]["earlyTeleop"], WITHHELD)

    def test_invalid_alliance_role_explanation_never_survives(self):
        self.strategy["robotAssignments"][0]["verificationIssues"] = ["invalid"]
        self.strategy["robotAssignments"][0]["reason"] = "UNVERIFIED_ROLE_CANARY"
        self.assertNotIn(
            "UNVERIFIED_ROLE_CANARY", render_alliance(self.analysis(), True)
        )

    def test_historical_tendency_is_resolved_as_selection_percent_not_rating(self):
        team = next(iter(self.payload["red"]))
        self.payload["red"][team]["historical"].setdefault("tendencies", {})[
            "robotRolePercent"
        ] = {"DEFENDING": 24}
        robot = next(r for r in self.analysis()["robots"] if str(r["team"]) == team)
        fact = next(
            f for f in robot["tendencies"] if f["label"] == "Defending role tendency"
        )
        self.assertEqual(fact["value"], 24)
        self.assertEqual(fact["unit"], "historical role-selection %")
        self.assertEqual(fact["state"], "verified")
