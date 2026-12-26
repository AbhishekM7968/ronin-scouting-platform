"""Offline Phase 6C tests: fixtures are synthetic, all service access is forbidden."""

from copy import deepcopy
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from current_event_strategy import (
    build_current_event_strategy,
    canonical_json,
    source_hash,
    summarize_timeline,
)
from prepare_current_event import main, save_prepared
from data_safety import DataSafetyError


def report(uuid="example-report-1", points=35, source_team=7447):
    return {
        "uuid": uuid,
        "headerRaw": {
            "uuid": uuid,
            "scouterUuid": "audit-only-scouter-id",
            "scouter": {"name": "Audit Only Name", "sourceTeamNumber": source_team},
            "canModify": True,
            "startTime": "2026-04-03T18:44:30.271Z",
            "notes": "Header note",
            "robotBrokeDescription": "Disconnected during this match.",
        },
        "metrics": {
            "totalPoints": points,
            "accuracy": 5,
            "driverAbility": 3,
            "defenseEffectiveness": 2,
            "climbStartTime": 0,
            "robotRoles": [0, 1],
            "feederType": [],
            "climb": 0,
            "autoClimb": 0,
            "climbResult": 0,
            "timeStamp": "2026-04-03T18:44:31.000Z",
            "note": "Metric note",
            "robotBrokeDescription": None,
            "futureMetric": {"value": 7},
            "autoPath": {
                "autoPoints": 10,
                "positions": [{"time": 0, "event": 2, "location": 2, "quantity": 0}],
            },
        },
        "timelineRaw": [
            [0, 2, 2],
            [3, 0, 2],
            [6, 1, 2, 10],
            [7, 5, 5],
            [9, 6, 5],
            [10, 11, 8],
        ],
        "timelineDecoded": [{"verbose": "unused source duplicate"}],
        "errors": [],
    }


def fixture():
    def match(number, reports, count):
        return {
            "matchIdentity": f"2026caoec_qm{number}_1",
            "matchNumber": number,
            "matchType": 0,
            "position": 1,
            "alliance": "red",
            "scouted": True,
            "finished": True,
            "externalReports": 999,
            "reportCount": count,
            "reports": reports,
            "reportHeadersRaw": [r["headerRaw"] for r in reports],
            "teamScheduleRaw": {"number": 7447},
            "notes": [],
            "errors": [],
        }

    return {
        "teamNumber": 7447,
        "tournamentKey": "2026caoec",
        "complete": False,
        "errors": [],
        "notesRequested": True,
        "scheduleRaw": [{"entireSchedule": "audit-only"}],
        "matches": [
            match(6, [report(), report("example-report-2", 31, 5137)], 2),
            match(7, [report("example-report-3", 20)], 1),
            match(8, [], 0),
            {
                "matchIdentity": None,
                "matchNumber": 3,
                "matchType": 1,
                "position": 3,
                "reportCount": None,
                "reports": [],
                "notes": [],
                "errors": [
                    "Unverified matchType identity mapping; no report request sent."
                ],
            },
        ],
    }


class StrategyTests(unittest.TestCase):
    def test_match_report_counts_and_disagreements(self):
        result = build_current_event_strategy(fixture(), 7447)
        counts = result["coverage"]["derivedCounts"]
        self.assertEqual(counts["scheduleEntriesRetained"], 4)
        self.assertEqual(counts["uniqueIdentifiedMatches"], 3)
        self.assertEqual(counts["matchesWithReports"], 2)
        self.assertEqual(counts["retainedReportObjects"], 3)
        self.assertEqual(counts["entriesWithConfirmedEmptyReports"], 1)
        self.assertEqual(counts["entriesWithUnknownReportCount"], 1)
        self.assertEqual(
            counts["sourceReportObjects"],
            {"ownTeam": 2, "externalSource": 1, "unknownSource": 0},
        )
        comparison = result["matches"][0]["derived"]["metricComparisons"]["totalPoints"]
        self.assertEqual(comparison["status"], "disagreement")
        self.assertEqual((comparison["min"], comparison["max"]), (31, 35))
        self.assertEqual(comparison["observationIndices"], [0, 1])
        self.assertEqual(
            result["derivedEventSummary"]["totalPoints"],
            {"matchesWithValue": 2, "matchesWithDisagreement": 1},
        )
        self.assertNotIn("average", canonical_json(result))

    def test_amendments_all_metrics_identity_and_autopath(self):
        raw = fixture()
        result = build_current_event_strategy(raw)
        observation = result["matches"][0]["observations"][0]
        self.assertEqual(
            observation["source"]["metrics"], raw["matches"][0]["reports"][0]["metrics"]
        )
        self.assertEqual(observation["reportUuid"], "example-report-1")
        self.assertEqual(observation["sourceTeamNumber"], 7447)
        self.assertEqual(
            observation["timestamps"]["headerStartTime"], "2026-04-03T18:44:30.271Z"
        )
        self.assertEqual(
            observation["timestamps"]["metricsTimeStamp"], "2026-04-03T18:44:31.000Z"
        )
        self.assertNotIn("audit-only-scouter-id", canonical_json(result))
        self.assertNotIn("Audit Only Name", canonical_json(result))
        self.assertNotIn("canModify", observation)
        self.assertEqual(
            observation["source"]["metrics"]["autoPath"]["positions"][0]["event"], 2
        )
        self.assertNotIn(
            "eventName", canonical_json(observation["source"]["metrics"]["autoPath"])
        )
        self.assertEqual(
            observation["derived"]["timelineSummary"]["defendingWindows"][0][
                "duration"
            ],
            2,
        )
        self.assertNotIn("contactDefenseWindows", canonical_json(result))

    def test_missing_null_zero_invalid_and_agreement_among_available(self):
        raw = fixture()
        reports = raw["matches"][0]["reports"]
        reports[0]["metrics"]["totalPoints"] = 0
        del reports[1]["metrics"]["totalPoints"]
        reports[0]["metrics"]["accuracy"] = None
        reports[1]["metrics"]["driverAbility"] = True
        out = build_current_event_strategy(raw)["matches"][0]
        self.assertEqual(out["observations"][0]["source"]["metrics"]["totalPoints"], 0)
        self.assertNotIn("totalPoints", out["observations"][1]["source"]["metrics"])
        self.assertIn("totalPoints", out["observations"][1]["fieldStatus"]["missing"])
        self.assertIn("accuracy", out["observations"][0]["fieldStatus"]["null"])
        self.assertIn("driverAbility", out["observations"][1]["fieldStatus"]["invalid"])
        self.assertEqual(
            out["derived"]["metricComparisons"]["totalPoints"]["status"],
            "singleObservation",
        )
        reports.append(report("fourth", 0))
        raw["matches"][0]["reportCount"] = 3
        out = build_current_event_strategy(raw)["matches"][0]["derived"][
            "metricComparisons"
        ]["totalPoints"]
        self.assertEqual(out["status"], "agreementAmongAvailable")
        self.assertEqual(out["unavailableCounts"], {"missing": 1})

    def test_ratings_categories_and_timings_get_no_performance_range(self):
        raw = fixture()
        raw["matches"][0]["reports"][1]["metrics"]["robotRoles"] = [1, 0]
        comparisons = build_current_event_strategy(raw)["matches"][0]["derived"][
            "metricComparisons"
        ]
        for field in [
            "accuracy",
            "defenseEffectiveness",
            "robotRoles",
            "climbStartTime",
            "autoClimb",
        ]:
            self.assertNotIn("min", comparisons[field])
            self.assertNotIn("max", comparisons[field])
        self.assertEqual(comparisons["robotRoles"]["status"], "disagreement")

    def test_break_text_notes_and_errors_remain_scoped(self):
        raw = fixture()
        raw["errors"] = ["Schedule warning"]
        raw["matches"][0]["reports"][1]["errors"] = ["Timeline failed"]
        raw["matches"][0]["reports"][1]["timelineRaw"] = None
        raw["matches"][0]["notes"] = [
            {
                "notes": "Match note",
                "scouterName": "Audit Only Name",
                "sourceTeam": 5137,
            }
        ]
        result = build_current_event_strategy(raw)
        observation = result["matches"][0]["observations"][0]
        self.assertEqual(
            observation["source"]["headerBreakDescription"],
            "Disconnected during this match.",
        )
        self.assertIsNone(observation["source"]["metrics"]["robotBrokeDescription"])
        self.assertEqual(observation["source"]["headerNotes"], "Header note")
        self.assertEqual(observation["source"]["metrics"]["note"], "Metric note")
        self.assertEqual(result["coverage"]["errors"], ["Schedule warning"])
        self.assertFalse(result["coverage"]["sourceComplete"])
        self.assertEqual(result["matches"][-1]["errors"], raw["matches"][-1]["errors"])
        self.assertEqual(
            result["matches"][0]["observations"][1]["errors"], ["Timeline failed"]
        )
        self.assertTrue(result["compaction"]["omittedPaths"])
        self.assertNotIn("Audit Only Name", canonical_json(result))

    def test_unknown_source_not_assumed_from_robot_team(self):
        result = build_current_event_strategy(fixture())
        self.assertEqual(
            result["coverage"]["derivedCounts"]["sourceReportObjects"]["unknownSource"],
            3,
        )
        with self.assertRaises(ValueError):
            build_current_event_strategy(fixture(), True)

    def test_duplicates_are_retained_but_not_reference_eligible(self):
        raw = fixture()
        raw["matches"].append(deepcopy(raw["matches"][0]))
        result = build_current_event_strategy(raw)
        self.assertEqual(
            result["coverage"]["derivedCounts"]["uniqueIdentifiedMatches"], 3
        )
        self.assertEqual(result["coverage"]["derivedCounts"]["uniqueReportUuids"], 3)
        self.assertEqual(
            result["coverage"]["derivedCounts"]["retainedReportObjects"], 5
        )
        self.assertFalse(result["matches"][0]["observations"][0]["referenceEligible"])
        self.assertTrue(result["warnings"])

    def test_deterministic_hash_no_mutation_and_separation(self):
        raw = fixture()
        original = deepcopy(raw)
        a = build_current_event_strategy(raw)
        b = build_current_event_strategy(raw)
        self.assertEqual(a, b)
        self.assertEqual(raw, original)
        self.assertEqual(a["audit"]["sourceSha256"], source_hash(raw))
        self.assertNotIn("historical", a)
        a["matches"][0]["observations"][0]["source"]["metrics"]["totalPoints"] = -1
        self.assertEqual(raw, original)
        raw["matches"][0]["reports"][0]["metrics"]["totalPoints"] += 1
        self.assertNotEqual(source_hash(raw), b["audit"]["sourceSha256"])

    def test_empty_input_and_malformed_entries_are_visible(self):
        raw = fixture()
        raw["matches"] = []
        self.assertEqual(
            build_current_event_strategy(raw)["coverage"]["derivedCounts"][
                "retainedReportObjects"
            ],
            0,
        )
        raw["matches"] = [None]
        result = build_current_event_strategy(raw)
        self.assertEqual(len(result["matches"]), 1)
        self.assertTrue(result["matches"][0]["errors"])

    def test_numerically_equal_int_float_agree_without_changing_source(self):
        raw = fixture()
        raw["matches"][0]["reports"][1]["metrics"]["totalPoints"] = 35.0
        result = build_current_event_strategy(raw)
        self.assertEqual(
            result["matches"][0]["derived"]["metricComparisons"]["totalPoints"][
                "status"
            ],
            "agreementAmongAvailable",
        )
        self.assertIs(
            type(
                result["matches"][0]["observations"][1]["source"]["metrics"][
                    "totalPoints"
                ]
            ),
            float,
        )

    def test_unknown_metadata_omissions_and_invalid_report_are_explicit(self):
        raw = fixture()
        raw["futureRoot"] = 2
        raw["matches"][0]["futureMatch"] = 3
        raw["matches"][0]["reports"][0]["futureReport"] = 4
        raw["matches"][0]["reports"][0]["headerRaw"]["futureHeader"] = 5
        raw["matches"][0]["reports"].append(None)
        result = build_current_event_strategy(raw)
        self.assertEqual(
            result["compaction"]["omittedPaths"],
            [
                "futureRoot",
                "matches[0].futureMatch",
                "matches[0].reports[0].futureReport",
                "matches[0].reports[0].headerRaw.futureHeader",
            ],
        )
        self.assertEqual(len(result["matches"][0]["observations"]), 3)
        self.assertEqual(
            result["coverage"]["derivedCounts"]["retainedReportObjects"], 3
        )
        self.assertTrue(result["warnings"])

    def test_uuid_mismatch_disables_future_reference(self):
        raw = fixture()
        raw["matches"][0]["reports"][0]["headerRaw"]["uuid"] = "different-uuid"
        result = build_current_event_strategy(raw)
        self.assertFalse(result["matches"][0]["observations"][0]["referenceEligible"])
        self.assertTrue(result["matches"][0]["observations"][0]["errors"])

    def test_audit_indices_resolve_source_metrics_and_timeline_rows(self):
        raw = fixture()
        compact = build_current_event_strategy(raw)
        for match in compact["matches"]:
            for observation in match["observations"]:
                source = raw["matches"][match["sourceIndex"]]["reports"][
                    observation["sourceIndex"]
                ]
                self.assertEqual(
                    observation["source"]["metrics"]["totalPoints"],
                    source["metrics"]["totalPoints"],
                )
                for window in observation["derived"]["timelineSummary"][
                    "defendingWindows"
                ]:
                    first, last = [source["timelineRaw"][i] for i in window["rows"]]
                    self.assertEqual((first[1], last[1]), (5, 6))
                    self.assertEqual(window["duration"], last[0] - first[0])


class TimelineTests(unittest.TestCase):
    def test_pairing_locations_quantities_and_climb(self):
        summary = summarize_timeline(report()["timelineRaw"])
        self.assertEqual(
            summary["scoringWindows"],
            [{"rows": [1, 2], "start": 3, "end": 6, "duration": 3}],
        )
        self.assertEqual(summary["climbRows"], [5])
        self.assertEqual(summary["locationsUsed"], [2, 5, 8])
        self.assertEqual(summary["quantityEvents"], [{"row": 2, "value": 10}])
        self.assertEqual(summary["eventCounts"]["startMatch"], 1)

    def test_duplicate_unclosed_or_unmatched_pairs_not_invented(self):
        summary = summarize_timeline(
            [[0, 0, 2], [1, 0, 2], [2, 1, 2], [3, 13, 5], [4, 12, 5]]
        )
        self.assertEqual(summary["scoringWindows"], [])
        self.assertEqual(summary["feedingWindows"], [])
        self.assertGreaterEqual(len(summary["warnings"]), 3)

    def test_bad_times_withhold_all_windows_without_sorting(self):
        for rows in (
            [[0, 0, 2], [2, 1, 2], [1, 11, 8]],
            [[None, 0, 2], [2, 1, 2]],
            [[-1, 0, 2], [2, 1, 2]],
        ):
            summary = summarize_timeline(rows)
            self.assertEqual(summary["scoringWindows"], [])
            self.assertTrue(summary["warnings"])

    def test_malformed_unknown_and_match_boundary_do_not_bridge(self):
        for middle in (None, [1, 99, 2], [1, 2, 2]):
            summary = summarize_timeline([[0, 0, 2], middle, [2, 1, 2]])
            self.assertEqual(summary["scoringWindows"], [])
            self.assertTrue(summary["warnings"])

    def test_zero_quantity_empty_and_missing_timeline(self):
        self.assertEqual(
            summarize_timeline([[0, 2, 2, 0]])["quantityEvents"],
            [{"row": 0, "value": 0}],
        )
        self.assertEqual(summarize_timeline([])["rowCount"], 0)
        self.assertTrue(summarize_timeline([])["available"])
        self.assertIsNone(summarize_timeline(None)["rowCount"])
        self.assertFalse(summarize_timeline(None)["available"])


class OutputTests(unittest.TestCase):
    def test_hashed_audit_preserves_raw_and_refuses_modified_snapshot(self):
        raw = fixture()
        compact = build_current_event_strategy(raw)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            destination = save_prepared(raw, compact, folder)
            audit = folder / "audit" / f"{source_hash(raw)}.json"
            self.assertEqual(json.loads(audit.read_text()), raw)
            self.assertEqual(json.loads(destination.read_text()), compact)
            save_prepared(raw, compact, folder)
            audit.write_text("{}")
            with self.assertRaises(ValueError):
                save_prepared(raw, compact, folder)
            self.assertEqual(audit.read_text(), "{}")

    def test_credentials_refused_before_saving(self):
        raw = fixture()
        raw["secretTest"] = "private-credential"
        compact = build_current_event_strategy(raw)
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, {"LOVAT_TOKEN": "private-credential"}),
        ):
            with self.assertRaises(DataSafetyError):
                save_prepared(raw, compact, Path(directory))
            self.assertEqual(list(Path(directory).iterdir()), [])

    @patch("prepare_current_event.load_dotenv")
    @patch(
        "requests.sessions.Session.request",
        side_effect=AssertionError("Network forbidden"),
    )
    def test_cli_is_offline_and_does_not_replace_raw(self, network, dotenv):
        raw = fixture()
        with (
            TemporaryDirectory() as directory,
            patch("prepare_current_event.ROOT", Path(directory)),
        ):
            source = Path(directory) / "raw.json"
            source.write_text(json.dumps(raw))
            before = source.read_bytes()
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(source), "--scouting-team", "7447"]), 0)
            self.assertEqual(source.read_bytes(), before)
            self.assertTrue(
                (
                    Path(directory)
                    / "output/current_event/2026caoec-team-7447-strategy.json"
                ).exists()
            )
        network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
