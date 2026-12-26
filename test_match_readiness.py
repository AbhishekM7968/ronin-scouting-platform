from copy import deepcopy
from unittest import TestCase
from test_combined_llm_payload import package_fixture
from match_readiness import assess_readiness


class ReadinessTests(TestCase):
    def prepared(self):
        return {"package": package_fixture()}

    def test_fixture_partial_and_zeros_are_not_negative_capability(self):
        result = assess_readiness(self.prepared())
        self.assertEqual(result["status"], "PARTIAL DATA")
        self.assertFalse(result["blockPaid"])
        self.assertIn("not proof", result["freshnessNote"])

    def test_no_sources_blocks_without_inventing_capability(self):
        p = self.prepared()
        for a in ("red", "blue"):
            for team in p["package"]["payload"][a].values():
                team["historical"] = {"performance": {"scoring": 0}}
                team["currentEvent"] = {"state": "notRequested"}
        result = assess_readiness(p)
        self.assertEqual(result["status"], "INSUFFICIENT EVIDENCE")
        self.assertTrue(result["blockPaid"])
        self.assertEqual(result["teamsWithUsableEvidence"], 0)

    def test_access_failures_distinct_and_no_errors_exposed(self):
        p = self.prepared()
        for a in ("red", "blue"):
            for team in p["package"]["payload"][a].values():
                team["historical"] = {"error": "private-error-not-for-UI"}
                team["currentEvent"] = {"state": "unavailable"}
        result = assess_readiness(p)
        self.assertEqual(result["status"], "SOURCE ACCESS ERROR")
        self.assertNotIn("private-error", str(result))

    def test_bad_lineup_blocks_and_does_not_mutate_data(self):
        p = self.prepared()
        p["package"]["payload"]["red"].pop("7447")
        before = deepcopy(p)
        result = assess_readiness(p)
        self.assertTrue(result["blockPaid"])
        self.assertEqual(p, before)

    def test_empty_metric_containers_and_zero_reports_do_not_count(self):
        p = self.prepared()
        for team in p["package"]["payload"]["red"].values():
            team["historical"] = {"performance": {}}
        r = assess_readiness(p)
        self.assertTrue(
            any("No historical" in msg for row in r["teams"] for msg in row["messages"])
        )
