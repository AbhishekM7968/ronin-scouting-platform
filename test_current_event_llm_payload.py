"""Synthetic offline Variant 1 preservation checks."""

from copy import deepcopy
import unittest

from current_event_strategy import build_current_event_strategy, canonical_json
from current_event_llm_payload import (
    build_current_event_llm_payload,
    current_event_manifest,
    reconstruct_comparisons,
)
from test_current_event_strategy import fixture


def event_fixture():
    return build_current_event_strategy(fixture(), 7447)


class CurrentEventPayloadTests(unittest.TestCase):
    def setUp(self):
        self.original = event_fixture()
        self.view = build_current_event_llm_payload(self.original)

    def test_all_matches_and_reports_preserved(self):
        self.assertEqual(len(self.view["matches"]), 4)
        self.assertEqual(
            [len(m["observations"]) for m in self.view["matches"]], [2, 1, 0, 0]
        )
        self.assertEqual(self.view["coverage"], self.original["coverage"])

    def test_every_comparison_reconstructs(self):
        for old, new in zip(self.original["matches"], self.view["matches"]):
            self.assertEqual(
                reconstruct_comparisons(self.view, new),
                old["derived"]["metricComparisons"],
            )
            self.assertTrue(
                all(
                    c["status"] == "disagreement"
                    for c in new["derived"]["metricComparisons"].values()
                )
            )

    def test_observations_exactly_equal_no_variant5(self):
        for old, new in zip(self.original["matches"], self.view["matches"]):
            self.assertEqual(old["observations"], new["observations"])
            self.assertEqual(old["matchNotes"], new["matchNotes"])
        report = self.view["matches"][0]["observations"][0]
        self.assertIn(
            "start", report["derived"]["timelineSummary"]["scoringWindows"][0]
        )
        self.assertEqual(report["source"]["headerNotes"], "Header note")
        self.assertEqual(report["source"]["metrics"]["note"], "Metric note")
        self.assertNotIn("textAliases", report["source"])

    def test_no_mutation_and_determinism(self):
        before = canonical_json(self.original)
        self.assertEqual(self.view, build_current_event_llm_payload(self.original))
        self.view["matches"][0]["observations"][0]["source"]["metrics"][
            "totalPoints"
        ] = 100
        self.assertEqual(before, canonical_json(self.original))

    def test_audit_sidecar_hashes(self):
        manifest = current_event_manifest(self.original, self.view)
        self.assertNotIn("audit", self.view)
        self.assertNotIn("compaction", self.view)
        self.assertEqual(len(manifest["phase6cSha256"]), 64)
        self.assertEqual(
            manifest["rawAuditSha256"], self.original["audit"]["sourceSha256"]
        )

    def test_unknown_versions_rejected(self):
        self.original["schemaVersion"] = "future"
        with self.assertRaises(ValueError):
            build_current_event_llm_payload(self.original)
        self.view["comparisonRepresentation"]["rulesVersion"] = "future"
        with self.assertRaises(ValueError):
            reconstruct_comparisons(self.view, self.view["matches"][0])

    def test_tampered_comparisons_rejected(self):
        self.original["matches"][0]["derived"]["metricComparisons"]["totalPoints"][
            "min"
        ] = 999
        with self.assertRaises(ValueError):
            build_current_event_llm_payload(self.original)
        self.view["matches"][0]["derived"]["metricComparisons"]["totalPoints"][
            "min"
        ] = 999
        with self.assertRaises(ValueError):
            reconstruct_comparisons(self.view, self.view["matches"][0])

    def test_missing_null_zero_and_unknown_metrics_preserved(self):
        raw = fixture()
        a, b = raw["matches"][0]["reports"]
        a["metrics"]["totalPoints"] = 0
        a["metrics"]["accuracy"] = None
        del b["metrics"]["totalPoints"]
        original = build_current_event_strategy(raw)
        view = build_current_event_llm_payload(original)
        reports = view["matches"][0]["observations"]
        self.assertEqual(reports[0]["source"]["metrics"]["totalPoints"], 0)
        self.assertIsNone(reports[0]["source"]["metrics"]["accuracy"])
        self.assertNotIn("totalPoints", reports[1]["source"]["metrics"])
        self.assertEqual(reports[0]["source"]["metrics"]["futureMetric"], {"value": 7})

    def test_malformed_match_placeholder_retained(self):
        raw = fixture()
        raw["matches"].append(None)
        view = build_current_event_llm_payload(build_current_event_strategy(raw))
        self.assertEqual(len(view["matches"]), 5)
        self.assertIsNone(view["matches"][-1]["matchIdentity"])
        self.assertTrue(view["matches"][-1]["errors"])


if __name__ == "__main__":
    unittest.main()
