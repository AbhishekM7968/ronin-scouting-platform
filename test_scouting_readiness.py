"""Offline collection regression checks; never contact Lovat or OpenAI."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from current_event_client import CurrentEventClient
from current_event_strategy import build_current_event_strategy
from scouting_readiness import usable_report_counts, source_selection
from competition_web_backend import (
    CompetitionBackend,
    CompetitionError,
    coverage,
    preflight_summary,
)
from lovat_client import LovatAPIError
from test_current_event_strategy import fixture
from test_combined_llm_payload import package_fixture


class ContentCountsTests(unittest.TestCase):
    def view(self, metrics, timeline):
        raw = fixture()
        raw["matches"] = raw["matches"][:1]
        raw["matches"][0]["reports"] = raw["matches"][0]["reports"][:1]
        raw["matches"][0]["reportCount"] = 1
        report = raw["matches"][0]["reports"][0]
        report["metrics"] = metrics
        report["timelineRaw"] = timeline
        return build_current_event_strategy(raw)

    def test_empty_containers_do_not_count_as_usable(self):
        counts = usable_report_counts(self.view({}, []))
        self.assertEqual(
            counts,
            dict(
                reportsWithPopulatedMetrics=0,
                reportsWithUsableMetrics=0,
                reportsWithPopulatedTimelines=0,
                matchesWithUsableMetrics=0,
            ),
        )

    def test_zero_is_valid_and_inputs_are_preserved(self):
        view = self.view({"scoringRate": 0}, [[0, 2, 2]])
        before = deepcopy(view)
        counts = usable_report_counts(view)
        self.assertEqual(counts["reportsWithUsableMetrics"], 1)
        self.assertEqual(counts["reportsWithPopulatedTimelines"], 1)
        self.assertEqual(view, before)

    def test_missing_null_boolean_string_and_unknown_only_are_not_usable(self):
        for metrics in (
            None,
            {"scoringRate": None},
            {"scoringRate": True},
            {"scoringRate": "10"},
            {"futureMetric": 10},
            {"robotRoles": []},
        ):
            with self.subTest(metrics=metrics):
                self.assertEqual(
                    usable_report_counts(self.view(metrics, []))[
                        "reportsWithUsableMetrics"
                    ],
                    0,
                )

    def test_known_categorical_and_nested_auto_fields_count(self):
        for metrics in (
            {"climbResult": 0},
            {"robotRoles": [0]},
            {"autoPath": {"autoPoints": 0}},
        ):
            self.assertEqual(
                usable_report_counts(self.view(metrics, []))[
                    "reportsWithUsableMetrics"
                ],
                1,
            )

    def test_empty_report_readiness_is_partial_without_mutating_payload(self):
        package = package_fixture()
        event = package["payload"]["red"]["7447"]["currentEvent"]
        event.update(state="available", data=self.view({}, []))
        before = deepcopy(package)
        prepared = {"package": package}
        self.assertEqual(coverage(prepared)["7447"]["state"], "missing")
        self.assertEqual(package, before)

    def test_preflight_explains_empty_content_and_old_source_metadata(self):
        package = package_fixture()
        package["payload"]["red"]["7447"]["currentEvent"]["data"] = self.view({}, [])
        prepared = {
            "package": package,
            "request": {"model": "gpt-5.6-terra", "max_output_tokens": 8000},
            "measurements": {"estimatedInput": {"tokens": 100, "bytes": 400}},
            "blockers": [],
        }
        warnings = " ".join(preflight_summary(prepared)["warnings"])
        self.assertIn("no usable known metrics", warnings)
        self.assertIn("no populated event timelines", warnings)
        self.assertIn("not recorded", warnings)


class SourceSnapshotTests(unittest.TestCase):
    def test_uses_only_verified_get_route(self):
        client = CurrentEventClient.__new__(CurrentEventClient)
        with patch.object(client, "_get_json", return_value=["2026caoec"]) as call:
            self.assertEqual(source_selection(client)["tournamentKeys"], ["2026caoec"])
            call.assert_called_once_with("/v1/manager/settings/tournamentsource")

    def test_invalid_settings_are_rejected_and_order_is_not_a_change(self):
        client = Mock()
        client.get_tournament_sources.return_value = [
            "2026casan1",
            "2026caoec",
            "2026casan1",
        ]
        self.assertEqual(
            source_selection(client)["tournamentKeys"], ["2026caoec", "2026casan1"]
        )
        for value in (None, {}, "all", [False], ["../secret"]):
            client.get_tournament_sources.return_value = value
            with self.assertRaises(ValueError):
                source_selection(client)

    def prepare(self, directory, settings):
        client = Mock()
        client.get_tournament_sources.side_effect = settings
        backend = CompetitionBackend(directory, client_factory=lambda: client)
        backend.event = "2026caoec"
        backend.selected = {
            "number": 70,
            "red": [1, 2, 3],
            "blue": [4, 5, 6],
            "finished": True,
        }
        prepared = {
            "package": package_fixture(),
            "request": {"model": "gpt-5.6-terra", "max_output_tokens": 8000},
            "requestSha256": "unchanged-request-hash",
            "measurements": {"estimatedInput": {"tokens": 100, "bytes": 400}},
            "blockers": [],
        }

        def dry_run(*args, **kwargs):
            path = Path(args[3])
            path.mkdir(parents=True, exist_ok=True)
            (path / "combined_preflight.json").write_text(json.dumps(prepared))
            return 0

        # Test orchestration without rebuilding or changing strategy behavior.
        patches = [
            patch(
                "competition_web_backend.load_tokenizer",
                return_value=(object(), "test"),
            ),
            patch("competition_web_backend.get_match_analysis", return_value={}),
            patch("competition_web_backend.build_strategy_match_data", return_value={}),
            patch("competition_web_backend.build_llm_payload", return_value={}),
            patch("competition_web_backend.fetch_current_event", return_value={}),
            patch(
                "competition_web_backend.build_current_event_strategy", return_value={}
            ),
            patch("competition_web_backend.save_prepared"),
            patch("competition_web_backend.run_combined_phase", side_effect=dry_run),
            patch(
                "competition_web_backend.generate_combined_strategy",
                side_effect=AssertionError("No paid call"),
            ),
        ]
        from contextlib import ExitStack

        with ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            try:
                backend.prepare("blue", 200000)
            except CompetitionError as error:
                return backend, client, error
        return backend, client, None

    def test_stable_selection_saved_with_request_without_changing_request(self):
        with TemporaryDirectory() as d:
            backend, client, error = self.prepare(
                d, [["2026casan1", "2026caoec"], ["2026caoec", "2026casan1"]]
            )
            self.assertIsNone(error)
            self.assertEqual(client.get_tournament_sources.call_count, 2)
            saved = json.loads((backend.folder / "combined_preflight.json").read_text())
            self.assertTrue(saved["sourceSnapshot"]["unchangedAtBoundaries"])
            self.assertEqual(saved["requestSha256"], "unchanged-request-hash")
            self.assertEqual(
                saved["sourceSnapshot"]["requestSha256"], saved["requestSha256"]
            )
            self.assertIn(
                "reportsWithUsableMetrics",
                saved["collectionReadiness"]["7447"]["counts"],
            )
            self.assertEqual(saved["request"], backend.prepared["request"])
            self.assertTrue((backend.folder / "scouting_sources.json").exists())

    def test_changed_selection_blocks_payment_and_keeps_audit(self):
        with TemporaryDirectory() as d:
            backend, client, error = self.prepare(d, [["2026caoec"], ["2026casan1"]])
            self.assertIn("sources changed", str(error))
            self.assertIsNone(backend.prepared)
            self.assertFalse(
                json.loads((backend.folder / "scouting_sources.json").read_text())[
                    "unchangedAtBoundaries"
                ]
            )

    def test_source_read_failure_before_or_after_retrieval_blocks_payment(self):
        for settings in (
            [LovatAPIError("Unavailable")],
            [["2026caoec"], LovatAPIError("Unavailable")],
        ):
            with TemporaryDirectory() as d:
                backend, client, error = self.prepare(d, settings)
                self.assertIsInstance(error, CompetitionError)
                self.assertIsNone(backend.prepared)

    def test_selected_event_outside_historical_sources_is_explicit(self):
        with TemporaryDirectory() as d:
            backend, client, error = self.prepare(d, [["2026casan1"], ["2026casan1"]])
            self.assertIsNone(error)
            self.assertTrue(
                any(
                    "outside the historical source selection" in w
                    for w in preflight_summary(backend.prepared)["warnings"]
                )
            )


if __name__ == "__main__":
    unittest.main()
