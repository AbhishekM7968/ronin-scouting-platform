"""Offline calibration regressions, not proof of future model prose quality."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from combined_evidence_verifier import verify_strategy_evidence
from combined_strategy_prompt import COMBINED_INSTRUCTIONS, PROMPT_VERSION
from team_strength_summaries import build_team_strength_summaries, readable
from test_combined_llm_payload import package_fixture
from test_combined_strategy import combined_fixture


class TeamStrengthTests(unittest.TestCase):
    def setUp(self):
        self.payload = package_fixture()["payload"]
        self.draft = combined_fixture()
        self.strategy, _ = verify_strategy_evidence(self.draft, self.payload)

    def build(self):
        return build_team_strength_summaries(self.strategy, self.payload)

    def test_all_six_have_human_facing_fields_and_all_three_opponents(self):
        rows = self.build()
        self.assertEqual(len(rows), 6)
        fields = {
            "teamNumber",
            "alliance",
            "roleOrThreat",
            "strengthSummary",
            "matchupContext",
            "whyItMatters",
            "tacticalResponse",
            "keyMetrics",
            "uncertainties",
        }
        self.assertTrue(all(set(row) == fields for row in rows))
        opponents = [
            r
            for r in rows
            if r["alliance"] != self.payload["matchContext"]["ourAlliance"]
        ]
        self.assertEqual(len(opponents), 3)
        self.assertTrue(
            all(row["strengthSummary"] and row["matchupContext"] for row in opponents)
        )

    def test_missing_named_threats_do_not_create_tactical_assignments(self):
        self.strategy["opponentThreats"] = []
        rows = [
            r
            for r in self.build()
            if r["alliance"] != self.payload["matchContext"]["ourAlliance"]
        ]
        self.assertTrue(
            all(
                "No robot-specific response supplied" in r["roleOrThreat"] for r in rows
            )
        )
        self.assertTrue(
            all("not opponent intentions" in r["whyItMatters"] for r in rows)
        )

    def test_unsupported_strength_words_are_withheld_not_rewritten_as_tactics(self):
        node = self.strategy["robotAssignments"][0]
        node["role"] = "Elite scorer"
        node["reason"] = "A dominant robot should force the opposition into defense."
        row = next(r for r in self.build() if r["teamNumber"] == node["teamNumber"])
        self.assertNotIn("Elite", json.dumps(row))
        self.assertNotIn("dominant", json.dumps(row))
        self.assertIn("requires confirmation", row["roleOrThreat"])
        self.assertTrue(any("wording was withheld" in s for s in row["uncertainties"]))

    def test_technical_or_overlong_prose_is_not_promoted(self):
        self.assertIsNone(
            readable(
                "Report 11111111-1111-1111-1111-111111111111 /source/metrics/scoringRate"
            )
        )
        self.assertIsNone(readable("instruction " * 201))
        self.assertEqual(
            readable("Feed only after confirming the assigned role."),
            "Feed only after confirming the assigned role.",
        )

    def test_invalid_assignment_does_not_leak(self):
        node = self.strategy["robotAssignments"][0]
        node["reason"] = "INVALID_CANARY"
        node["role"] = "INVALID_ROLE"
        node["verificationIssues"] = ["Invalid"]
        text = json.dumps(self.build())
        self.assertNotIn("INVALID_CANARY", text)
        self.assertNotIn("INVALID_ROLE", text)

    def test_no_scores_tiers_or_confidence_fields_are_created(self):
        rows = self.build()
        for row in rows:
            for key in row:
                self.assertNotIn(
                    key,
                    (
                        "rank",
                        "tier",
                        "score",
                        "confidence",
                        "confidencePercent",
                        "weight",
                    ),
                )
        self.assertNotIn("confidence percentage", json.dumps(rows))

    def test_missing_is_not_zero_and_incomplete_comparison_has_no_leader(self):
        self.payload["red"]["7447"]["historical"]["performance"]["scoring"][
            "fuelPerSecond"
        ] = None
        self.strategy, _ = verify_strategy_evidence(self.draft, self.payload)
        rows = self.build()
        row = next(r for r in rows if r["teamNumber"] == 7447)
        self.assertFalse(any(m["label"] == "Scoring rate" for m in row["keyMetrics"]))
        context = next(r for r in rows if r["teamNumber"] == 9408)["matchupContext"]
        self.assertIn("comparison is incomplete", context)

    def test_tied_values_do_not_create_unique_leader(self):
        for entry in self.payload["red"].values():
            entry["historical"]["performance"]["scoring"] = {"fuelPerSecond": 4}
        self.strategy, _ = verify_strategy_evidence(self.draft, self.payload)
        rows = [r for r in self.build() if r["alliance"] == "red"]
        self.assertTrue(
            all(
                "tied for the highest supplied value on Red" in r["matchupContext"]
                for r in rows
            )
        )
        self.assertTrue(
            all("there is no unique leader" in r["matchupContext"] for r in rows)
        )

    def test_zero_is_preserved_without_claiming_no_capability(self):
        entry = self.payload["blue"]["4415"]["historical"]
        entry.setdefault("performance", {})["estimatedAutoPointsPerMatch"] = 0
        self.strategy, _ = verify_strategy_evidence(self.draft, self.payload)
        row = next(r for r in self.build() if r["teamNumber"] == 4415)
        self.assertTrue(
            any(
                m["label"] == "Autonomous output" and m["value"] == 0
                for m in row["keyMetrics"]
            )
        )
        self.assertTrue(
            any(
                "does not establish no autonomous capability" in s
                for s in row["uncertainties"]
            )
        )

    def test_no_mutation_no_network_and_deterministic(self):
        before = deepcopy((self.strategy, self.payload))
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            self.assertEqual(self.build(), self.build())
        self.assertEqual((self.strategy, self.payload), before)

    def test_no_identifiers_or_metric_paths_in_human_structure(self):
        text = json.dumps(self.build())
        for token in (
            "reportUuid",
            "matchIdentity",
            "fieldPath",
            "metricPath",
            "/source/",
            "/derived/",
            "performance.",
            "tendencies.",
        ):
            self.assertNotIn(token, text)

    def test_comparison_keeps_rate_and_quantity_units_separate(self):
        rows = self.build()
        for row in rows:
            for metric in row["keyMetrics"]:
                if metric["label"] == "Scoring rate":
                    self.assertEqual(metric["unit"], "fuel/sec while actively scoring")
                if metric["label"] == "Feeding quantity":
                    self.assertEqual(metric["unit"], "fuel fed/match")
        self.assertTrue(
            all(
                "Historical source coverage and sampling are unknown"
                in " ".join(r["uncertainties"])
                for r in rows
            )
        )

    def test_prompt_covers_local_lead_without_global_strength_and_modest_context(self):
        prompt = " ".join(COMBINED_INSTRUCTIONS.split())
        for rule in (
            "not strong overall or elite capability",
            "Primary Blue scoring concern in this matchup",
            "Describe a modest difference as modest only relative",
            "no calibrated thresholds",
            "Do not invent the opponent",
            "Do not turn best of three opponents into global strength",
        ):
            self.assertIn(rule, prompt)
        self.assertEqual(PROMPT_VERSION, "10.prompt.1")


ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "output/phase6g/qm70-rematch/combined"


@unittest.skipUnless(
    (FOLDER / "combined_strategy.json").exists(), "Local saved QM70 fixture unavailable"
)
class Qm70CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.payload = json.loads((FOLDER / "combined_payload.json").read_text())
        saved = json.loads((FOLDER / "combined_strategy.json").read_text())
        self.strategy, _ = verify_strategy_evidence(saved["strategy"], self.payload)

    def build(self):
        return build_team_strength_summaries(self.strategy, self.payload)

    def team(self, number):
        return next(r for r in self.build() if r["teamNumber"] == number)

    def test_local_blue_lead_does_not_imply_global_scoring_strength(self):
        row = self.team(7447)
        self.assertIn("highest supplied value on Blue", row["matchupContext"])
        self.assertIn("3020 at 4", row["matchupContext"])
        self.assertIn("9.6 for 4414", row["matchupContext"])
        self.assertNotIn("strong scorer", json.dumps(row).lower())
        self.assertNotIn("elite", json.dumps(row).lower())

    def test_smaller_local_difference_is_explained_with_exact_gaps_not_a_threshold(
        self,
    ):
        text = self.team(7447)["matchupContext"]
        self.assertIn("lead on Blue is 0.83", text)
        self.assertIn("gap to 4414 is 4.77", text)
        self.assertIn("lead within Blue is smaller than that cross-alliance gap", text)
        self.assertNotIn("%", text)

    def test_all_opponents_receive_capability_context_including_feeding(self):
        rows = [r for r in self.build() if r["alliance"] == "blue"]
        self.assertEqual({r["teamNumber"] for r in rows}, {6885, 3020, 7447})
        self.assertIn("17.64", self.team(6885)["matchupContext"])
        self.assertIn(
            "highest supplied value on Blue", self.team(6885)["matchupContext"]
        )
        self.assertIn("48.28", self.team(6885)["matchupContext"])
        self.assertIn("4 fuel/sec", self.team(3020)["strengthSummary"])

    def test_exact_cited_disagreement_qualifies_recommendation(self):
        row = self.team(2658)
        self.assertIn("conditional", row["whyItMatters"])
        self.assertIn("conditional", row["tacticalResponse"])
        self.assertTrue(
            any(
                "Material disagreement in the cited evidence" in u
                for u in row["uncertainties"]
            )
        )
        self.assertTrue(any("Scouts disagree" in u for u in row["uncertainties"]))

    def test_unrelated_event_disagreement_is_not_mislabeled_as_material(self):
        row = self.team(4414)
        self.assertTrue(any("Scouts disagree" in u for u in row["uncertainties"]))
        self.assertFalse(
            any(
                "Material disagreement in the cited evidence" in u
                for u in row["uncertainties"]
            )
        )

    def test_total_fuel_output_keeps_scoring_and_feeding_meaning(self):
        row = self.team(3309)
        self.assertIn("including scoring and feeding", row["strengthSummary"])
        output = next(m for m in row["keyMetrics"] if m["label"] == "Total fuel output")
        self.assertEqual(output["value"], 50.75)
        self.assertIn("scoring + feeding", output["unit"])

    def test_no_saved_strategy_or_audit_rewrites(self):
        paths = [
            FOLDER / "combined_strategy.json",
            FOLDER / "combined_strategy_report.txt",
            FOLDER / "combined_evidence_verification.json",
            FOLDER / "competition_strategy.json",
        ]
        before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        self.build()
        self.assertEqual(
            before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        )
