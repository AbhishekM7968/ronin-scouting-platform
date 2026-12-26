"""Scope-specific evidence regression checks; synthetic observations only."""

from copy import deepcopy
import unittest

from pydantic import ValidationError
from combined_evidence_schema import EVIDENCE_ADAPTER
from combined_evidence_verifier import resolve_evidence, verify_strategy_evidence
from evidence_verifier import has_evidence_issues
from test_combined_llm_payload import package_fixture


def report_ref(path="/source/metrics/totalPoints"):
    return {
        "source": "currentEventReport",
        "teamNumber": 7447,
        "tournamentKey": "2026caoec",
        "matchIdentity": "2026caoec_qm6_1",
        "reportUuid": "example-report-1",
        "fieldPath": path,
        "whyRelevant": "Observed match evidence.",
    }


def derived_ref(leaf="min"):
    ref = report_ref("/derived/metricComparisons/totalPoints/" + leaf)
    del ref["reportUuid"]
    ref["source"] = "currentEventMatchDerived"
    return ref


class CombinedEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.payload = package_fixture()["payload"]
        self.view = self.payload["red"]["7447"]["currentEvent"]["data"]
        self.match = self.view["matches"][0]
        self.obs = self.match["observations"][0]

    def resolve(self, ref):
        return resolve_evidence(ref, self.payload)

    def test_historical_compatible_path(self):
        result = self.resolve(
            {
                "source": "historical",
                "teamNumber": 7447,
                "metricPath": "performance.scoring.fuelPerSecond",
                "whyRelevant": "Baseline.",
            }
        )
        self.assertEqual(
            (result["status"], result["value"], result["alliance"]),
            ("verified", 2, "red"),
        )

    def test_strict_variants_and_extra_fields(self):
        for ref in (report_ref(), derived_ref()):
            EVIDENCE_ADAPTER.validate_python(ref)
        cases = []
        r = report_ref()
        del r["reportUuid"]
        cases.append(r)
        r = derived_ref()
        r["reportUuid"] = None
        cases.append(r)
        r = report_ref()
        r["extra"] = True
        cases.append(r)
        r = report_ref()
        r["teamNumber"] = True
        cases.append(r)
        r = report_ref()
        r["source"] = "currentEventEventDerived"
        cases.append(r)
        r = report_ref()
        r["reportUuid"] = None
        cases.append(r)
        for ref in cases:
            with self.subTest(ref=ref), self.assertRaises(ValidationError):
                EVIDENCE_ADAPTER.validate_python(ref)

    def test_report_scalar_and_provenance(self):
        result = self.resolve(report_ref())
        self.assertEqual((result["status"], result["value"]), ("verified", 35))
        self.assertEqual(result["whyRelevant"], "Observed match evidence.")

    def test_wrong_identifiers(self):
        for key, wrong in (
            ("teamNumber", 9999),
            ("tournamentKey", "2026cabl"),
            ("matchIdentity", "wrong"),
            ("reportUuid", "wrong"),
        ):
            r = report_ref()
            r[key] = wrong
            with self.subTest(key=key):
                self.assertEqual(self.resolve(r)["status"], "invalid")

    def test_duplicate_matches_fail(self):
        self.view["matches"].append(deepcopy(self.match))
        self.assertEqual(self.resolve(report_ref())["status"], "invalid")
        self.assertEqual(self.resolve(derived_ref())["status"], "invalid")

    def test_duplicate_reports_across_matches_fail(self):
        self.view["matches"][1]["observations"].append(deepcopy(self.obs))
        self.assertEqual(self.resolve(report_ref())["status"], "invalid")
        self.assertEqual(self.resolve(derived_ref())["status"], "invalid")

    def test_ineligible_report_fails(self):
        self.obs["referenceEligible"] = False
        self.assertEqual(self.resolve(report_ref())["status"], "invalid")

    def test_missing_null_zero_invalid_are_distinct(self):
        metrics = self.obs["source"]["metrics"]
        for value, expected in (
            (0, "verified"),
            (None, "unavailable"),
            (True, "invalid"),
            ("35", "invalid"),
        ):
            metrics["totalPoints"] = value
            self.assertEqual(self.resolve(report_ref())["status"], expected)
        del metrics["totalPoints"]
        self.assertEqual(self.resolve(report_ref())["status"], "missing")

    def test_null_metrics_container_is_unavailable(self):
        self.obs["source"]["metrics"] = None
        self.assertEqual(self.resolve(report_ref())["status"], "unavailable")

    def test_containers_and_namespace_crossing_rejected(self):
        for path in (
            "/source/metrics",
            "/source/metrics/robotRoles",
            "/derived/timelineSummary/rowCount",
            "/sourceIndex",
        ):
            self.assertEqual(self.resolve(report_ref(path))["status"], "invalid")
        r = derived_ref()
        r["fieldPath"] = "/source/metrics/totalPoints"
        self.assertEqual(self.resolve(r)["status"], "invalid")

    def test_escaped_keys(self):
        self.obs["source"]["metrics"]["a/b~c"] = 7
        self.assertEqual(
            self.resolve(report_ref("/source/metrics/a~1b~0c"))["value"], 7
        )
        self.assertEqual(
            self.resolve(report_ref("/source/metrics/a~2b"))["status"], "invalid"
        )

    def test_permitted_array_elements_only(self):
        self.assertEqual(
            self.resolve(report_ref("/source/metrics/robotRoles/0"))["value"], 0
        )
        self.assertEqual(
            self.resolve(report_ref("/source/metrics/autoPath/positions/0/event"))[
                "value"
            ],
            2,
        )
        for path in ("/source/metrics/robotRoles/01", "/source/metrics/robotRoles/-1"):
            self.assertEqual(self.resolve(report_ref(path))["status"], "invalid")
        self.obs["source"]["metrics"]["unknownArray"] = [7]
        self.assertEqual(
            self.resolve(report_ref("/source/metrics/unknownArray/0"))["status"],
            "invalid",
        )
        self.assertEqual(
            self.resolve(report_ref("/source/metrics/robotRoles/99"))["status"],
            "missing",
        )

    def test_notes_break_and_timestamp_are_exact_source_facts(self):
        for path, expected in (
            ("/source/headerNotes", "Header note"),
            ("/source/headerBreakDescription", "Disconnected during this match."),
            ("/source/metrics/accuracy", 5),
        ):
            self.assertEqual(self.resolve(report_ref(path))["value"], expected)
        self.assertEqual(
            self.resolve(report_ref("/timestamps/headerStartTime"))["status"],
            "verified",
        )

    def test_derived_range_requires_two_scalars(self):
        self.assertEqual(self.resolve(derived_ref("min"))["value"], 31)
        self.assertEqual(self.resolve(derived_ref("max"))["value"], 35)
        self.assertEqual(self.resolve(derived_ref("status"))["value"], "disagreement")
        self.assertEqual(
            self.resolve(derived_ref("availableObservationCount"))["value"], 2
        )
        r = derived_ref()
        r["fieldPath"] = "/derived/metricComparisons/totalPoints"
        self.assertEqual(self.resolve(r)["status"], "invalid")

    def test_single_observation_status_reconstructed(self):
        r = derived_ref("status")
        r["matchIdentity"] = "2026caoec_qm7_1"
        self.assertNotIn(
            "totalPoints", self.view["matches"][1]["derived"]["metricComparisons"]
        )
        out = self.resolve(r)
        self.assertEqual(out["value"], "singleObservation")
        self.assertTrue(out["reconstructed"])

    def test_subjective_rating_range_not_created(self):
        r = derived_ref()
        r["fieldPath"] = "/derived/metricComparisons/accuracy/min"
        self.assertEqual(self.resolve(r)["status"], "unavailable")

    def test_tampered_sparse_value_and_version_fail(self):
        self.match["derived"]["metricComparisons"]["totalPoints"]["min"] = 100
        self.assertEqual(self.resolve(derived_ref())["status"], "invalid")
        self.assertEqual(self.resolve(report_ref())["status"], "verified")
        self.view["comparisonRepresentation"]["rulesVersion"] = "future"
        self.assertEqual(self.resolve(report_ref())["status"], "invalid")

    def test_missing_model_fields_and_historical_extra_identifiers(self):
        ref = {
            "source": "historical",
            "teamNumber": 7447,
            "metricPath": "performance.x",
            "whyRelevant": "Example",
            "reportUuid": "forbidden",
        }
        self.assertEqual(self.resolve(ref)["status"], "invalid")
        self.assertEqual(self.resolve({})["status"], "invalid")

    def test_derived_agreement_and_no_values_reconstruction(self):
        r = derived_ref("status")
        r["fieldPath"] = "/derived/metricComparisons/accuracy/status"
        self.assertEqual(self.resolve(r)["value"], "agreementAmongAvailable")
        r["matchIdentity"] = "2026caoec_qm8_1"
        self.assertEqual(self.resolve(r)["value"], "noComparableValues")

    def test_derived_timelines_and_event_summaries_disallowed(self):
        for path in (
            "/derived/timelineSummary/rowCount",
            "/derivedEventSummary/totalPoints/matchesWithValue",
        ):
            r = derived_ref()
            r["fieldPath"] = path
            self.assertEqual(self.resolve(r)["status"], "invalid")

    def test_unavailable_state_not_empty_evidence(self):
        self.payload["red"]["7447"]["currentEvent"] = {"state": "unavailable"}
        self.assertEqual(self.resolve(report_ref())["status"], "unavailable")

    def test_section_scoped_failure_does_not_poison_other_sections(self):
        bad = report_ref()
        bad["reportUuid"] = "wrong"
        draft = {
            "teleopPlan": {"evidence": [report_ref()]},
            "endgamePlan": {"evidence": [bad]},
        }
        before = deepcopy(draft)
        annotated, warnings = verify_strategy_evidence(draft, self.payload)
        self.assertFalse(has_evidence_issues(annotated["teleopPlan"]))
        self.assertTrue(has_evidence_issues(annotated["endgamePlan"]))
        self.assertTrue(warnings)
        self.assertEqual(draft, before)


if __name__ == "__main__":
    unittest.main()
