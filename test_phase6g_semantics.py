"""Offline prompt contracts and conflicting-report evidence integration.

Prompt assertions test the required instructions, not an LLM's compliance.
Synthetic reports exercise the unchanged source/derivation verifier and renderer.
"""

from copy import deepcopy
import unittest
from unittest.mock import patch

from combined_evidence_verifier import resolve_evidence, verify_strategy_evidence
from combined_llm_payload import build_combined_package
from combined_strategy_llm import prepare_combined_request
from combined_strategy_prompt import COMBINED_INSTRUCTIONS, PROMPT_VERSION
from combined_strategy_report import evidence_lines
from current_event_strategy import build_current_event_strategy
from test_current_event_strategy import fixture
from test_phase5 import fixture_payload


def conflicting_event():
    raw = fixture()
    for report, time, rating in zip(raw["matches"][0]["reports"], (59.24, 0), (4, 2)):
        report["metrics"].update(contactDefenseTime=time, defenseEffectiveness=rating)
    return build_current_event_strategy(raw)


def reference(source, metric, leaf=None, report_uuid="example-report-1"):
    ref = {
        "source": source,
        "teamNumber": 7447,
        "tournamentKey": "2026caoec",
        "matchIdentity": "2026caoec_qm6_1",
        "whyRelevant": "Conflicting observations limit the assignment.",
    }
    if source == "currentEventReport":
        ref.update(reportUuid=report_uuid, fieldPath="/source/metrics/" + metric)
    else:
        ref["fieldPath"] = "/derived/metricComparisons/" + metric + "/" + leaf
    return ref


class SemanticPromptTests(unittest.TestCase):
    def setUp(self):
        self.prompt = " ".join(COMBINED_INSTRUCTIONS.split())

    def test_material_disagreement_requires_local_acknowledgement(self):
        self.assertIn(
            "Before materially relying on a current-event metric", self.prompt
        )
        self.assertIn(
            "explicitly acknowledge the conflicting observations in the relevant section",
            self.prompt,
        )
        self.assertIn(
            "A generic risks/uncertainty disclaimer elsewhere is NOT sufficient",
            self.prompt,
        )
        self.assertIn("keep the assignment conditional", self.prompt)

    def test_conflicting_report_requires_separate_derived_citation(self):
        self.assertIn(
            "MUST be accompanied in the same section/assignment by currentEventMatchDerived",
            self.prompt,
        )
        self.assertIn("that metric's /status", self.prompt)
        self.assertIn("separate /min and /max leaves", self.prompt)
        self.assertIn("Never imply scout consensus", self.prompt)
        self.assertIn(
            "Carry material uncertainty into any dependent quick-plan", self.prompt
        )

    def test_total_fuel_is_never_labeled_scoring_only(self):
        self.assertIn(
            "totalFuelOutputted and totalFuelOutputtedPerMatch mean total fuel output including BOTH scoring and feeding",
            self.prompt,
        )
        self.assertIn(
            'Never label either as pure "scoring output", fuel scored, or scoring-only production',
            self.prompt,
        )
        self.assertIn(
            "including in whyRelevant, assignments and quick plans", self.prompt
        )

    def test_rates_and_feeding_quantity_keep_distinct_labels(self):
        for rule in (
            "scoringRate is a scoring-specific rate",
            "feedingRate is a feeding-specific rate",
            "totalBallsFed is a feeding quantity",
            "totalBallsFedPerMatch is historical feeding quantity per match",
            "Do not interchange scoring and feeding labels",
        ):
            self.assertIn(rule, self.prompt)

    def test_ratings_and_unknown_raw_units_are_not_reinterpreted(self):
        self.assertIn(
            "driverAbility, defenseEffectiveness and raw accuracy remain subjective Lovat scout ratings",
            self.prompt,
        )
        self.assertIn("Do not infer rate denominators, units, conversions", self.prompt)
        self.assertIn(
            "Subjective rating disagreements have a /status but no performance min/max range",
            self.prompt,
        )

    def test_new_guardrails_reach_exact_offline_request(self):
        with patch(
            "socket.socket.connect", side_effect=AssertionError("Network forbidden")
        ):
            prepared = prepare_combined_request(
                fixture_payload()[1], {"7447": conflicting_event()}, "2026caoec"
            )
        self.assertEqual(prepared["promptVersion"], "10.prompt.1")
        self.assertEqual(PROMPT_VERSION, prepared["promptVersion"])
        self.assertEqual(
            prepared["request"]["input"][0]["content"][0]["text"], COMBINED_INSTRUCTIONS
        )
        self.assertEqual(prepared["blockers"], [])


class ConflictingEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.payload = build_combined_package(
            fixture_payload()[1], {"7447": conflicting_event()}, "2026caoec"
        )["payload"]

    def test_both_conflicting_raw_reports_still_verify(self):
        for metric, values in (
            ("contactDefenseTime", (59.24, 0)),
            ("defenseEffectiveness", (4, 2)),
        ):
            for uuid, expected in zip(("example-report-1", "example-report-2"), values):
                with self.subTest(metric=metric, report=uuid):
                    out = resolve_evidence(
                        reference("currentEventReport", metric, report_uuid=uuid),
                        self.payload,
                    )
                    self.assertEqual(
                        (out["status"], out["value"]), ("verified", expected)
                    )
                    self.assertNotIn("reconstructed", out)

    def test_match_derived_defense_disagreement_and_range_verify(self):
        for leaf, expected in (
            ("status", "disagreement"),
            ("min", 0),
            ("max", 59.24),
            ("availableObservationCount", 2),
        ):
            out = resolve_evidence(
                reference("currentEventMatchDerived", "contactDefenseTime", leaf),
                self.payload,
            )
            self.assertEqual((out["status"], out["value"]), ("verified", expected))
            self.assertTrue(out["reconstructed"])
            self.assertEqual(
                out["contributingReportUuids"], ["example-report-1", "example-report-2"]
            )
            self.assertNotIn("reportUuid", out)

    def test_rating_conflict_has_status_without_invented_range(self):
        out = resolve_evidence(
            reference("currentEventMatchDerived", "defenseEffectiveness", "status"),
            self.payload,
        )
        self.assertEqual((out["status"], out["value"]), ("verified", "disagreement"))
        for leaf in ("min", "max"):
            out = resolve_evidence(
                reference("currentEventMatchDerived", "defenseEffectiveness", leaf),
                self.payload,
            )
            self.assertEqual(out["status"], "unavailable")

    def test_acknowledged_assignment_preserves_raw_and_derived_evidence(self):
        reason = "Scouts disagree on defensive activity and effectiveness in this match; consider selective defense only after confirmation."
        draft = {
            "assignment": {
                "teamNumber": 7447,
                "reason": reason,
                "evidence": [
                    reference("currentEventReport", "contactDefenseTime"),
                    reference(
                        "currentEventMatchDerived", "contactDefenseTime", "status"
                    ),
                    reference("currentEventMatchDerived", "contactDefenseTime", "min"),
                    reference("currentEventMatchDerived", "contactDefenseTime", "max"),
                    reference("currentEventReport", "defenseEffectiveness"),
                    reference(
                        "currentEventMatchDerived", "defenseEffectiveness", "status"
                    ),
                ],
            }
        }
        before = deepcopy(draft)
        annotated, warnings = verify_strategy_evidence(draft, self.payload)
        self.assertEqual(warnings, [])
        self.assertEqual(draft, before)
        self.assertEqual(annotated["assignment"]["reason"], reason)
        rendered = "\n".join(
            evidence_lines(annotated["assignment"]["evidence"], self.payload)
        )
        self.assertIn("(raw report value)", rendered)
        self.assertIn("Python-derived", rendered)
        self.assertIn('"disagreement"', rendered)

    def test_raw_and_derived_namespaces_cannot_be_interchanged(self):
        raw = reference("currentEventReport", "contactDefenseTime")
        derived = reference("currentEventMatchDerived", "contactDefenseTime", "status")
        raw["fieldPath"], derived["fieldPath"] = derived["fieldPath"], raw["fieldPath"]
        for ref in (raw, derived):
            self.assertEqual(resolve_evidence(ref, self.payload)["status"], "invalid")


if __name__ == "__main__":
    unittest.main()
