"""Verified playoff collection and plain-language contracts; no paid/live calls."""

import unittest
from unittest.mock import patch
from current_event_data import team_match_identity, fetch_current_event
from current_event_strategy import build_current_event_strategy
from combined_llm_payload import build_combined_package
from combined_evidence_verifier import resolve_evidence
from competition_web_backend import match_choices, coverage
from combined_strategy_prompt import COMBINED_INSTRUCTIONS
from test_current_event import fixture_client, schedule_match
from test_phase5 import fixture_payload


class PlayoffCollectionTests(unittest.TestCase):
    def test_verified_elimination_identities_for_all_six_slots(self):
        for position in range(6):
            self.assertEqual(
                team_match_identity("2026casan1", schedule_match(4, 1), position),
                f"2026casan1_em4_{position}",
            )

    def test_playoff_reports_retrieved_even_when_schedule_flags_are_empty(self):
        client = fixture_client()
        row = schedule_match(4, 1)
        row.update(finished=False, scouted=False)
        row["team2"]["externalReports"] = 0
        client.get_event_schedule.return_value = [row]
        raw = fetch_current_event(client, "2026caoec", 7447)
        client.get_scout_reports.assert_called_once_with("2026caoec_em4_1")
        self.assertTrue(raw["complete"])
        self.assertEqual(raw["matches"][0]["reportCount"], 2)
        self.assertEqual(raw["matches"][0]["reports"][0]["metrics"]["totalPoints"], 35)

    def test_no_playoff_reports_does_not_discard_other_match_evidence(self):
        client = fixture_client()
        client.get_event_schedule.return_value = [
            schedule_match(),
            schedule_match(4, 1),
        ]
        reports = client.get_scout_reports.return_value
        client.get_scout_reports.side_effect = [reports, []]
        raw = fetch_current_event(client, "2026caoec", 7447)
        view = build_current_event_strategy(raw)
        self.assertTrue(raw["complete"])
        self.assertEqual(view["coverage"]["derivedCounts"]["unresolvedMatchEntries"], 0)
        self.assertEqual(
            view["coverage"]["derivedCounts"]["entriesWithConfirmedEmptyReports"], 1
        )
        self.assertEqual(view["coverage"]["derivedCounts"]["retainedReportObjects"], 2)

    def test_playoff_raw_and_match_derived_evidence_verify_separately(self):
        client = fixture_client()
        client.get_event_schedule.return_value = [schedule_match(4, 1)]
        view = build_current_event_strategy(
            fetch_current_event(client, "2026caoec", 7447)
        )
        payload = build_combined_package(
            fixture_payload()[1], {"7447": view}, "2026caoec"
        )["payload"]
        ref = {
            "source": "currentEventReport",
            "teamNumber": 7447,
            "tournamentKey": "2026caoec",
            "matchIdentity": "2026caoec_em4_1",
            "reportUuid": "example-report-1",
            "fieldPath": "/source/metrics/totalPoints",
            "whyRelevant": "Observed in this playoff match.",
        }
        self.assertEqual(resolve_evidence(ref, payload)["status"], "verified")
        del ref["reportUuid"]
        ref["source"] = "currentEventMatchDerived"
        ref["fieldPath"] = "/derived/metricComparisons/totalPoints/status"
        result = resolve_evidence(ref, payload)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["value"], "disagreement")

    def test_picker_distinguishes_qualification_and_elimination_same_number(self):
        choices = match_choices(
            [schedule_match(4), schedule_match(4, 1), schedule_match(4, 99)]
        )
        self.assertEqual([m["label"] for m in choices], ["QM4", "EM4"])
        self.assertNotEqual(choices[0]["id"], choices[1]["id"])

    def test_selected_playoff_screen_uses_em_label_without_network(self):
        from competition_web import CompetitionApp
        from competition_web_backend import CompetitionBackend

        client = fixture_client()
        client.get_event_schedule.return_value = [
            schedule_match(4),
            schedule_match(4, 1),
        ]
        backend = CompetitionBackend("unused", client_factory=lambda: client)
        backend.load("2026casan1")
        backend.select("1")
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            page = CompetitionApp(backend).render().decode()
        self.assertIn("2026casan1 · EM4", page)
        self.assertIn('aria-label="Select EM4"', page)
        self.assertNotIn("Playoffs are not supported", page)

    def test_completely_empty_reports_are_missing_not_bad_performance(self):
        client = fixture_client()
        client.get_scout_reports.return_value = []
        raw = fetch_current_event(client, "2026caoec", 7447)
        package = build_combined_package(
            fixture_payload()[1],
            {"7447": build_current_event_strategy(raw)},
            "2026caoec",
        )
        self.assertEqual(coverage({"package": package})["7447"]["state"], "missing")

    def test_failed_retrieval_is_not_reported_as_confirmed_missing_data(self):
        from lovat_client import LovatAPIError

        client = fixture_client()
        client.get_scout_reports.side_effect = LovatAPIError("Unavailable")
        raw = fetch_current_event(client, "2026caoec", 7447)
        package = build_combined_package(
            fixture_payload()[1],
            {"7447": build_current_event_strategy(raw)},
            "2026caoec",
        )
        self.assertEqual(coverage({"package": package})["7447"]["state"], "unavailable")

    def test_plain_language_rules_preserve_machine_evidence_contracts(self):
        text = " ".join(COMBINED_INSTRUCTIONS.split())
        for phrase in (
            "short, direct sentences",
            "past scouting",
            "not enough scouting to recommend defense",
            "machine-readable references belong in the audit",
            "Stage alone is neither evidence of quality",
            "Missing matches do not invalidate other usable scouting",
            "Never turn missing scouting into zero performance or inability",
        ):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
