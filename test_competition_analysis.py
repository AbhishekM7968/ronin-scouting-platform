"""Offline numerical semantics, suppression, and UI regression using synthetic data."""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from competition_analysis import build_analysis
from competition_analysis_view import render_analysis, render_alliance
from combined_evidence_verifier import verify_strategy_evidence
from test_combined_strategy import combined_fixture
from test_combined_llm_payload import package_fixture


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.payload = package_fixture()["payload"]
        self.draft = combined_fixture()
        self.annotated, _ = verify_strategy_evidence(self.draft, self.payload)

    def build(self):
        return build_analysis(self.annotated, self.payload)

    def test_numeric_comparisons_are_verified_and_do_not_sum_alliances(self):
        data = self.build()
        self.assertEqual(len(data["comparisons"]), 3)
        for m in data["comparisons"]:
            self.assertEqual(len(m["facts"]), 6)
            self.assertNotIn("total", m)
            for fact in m["facts"]:
                if fact["value"] is not None:
                    self.assertEqual(fact["state"], "verified")

    def test_missing_and_zero_are_distinct_and_null_not_plotted_as_zero(self):
        self.payload["red"]["7447"]["historical"]["performance"]["scoring"][
            "fuelPerSecond"
        ] = None
        facts = self.build()["comparisons"][0]["facts"]
        self.assertIsNone(next(f for f in facts if f["team"] == 7447)["value"])
        self.payload["red"]["7447"]["historical"]["performance"]["scoring"][
            "fuelPerSecond"
        ] = 0
        self.assertEqual(
            next(
                f for f in self.build()["comparisons"][0]["facts"] if f["team"] == 7447
            )["value"],
            0,
        )

    def test_invalid_role_and_threat_prose_cannot_leak(self):
        for node in self.annotated["robotAssignments"]:
            node["verificationIssues"] = ["Invalid"]
            node["role"] = "FORBIDDEN_ROLE"
        for node in self.annotated["opponentThreats"]:
            node["verificationIssues"] = ["Invalid"]
            node["threat"] = "FORBIDDEN_THREAT"
        page = render_analysis(self.build())
        self.assertNotIn("FORBIDDEN", page)
        self.assertEqual(self.build()["profiles"], [])

    def test_invalid_endgame_does_not_leak_plan_or_evidence(self):
        self.annotated["endgamePlan"]["verificationIssues"] = ["Invalid"]
        self.annotated["endgamePlan"]["plan"] = "FORBIDDEN_ENDGAME"
        self.assertIsNone(self.build()["endgame"])
        self.assertNotIn("FORBIDDEN_ENDGAME", render_analysis(self.build()))

    def test_profiles_and_threats_respect_alliance_membership(self):
        self.annotated["robotAssignments"][0]["teamNumber"] = 4415
        self.annotated["opponentThreats"][0]["teamNumber"] = 7447
        data = self.build()
        self.assertNotIn(4415, [p["team"] for p in data["profiles"]])
        self.assertNotIn(7447, [p["team"] for p in data["opponents"]])

    def test_additional_context_is_not_claimed_as_model_citation(self):
        data = self.build()
        for f in data["comparisons"][0]["facts"]:
            if f["team"] in (4415, 5124):
                self.assertFalse(f["cited"])
        self.assertTrue(
            next(f for f in data["comparisons"][0]["facts"] if f["team"] == 7447)[
                "cited"
            ]
        )
        self.assertIn("Additional scouting context", render_analysis(data))

    def test_no_mutation_no_network_and_deterministic(self):
        before = deepcopy((self.annotated, self.payload))
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            self.assertEqual(self.build(), self.build())
        self.assertEqual((self.annotated, self.payload), before)

    def test_unknown_coverage_counts_are_not_zero_or_confidence(self):
        data = self.build()
        row = next(t for t in data["coverage"] if t["team"] == 9408)
        self.assertIsNone(row["reports"])
        self.assertEqual(row["state"], "notRequested")
        self.assertNotIn("confidence", row)

    def test_all_six_robots_have_symmetric_inspection_fields(self):
        robots = self.build()["robots"]
        self.assertEqual(len(robots), 6)
        self.assertEqual(sum(r["friendly"] for r in robots), 3)
        for r in robots:
            for field in (
                "facts",
                "coverage",
                "conflicts",
                "observations",
                "responses",
            ):
                self.assertIn(field, r)
        opponents = [r for r in robots if not r["friendly"]]
        self.assertEqual(len(opponents), 3)
        self.assertTrue(any(not r["threats"] for r in opponents))

    def test_suppressed_role_reason_and_defense_cannot_leak_into_focus(self):
        for assignment in self.annotated["robotAssignments"]:
            assignment["verificationIssues"] = ["invalid"]
            assignment["reason"] = "FORBIDDEN_REASON"
        self.annotated["defensivePlan"]["verificationIssues"] = ["invalid"]
        self.annotated["defensivePlan"]["plan"] = "FORBIDDEN_RESPONSE"
        data = self.build()
        self.assertTrue(all(r["assignment"] is None for r in data["robots"]))
        self.assertTrue(all(not r["responses"] for r in data["robots"]))
        self.assertNotIn("FORBIDDEN", render_analysis(data))

    def test_workspace_has_six_selectors_and_symmetric_plan_panels(self):
        page = render_analysis(self.build())
        self.assertEqual(page.count("data-robot-select="), 6)
        self.assertEqual(page.count("data-robot-panel="), 12)
        self.assertEqual(page.count("data-mobile-panel="), 4)
        for label in ("Robot focus", "Scout disagreement"):
            self.assertIn(label, page)
        alliances = render_alliance(self.build(), True) + render_alliance(
            self.build(), False
        )
        for label in ("Our plan", "Opponent capabilities"):
            self.assertIn(label, alliances)
        self.assertIn("do not establish their planned strategy", alliances)

    def test_current_report_context_never_creates_averages_or_identifiers(self):
        data = self.build()
        text = json.dumps(data["robots"])
        for field in ("reportUuid", "matchIdentity", "fieldPath", "metricPath"):
            self.assertNotIn(field, text)
        self.assertTrue(
            all(
                "average" not in observation
                for r in data["robots"]
                for observation in r["observations"]
            )
        )


ROOT = Path(__file__).resolve().parent


@unittest.skipUnless(
    (ROOT / "output/phase6g/qm70-rematch/combined/combined_strategy.json").exists(),
    "Local QM70 fixture unavailable",
)
class LiveFixtureAnalysisTests(unittest.TestCase):
    def load(self):
        from competition_saved_preview import load_qm70_preview

        return load_qm70_preview(ROOT)

    def test_qm70_verified_ranges_and_subjective_observations(self):
        data = self.load().details["analysis"]
        defense = next(
            c
            for c in data["conflicts"]
            if c["team"] == 2658
            and c["match"] == "QM70"
            and c["label"] == "Contact-defense time"
        )
        self.assertEqual((defense["min"], defense["max"]), (0, 59.24))
        self.assertEqual(
            sorted(o["value"] for o in defense["observations"]), [0, 59.24]
        )
        rating = next(
            c
            for c in data["conflicts"]
            if c["team"] == 2658
            and c["match"] == "QM70"
            and c["label"] == "Defense effectiveness"
        )
        self.assertIsNone(rating["min"])
        self.assertIsNone(rating["max"])
        self.assertEqual(sorted(o["value"] for o in rating["observations"]), [2, 4])

    def test_coverage_and_scoring_exact_values_and_no_technical_ids(self):
        data = self.load().details["analysis"]
        row = next(t for t in data["coverage"] if t["team"] == 2658)
        self.assertEqual(
            (row["matches"], row["identified"], row["reports"], row["unresolved"]),
            (11, 12, 18, 3),
        )
        fact = next(f for f in data["comparisons"][0]["facts"] if f["team"] == 4414)
        self.assertEqual(fact["value"], 9.6)
        text = json.dumps(data)
        for secret in (
            "reportUuid",
            "matchIdentity",
            "fieldPath",
            "metricPath",
            "2026-04-04T",
        ):
            self.assertNotIn(secret, text)

    def test_ui_modes_exist_and_preview_stays_read_only(self):
        from competition_web import SavedPreviewApp

        page = SavedPreviewApp(self.load(), 8766).render().decode()
        for token in (
            'role="tablist"',
            "Overview",
            "Analysis",
            "comparison-plot",
            "range-plot",
            "Evidence &amp; detailed report",
        ):
            self.assertIn(token, page)
        self.assertNotIn("<form", page)
        self.assertIn("prefers-reduced-motion", page)

    def test_qm70_both_alliances_have_report_context_and_known_conflict(self):
        data = self.load().details["analysis"]
        self.assertTrue(all(r["observations"] for r in data["robots"]))
        robot = next(r for r in data["robots"] if r["team"] == 2658)
        observations = [o for o in robot["observations"] if o["match"] == "QM70"]
        self.assertEqual(len(observations), 2)
        values = [
            f["value"]
            for o in observations
            for f in o["facts"]
            if f["label"] == "Contact-defense time"
        ]
        self.assertEqual(sorted(values), [0, 59.24])
        self.assertIn('data-conflict-select="2658"', render_analysis(data))
