"""Phase 6E schema, prompt and rendering tests; no network/model execution."""

from copy import deepcopy
import unittest

from pydantic import ValidationError

from combined_strategy_schema import CombinedMatchStrategy, structured_format
from combined_strategy_prompt import COMBINED_INSTRUCTIONS
from combined_evidence_verifier import verify_strategy_evidence
from combined_strategy_report import format_report, evidence_lines
from test_phase5 import fixture_strategy
from test_combined_llm_payload import package_fixture
from test_combined_evidence_verifier import report_ref, derived_ref


def combined_fixture():
    draft = fixture_strategy()

    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "evidence":
                    for ref in item:
                        ref["source"] = "historical"
                else:
                    visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(draft)
    draft["matchSummary"]["evidence"] += [
        report_ref(),
        derived_ref("min"),
        derived_ref("max"),
    ]
    return draft


class CombinedSchemaTests(unittest.TestCase):
    def test_three_variants_in_same_response(self):
        result = CombinedMatchStrategy.model_validate(combined_fixture())
        self.assertEqual(
            {r.source for r in result.matchSummary.evidence},
            {"historical", "currentEventReport", "currentEventMatchDerived"},
        )

    def test_strict_scope_and_extra_fields(self):
        refs = [
            dict(report_ref(), reportUuid=None),
            dict(derived_ref(), reportUuid="forbidden"),
            dict(report_ref(), extra="forbidden"),
            {
                "source": "historical",
                "teamNumber": 7447,
                "metricPath": "performance.x",
                "whyRelevant": "Test",
                "tournamentKey": "forbidden",
            },
        ]
        for ref in refs:
            draft = combined_fixture()
            draft["matchSummary"]["evidence"] = [ref]
            with self.subTest(ref=ref), self.assertRaises(ValidationError):
                CombinedMatchStrategy.model_validate(draft)

    def test_wire_schema_preserves_required_fields_and_disjoint_scopes(self):
        fmt = structured_format()
        self.assertTrue(fmt["strict"])
        defs = fmt["schema"]["$defs"]
        self.assertIn("reportUuid", defs["CurrentEventReportEvidence"]["required"])
        self.assertNotIn(
            "reportUuid", defs["CurrentEventMatchDerivedEvidence"]["properties"]
        )
        self.assertFalse(
            defs["CurrentEventMatchDerivedEvidence"]["additionalProperties"]
        )
        union = defs["CombinedMatchSummary"]["properties"]["evidence"]["items"]
        self.assertEqual(len(union["anyOf"]), 4)
        self.assertNotIn("oneOf", union)
        self.assertNotIn("discriminator", union)

    def test_old_phase5_schema_remains_usable(self):
        from strategy_schema import MatchStrategy

        MatchStrategy.model_validate(fixture_strategy())
        with self.assertRaises(ValidationError):
            MatchStrategy.model_validate(combined_fixture())

    def test_prompt_roles_overlap_units_and_limits(self):
        for phrase in (
            "NOT statistically independent",
            "NOT multiple performances",
            "not ground truth",
            "Never invent numerical weighting",
            "preferred scout",
            "eventMismatch",
            "defenseEffectiveness",
            "currentEventMatchDerived",
            "reportUuid is forbidden",
            "JSON Pointer",
            "permanent unreliability",
            "no evidence",
            "scalar leaf",
        ):
            self.assertIn(phrase, COMBINED_INSTRUCTIONS)
        self.assertNotIn("60/40", COMBINED_INSTRUCTIONS)


class CombinedReportTests(unittest.TestCase):
    def setUp(self):
        self.payload = package_fixture()["payload"]
        self.draft = combined_fixture()

    def render(self):
        annotated, warnings = verify_strategy_evidence(self.draft, self.payload)
        return format_report(annotated, self.payload, warnings)

    def test_readable_current_provenance_no_uuid_dump(self):
        report = self.render()
        self.assertIn("2026caoec QM6, observation 1", report)
        self.assertIn("Source team: 7447", report)
        self.assertIn("Python-derived", report)
        self.assertIn("2 available observations in this one match", report)
        self.assertNotIn("example-report-1", report)
        self.assertIn("Historical baseline", report)
        self.assertIn("raw report value", report)

    def test_current_values_not_labeled_historical_units(self):
        annotated, _ = verify_strategy_evidence(self.draft, self.payload)
        refs = [
            r
            for r in annotated["matchSummary"]["evidence"]
            if r["source"] != "historical"
        ]
        text = "\n".join(evidence_lines(refs, self.payload))
        self.assertNotIn("points/match", text)
        self.assertNotIn("%", text)

    def test_endgame_failure_preserves_early_plan(self):
        bad = report_ref()
        bad["reportUuid"] = "wrong"
        self.draft["endgamePlan"]["evidence"] = [bad]
        text = self.render()
        self.assertIn("FINAL PHASE: Withheld", text)
        self.assertNotIn("EARLY TELEOP: Withheld", text)
        self.assertNotIn("MID MATCH: Withheld", text)

    def test_teleop_failure_does_not_remove_auto_or_endgame(self):
        self.draft["teleopPlan"]["evidence"] = [report_ref("/source/metrics")]
        text = self.render()
        self.assertIn("EARLY TELEOP: Withheld", text)
        self.assertNotIn("AUTO: Withheld", text)
        self.assertNotIn("FINAL PHASE: Withheld", text)

    def test_failed_role_and_auto_checks_do_not_leak_into_normal_report(self):
        self.draft["robotAssignments"][0]["role"] = "UNSUPPORTED_ROLE"
        self.draft["robotAssignments"][0]["evidence"] = []
        self.draft["autonomousPlan"]["manualChecksRequired"] = ["UNSUPPORTED_CHECK"]
        self.draft["autonomousPlan"]["evidence"] = []
        text = self.render()
        self.assertNotIn("UNSUPPORTED_ROLE", text)
        self.assertNotIn("UNSUPPORTED_CHECK", text)
        self.assertIn("Confirm autonomous routines", text)

    def test_rendering_is_deterministic_and_does_not_mutate(self):
        before = deepcopy((self.draft, self.payload))
        self.assertEqual(self.render(), self.render())
        self.assertEqual((self.draft, self.payload), before)


if __name__ == "__main__":
    unittest.main()
