"""Synthetic Phase 6B fixtures; no live services or credentials."""

import unittest
from unittest.mock import patch
import os
from current_event_client import CurrentEventClient
from current_event_data import decode_timeline


class CurrentEventTests(unittest.TestCase):
    @patch.dict(os.environ, {"LOVAT_TOKEN": "fake-token"})
    @patch("current_event_client.CurrentEventClient._get_json")
    def test_exact_read_endpoints(self, get):
        client = CurrentEventClient()
        client.get_event_schedule("2026caoec")
        client.get_team_notes(7447)
        client.get_scout_reports("2026caoec_qm6_1")
        client.get_report_metrics("example-report-1")
        client.get_report_timeline("example-report-1")
        self.assertEqual(
            [call.args[0] for call in get.call_args_list],
            [
                "/v1/manager/matches/2026caoec",
                "/v1/analysis/notes/team/7447",
                "/v1/analysis/scoutreports/match/2026caoec_qm6_1",
                "/v1/analysis/metrics/scoutreport/example-report-1",
                "/v1/analysis/timeline/scoutreport/example-report-1",
            ],
        )

    @patch.dict(os.environ, {"LOVAT_TOKEN": "fake-token"})
    @patch("current_event_client.CurrentEventClient._get_json")
    def test_identifiers_cannot_add_routes_or_queries(self, get):
        client = CurrentEventClient()
        for value in ("", "../x", "foo?x=1", "a/b", None):
            for method in (
                client.get_event_schedule,
                client.get_scout_reports,
                client.get_report_metrics,
                client.get_report_timeline,
            ):
                with self.assertRaises(ValueError):
                    method(value)
        get.assert_not_called()

    def test_timeline_codes_quantity_and_raw(self):
        raw = [[0, 2, 2], [6.367, 1, 2, 10], [49.006, 12, 5], [0, 11, 8, 0]]
        decoded = decode_timeline(raw)
        self.assertEqual(decoded[0]["event"], "startMatch")
        self.assertEqual(decoded[0]["location"], "hub")
        self.assertFalse(decoded[0]["quantityPresent"])
        self.assertEqual(decoded[1]["quantity"], 10)
        self.assertEqual(decoded[2]["event"], "startFeeding")
        self.assertEqual(decoded[2]["location"], "neutralZone")
        self.assertEqual(decoded[3]["quantity"], 0)
        self.assertEqual([item["raw"] for item in decoded], raw)

    def test_unknown_and_malformed_timeline_retained(self):
        raw = [[3, 99, -1], [1], None, [0, True, 2], [1, 0, 2, 3, "extra"]]
        self.assertEqual([item["raw"] for item in decode_timeline(raw)], raw)
        self.assertTrue(all(item["warnings"] for item in decode_timeline(raw)))
        self.assertEqual(decode_timeline([]), [])


from copy import deepcopy
from unittest.mock import Mock
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout
import io
import json
from current_event_data import (
    fetch_current_event,
    team_match_identity,
    separate_team_evidence,
)
from fetch_current_event import save_event, main
from lovat_client import LovatAPIError
from data_safety import DataSafetyError


def schedule_match(number=6, kind=0):
    return {
        "matchNumber": number,
        "matchType": kind,
        "finished": True,
        "scouted": True,
        **{
            f"team{i + 1}": {"number": team, "scouters": [], "externalReports": 99}
            for i, team in enumerate([1001, 7447, 1003, 1004, 1005, 1006])
        },
    }


def fixture_client():
    client = Mock()
    client.get_event_schedule.return_value = [schedule_match()]
    client.get_scout_reports.return_value = [
        {
            "uuid": "example-report-1",
            "scouterUuid": "example-scouter-1",
            "notes": "",
            "startTime": "2026-04-03T18:44:30.271Z",
            "robotBrokeDescription": "Disconnected.",
            "scouter": {"name": "Example One", "sourceTeamNumber": 7447},
            "canModify": True,
        },
        {
            "uuid": "example-report-2",
            "scouterUuid": "example-scouter-2",
            "robotBrokeDescription": None,
            "scouter": {"name": "Example Two", "sourceTeamNumber": 5137},
            "canModify": False,
        },
    ]
    client.get_report_metrics.side_effect = [
        {
            "totalPoints": 35,
            "climbStartTime": 0,
            "timeStamp": "2026-04-03T18:44:30.271Z",
            "autoPath": {
                "positions": [{"time": 0, "event": 2, "location": 2, "quantity": 0}]
            },
        },
        {"totalPoints": 40, "robotBrokeDescription": None},
    ]
    client.get_report_timeline.return_value = [[0, 2, 2], [6.367, 1, 2, 10]]
    client.get_team_notes.return_value = []
    return client


class IngestionTests(unittest.TestCase):
    def test_all_six_position_identities_and_known_qm6(self):
        for position in range(6):
            self.assertEqual(
                team_match_identity("2026caoec", schedule_match(), position),
                f"2026caoec_qm6_{position}",
            )
            client = fixture_client()
            team = schedule_match()[f"team{position + 1}"]["number"]
            event = fetch_current_event(client, "2026caoec", team)
            self.assertEqual(event["matches"][0]["position"], position)
            client.get_scout_reports.assert_called_once_with(
                f"2026caoec_qm6_{position}"
            )
        self.assertEqual(
            team_match_identity("2026caoec", schedule_match(), 1), "2026caoec_qm6_1"
        )

    def test_reports_count_source_metadata_and_disagreements_preserved(self):
        client = fixture_client()
        original = deepcopy(client.get_scout_reports.return_value)
        event = fetch_current_event(client, "2026caoec", 7447)
        match = event["matches"][0]
        self.assertTrue(event["complete"])
        self.assertEqual(match["externalReports"], 99)
        self.assertEqual(match["reportCount"], 2)
        self.assertEqual([r["headerRaw"] for r in match["reports"]], original)
        self.assertEqual(
            [r["metrics"]["totalPoints"] for r in match["reports"]], [35, 40]
        )
        self.assertEqual(
            [r["headerRaw"]["scouter"]["sourceTeamNumber"] for r in match["reports"]],
            [7447, 5137],
        )
        self.assertNotIn("notes", match["reports"][1]["headerRaw"])
        self.assertIsNone(match["reports"][1]["headerRaw"]["robotBrokeDescription"])
        self.assertEqual(match["reports"][0]["metrics"]["climbStartTime"], 0)
        self.assertIn("timeStamp", match["reports"][0]["metrics"])
        self.assertEqual(client.get_scout_reports.return_value, original)
        client.get_team_notes.assert_not_called()

    def test_exact_event_match_and_position_notes_filter(self):
        client = fixture_client()
        good = {
            "match": "2026caoec_qm6_1",
            "notes": "Example note",
            "robotBrokeDescription": None,
        }
        client.get_team_notes.return_value = [
            good,
            {"match": "2026cabl_qm6_1"},
            {"match": "2026caoec_qm6_0"},
            {"match": "2026caoec_qm60_1"},
            {"tournamentName": "CA District Orange County Event"},
            {"match": None},
        ]
        event = fetch_current_event(client, "2026caoec", 7447, include_notes=True)
        self.assertEqual(event["matches"][0]["notes"], [good])

    def test_empty_reports_are_zero_without_detail_requests(self):
        client = fixture_client()
        client.get_scout_reports.return_value = []
        event = fetch_current_event(client, "2026cabl", 7447)
        self.assertEqual(event["matches"][0]["reportCount"], 0)
        self.assertTrue(event["complete"])
        client.get_report_metrics.assert_not_called()
        client.get_report_timeline.assert_not_called()

    def test_empty_schedule_and_team_not_present(self):
        client = fixture_client()
        client.get_event_schedule.return_value = []
        self.assertEqual(fetch_current_event(client, "2026cabl", 7447)["matches"], [])
        client = fixture_client()
        self.assertEqual(fetch_current_event(client, "2026caoec", 9999)["matches"], [])
        client.get_scout_reports.assert_not_called()

    def test_unverified_match_types_never_generate_guessed_request(self):
        for kind in (2, 99, None, True, "qm"):
            client = fixture_client()
            client.get_event_schedule.return_value = [schedule_match(kind=kind)]
            event = fetch_current_event(client, "2026caoec", 7447)
            self.assertFalse(event["complete"])
            self.assertIsNone(event["matches"][0]["matchIdentity"])
            self.assertIsNone(event["matches"][0]["reportCount"])
            client.get_scout_reports.assert_not_called()

    def test_failed_headers_unknown_count_and_next_match_continues(self):
        client = fixture_client()
        client.get_event_schedule.return_value = [schedule_match(), schedule_match(12)]
        client.get_scout_reports.side_effect = [LovatAPIError("private-token"), []]
        event = fetch_current_event(client, "2026caoec", 7447)
        self.assertIsNone(event["matches"][0]["reportCount"])
        self.assertEqual(event["matches"][1]["reportCount"], 0)
        self.assertNotIn("private-token", json.dumps(event))

    def test_failed_metrics_preserves_timeline_and_second_report(self):
        client = fixture_client()
        client.get_report_metrics.side_effect = [
            LovatAPIError("private"),
            {"totalPoints": 0},
        ]
        event = fetch_current_event(client, "2026caoec", 7447)
        first, second = event["matches"][0]["reports"]
        self.assertIsNone(first["metrics"])
        self.assertEqual(first["timelineRaw"], [[0, 2, 2], [6.367, 1, 2, 10]])
        self.assertEqual(second["metrics"], {"totalPoints": 0})
        self.assertFalse(event["complete"])

    def test_bad_uuid_retains_count_and_header_without_request(self):
        client = fixture_client()
        client.get_scout_reports.return_value = [{"uuid": "../x"}, {}]
        event = fetch_current_event(client, "2026caoec", 7447)
        self.assertEqual(event["matches"][0]["reportCount"], 2)
        client.get_report_metrics.assert_not_called()

    def test_no_timeline_and_zero_metrics_preserved(self):
        client = fixture_client()
        client.get_report_timeline.return_value = []
        client.get_report_metrics.side_effect = None
        client.get_report_metrics.return_value = {"totalPoints": 0, "climbStartTime": 0}
        event = fetch_current_event(client, "2026cabl", 7447)
        self.assertEqual(event["matches"][0]["reports"][0]["timelineDecoded"], [])
        self.assertEqual(
            event["matches"][0]["reports"][0]["metrics"]["climbStartTime"], 0
        )

    def test_unexpected_shapes_and_schedule_failure(self):
        client = fixture_client()
        client.get_event_schedule.return_value = {}
        self.assertFalse(fetch_current_event(client, "2026caoec", 7447)["complete"])
        client.get_event_schedule.side_effect = LovatAPIError("private")
        self.assertIsNone(fetch_current_event(client, "2026caoec", 7447)["scheduleRaw"])
        client = fixture_client()
        client.get_scout_reports.return_value = {"unexpected": []}
        self.assertIsNone(
            fetch_current_event(client, "2026caoec", 7447)["matches"][0]["reportCount"]
        )
        client = fixture_client()
        client.get_report_timeline.return_value = {"unexpected": []}
        event = fetch_current_event(client, "2026caoec", 7447)
        self.assertFalse(event["complete"])
        self.assertEqual(
            event["matches"][0]["reports"][0]["timelineRaw"], {"unexpected": []}
        )

    def test_historical_separation_and_original_payload_unchanged(self):
        from llm_payload import build_llm_payload
        from strategy_data import build_strategy_team_data

        historical = build_strategy_team_data(
            {"teamNumber": 7447, "category": {}, "breakdown": {}}
        )
        before = deepcopy(historical)
        event = fetch_current_event(fixture_client(), "2026caoec", 7447)
        separated = separate_team_evidence(historical, event)
        separated["currentEvent"]["matches"][0]["reports"][0]["metrics"][
            "totalPoints"
        ] = 900
        self.assertEqual(historical, before)
        self.assertEqual(
            event["matches"][0]["reports"][0]["metrics"]["totalPoints"], 35
        )
        # The Phase 5 builder still accepts its original historical structure only.
        match = {"red": {"7447": historical}, "blue": {}}
        self.assertNotIn("currentEvent", json.dumps(build_llm_payload(match)))
        with self.assertRaises(ValueError):
            separate_team_evidence({"teamNumber": 1}, event)

    def test_save_preserves_data_and_rejects_credentials(self):
        event = fetch_current_event(fixture_client(), "2026caoec", 7447)
        with TemporaryDirectory() as folder:
            dest = Path(folder) / "event.json"
            save_event(event, dest)
            self.assertEqual(json.loads(dest.read_text()), event)
            with patch.dict(os.environ, {"LOVAT_TOKEN": "private-token"}):
                with self.assertRaises(DataSafetyError):
                    save_event({"notes": "private-token"}, dest)
            self.assertEqual(json.loads(dest.read_text()), event)

    @patch("fetch_current_event.load_dotenv")
    @patch("fetch_current_event.CurrentEventClient")
    def test_independent_cli_and_partial_exit_code(self, constructor, dotenv):
        constructor.return_value = fixture_client()
        with (
            TemporaryDirectory() as folder,
            patch("fetch_current_event.ROOT", Path(folder)),
        ):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["--tournament", "2026caoec", "--team", "7447"]), 0
                )
                constructor.return_value = fixture_client()
                constructor.return_value.get_event_schedule.return_value = [
                    schedule_match(kind=2)
                ]
                self.assertEqual(
                    main(["--tournament", "2026caoec", "--team", "7447"]), 2
                )
            self.assertTrue(
                (
                    Path(folder) / "output/current_event/2026caoec-team-7447.json"
                ).exists()
            )

    def test_timeline_request_failure_and_notes_failure_retain_other_data(self):
        client = fixture_client()
        client.get_report_timeline.side_effect = LovatAPIError("private")
        client.get_team_notes.side_effect = LovatAPIError("private")
        event = fetch_current_event(client, "2026caoec", 7447, True)
        self.assertFalse(event["complete"])
        self.assertEqual(event["matches"][0]["reportCount"], 2)
        self.assertEqual(
            event["matches"][0]["reports"][0]["metrics"]["totalPoints"], 35
        )
        self.assertIsNone(event["matches"][0]["reports"][0]["timelineRaw"])
        self.assertNotIn("private", json.dumps(event))

    def test_all_verified_enum_labels(self):
        events = [
            "startScoring",
            "stopScoring",
            "startMatch",
            "startCamping",
            "stopCamping",
            "startDefending",
            "stopDefending",
            "intake",
            "outtake",
            "disrupt",
            "cross",
            "climb",
            "startFeeding",
            "stopFeeding",
        ]
        locations = [
            "leftTrench",
            "leftBump",
            "hub",
            "rightTrench",
            "rightBump",
            "neutralZone",
            "depot",
            "outpost",
            "none",
        ]
        self.assertEqual(
            [r["event"] for r in decode_timeline([[0, i, 2] for i in range(14)])],
            events,
        )
        self.assertEqual(
            [r["location"] for r in decode_timeline([[0, 2, i] for i in range(9)])],
            locations,
        )
