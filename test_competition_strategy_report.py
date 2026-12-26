"""Synthetic suppression tests plus the ignored, saved Phase 6G QM70 regression."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from competition_strategy_report import (
    build_competition_strategy,
    format_competition_report,
    generate_competition_files,
    short_text,
    WITHHELD,
)


def fixture():
    def node(**fields):
        return dict(
            evidence=[{"status": "verified", "source": "historical", "teamNumber": 1}],
            verificationIssues=[],
            **fields,
        )

    payload = {
        "matchContext": {"ourAlliance": "red", "event": "Synthetic match"},
        "red": {"1": {}, "2": {}, "3": {}},
        "blue": {"4": {}, "5": {}, "6": {}},
    }
    strategy = {
        "autonomousPlan": node(manualChecksRequired=["Confirm paths."]),
        "teleopPlan": node(),
        "endgamePlan": node(),
        "defensivePlan": node(assignments=[]),
        "robotAssignments": [node(teamNumber=t, role="Support") for t in (1, 2, 3)],
        "opponentThreats": [node(teamNumber=4, threat="Primary scorer")],
        "driveTeamQuickPlan": {
            "auto": "Confirmed auto.",
            "earlyTeleop": "Support scoring.",
            "midMatch": "Continue cycles.",
            "finalPhase": "Confirm climb.",
        },
        "risksAndUncertainty": ["UNVERIFIED_GLOBAL_PROSE"],
    }
    return strategy, payload


class CompetitionTests(unittest.TestCase):
    def setUp(self):
        self.s, self.p = fixture()

    def render(self):
        data = build_competition_strategy(self.s, self.p)
        return data, format_competition_report(data)

    def test_quick_plan_first_after_match_header(self):
        _, text = self.render()
        self.assertLess(text.index("DRIVE TEAM QUICK PLAN"), text.index("OUR ROLES"))
        self.assertLess(text.index("OUR ROLES"), text.index("OPPONENT WATCH"))

    def test_endgame_suppression_does_not_hide_early_plan(self):
        self.s["endgamePlan"]["verificationIssues"] = ["Bad evidence"]
        self.s["driveTeamQuickPlan"]["finalPhase"] = "UNSAFE_FINAL"
        data, text = self.render()
        self.assertEqual(data["quickPlan"]["finalPhase"], WITHHELD)
        self.assertEqual(data["quickPlan"]["earlyTeleop"], "Support scoring.")
        self.assertNotIn("UNSAFE_FINAL", text)

    def test_invalid_role_and_dependent_quick_plans_cannot_leak(self):
        self.s["robotAssignments"][0].update(
            role="UNSAFE_ROLE", verificationIssues=["Bad"]
        )
        for k in ("earlyTeleop", "midMatch"):
            self.s["driveTeamQuickPlan"][k] = "UNSAFE_QUICK"
        data, text = self.render()
        self.assertNotIn("UNSAFE", json.dumps(data))
        self.assertNotIn("UNSAFE", text)
        self.assertEqual(data["quickPlan"]["auto"], "Confirmed auto.")

    def test_invalid_threat_and_manual_checks_cannot_leak(self):
        self.s["opponentThreats"][0].update(
            threat="UNSAFE_THREAT", verificationIssues=["Bad"]
        )
        self.s["autonomousPlan"].update(
            manualChecksRequired=["UNSAFE_CHECK"], verificationIssues=["Bad"]
        )
        data, text = self.render()
        self.assertNotIn("UNSAFE", text)
        self.assertEqual(data["opponentWatch"], [])

    def test_unannotated_or_invalid_reference_is_not_trusted(self):
        del self.s["teleopPlan"]["verificationIssues"]
        self.s["endgamePlan"]["evidence"][0]["status"] = "invalid"
        data, _ = self.render()
        self.assertEqual(data["quickPlan"]["midMatch"], WITHHELD)
        self.assertEqual(data["quickPlan"]["finalPhase"], WITHHELD)

    def test_disagreement_remains_compact_without_provenance(self):
        self.s["robotAssignments"][0]["evidence"].append(
            {
                "source": "currentEventMatchDerived",
                "status": "verified",
                "value": "disagreement",
                "teamNumber": 1,
                "fieldPath": "/derived/metricComparisons/x/status",
                "whyRelevant": "LONG_EVIDENCE_EXPLANATION",
                "reportUuid": "PRIVATE_UUID",
            }
        )
        data, text = self.render()
        self.assertIn(
            "Scouts disagree on 1 observations; keep its role conditional.", text
        )
        for secret in (
            "PRIVATE_UUID",
            "LONG_EVIDENCE_EXPLANATION",
            "fieldPath",
            "/derived/",
            "UNVERIFIED_GLOBAL_PROSE",
        ):
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, json.dumps(data))

    def test_disagreement_labels_derive_from_verified_fields_in_stable_order(self):
        evidence = self.s["robotAssignments"][0]["evidence"]
        for metric in (
            "totalDefenseTime",
            "totalPoints",
            "autoPath.autoPoints",
            "contactDefenseTime",
        ):
            evidence.append(
                {
                    "source": "currentEventMatchDerived",
                    "status": "verified",
                    "value": "disagreement",
                    "teamNumber": 1,
                    "fieldPath": "/derived/metricComparisons/" + metric + "/status",
                }
            )
        data, _ = self.render()
        self.assertEqual(
            data["warnings"],
            [
                "Scouts disagree on 1 auto, scoring, and defense; keep its role conditional."
            ],
        )
        evidence.reverse()
        self.assertEqual(self.render()[0]["warnings"], data["warnings"])

    def test_labels_do_not_invent_other_activities_or_leak_suppressed_conflicts(self):
        self.s["robotAssignments"][1]["evidence"].append(
            {
                "source": "currentEventMatchDerived",
                "status": "verified",
                "value": "disagreement",
                "teamNumber": 2,
                "fieldPath": "/derived/metricComparisons/feedingRate/status",
            }
        )
        self.assertEqual(
            self.render()[0]["warnings"],
            ["Scouts disagree on 2 feeding; keep its role conditional."],
        )
        self.s["robotAssignments"][1]["verificationIssues"] = ["Invalid section"]
        self.assertFalse(
            any("Scouts disagree" in w for w in self.render()[0]["warnings"])
        )

    def test_nested_defense_failure_suppresses_quick_plan(self):
        self.s["defensivePlan"]["assignments"] = [{"verificationIssues": ["Bad"]}]
        data, _ = self.render()
        self.assertEqual(data["quickPlan"]["earlyTeleop"], WITHHELD)

    def test_long_or_technical_text_not_truncated_into_new_advice(self):
        for value in (
            "Cycle " * 40 + "unless unsafe.",
            "/source/metrics/foo",
            "2026-04-04T19:02:07Z",
        ):
            self.assertEqual(
                short_text(value, 26), "See detailed report; confirm before acting."
            )

    def test_deterministic_and_inputs_unchanged(self):
        before = deepcopy((self.s, self.p))
        self.assertEqual(self.render(), self.render())
        self.assertEqual((self.s, self.p), before)


LIVE = Path(__file__).resolve().parent / "output/phase6g/qm70-rematch/combined"


@unittest.skipUnless(
    (LIVE / "combined_strategy.json").exists(),
    "Ignored Phase 6G live fixture unavailable",
)
class SavedQM70Tests(unittest.TestCase):
    def test_qm70_output_and_detailed_audit_unchanged(self):
        names = (
            "combined_preflight.json",
            "combined_strategy.json",
            "combined_strategy_report.txt",
        )
        originals = {n: (LIVE / n).read_bytes() for n in names}
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for n, content in originals.items():
                (folder / n).write_bytes(content)
            with patch(
                "socket.socket.connect", side_effect=AssertionError("Network forbidden")
            ):
                data = generate_competition_files(folder)
            self.assertEqual(data["red"], ["2658", "4414", "3309"])
            self.assertEqual(data["blue"], ["6885", "3020", "7447"])
            self.assertIn(
                "Scouts disagree on 2658 auto, scoring, and defense; keep its role conditional.",
                data["warnings"],
            )
            text = (folder / "competition_strategy_report.txt").read_text()
            self.assertLessEqual(len(text.split()), 160)
            for token in (
                "/source/",
                "/derived/",
                "reportUuid",
                "Model rationale:",
                "Source team:",
                "2026-04-04T",
            ):
                self.assertNotIn(token, text)
            for n, content in originals.items():
                self.assertEqual((folder / n).read_bytes(), content)
        for n, content in originals.items():
            self.assertEqual((LIVE / n).read_bytes(), content)

    def test_stale_verification_rejected(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for name in ("combined_preflight.json", "combined_strategy.json"):
                (folder / name).write_bytes((LIVE / name).read_bytes())
            saved = json.loads((folder / "combined_strategy.json").read_text())
            saved["evidenceVerification"]["robotAssignments"][0]["role"] = (
                "Changed draft"
            )
            (folder / "combined_strategy.json").write_text(json.dumps(saved))
            with self.assertRaises(ValueError):
                generate_competition_files(folder)
            self.assertFalse((folder / "competition_strategy.json").exists())
