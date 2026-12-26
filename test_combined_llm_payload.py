"""Six-team package, optional tokenizer and explicit budgets; no service calls."""

from copy import deepcopy
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import ModuleType

from combined_llm_payload import build_combined_package
from current_event_strategy import source_hash
from measure_strategy_payload import (
    measure_payload,
    measure_sections,
    load_tokenizer,
    PayloadBudgetError,
    main,
)
from test_phase5 import fixture_payload
from test_current_event_llm_payload import event_fixture


def package_fixture():
    return build_combined_package(
        fixture_payload()[1], {"7447": event_fixture()}, "2026caoec"
    )


class CombinedPayloadTests(unittest.TestCase):
    def test_six_teams_and_separate_roles(self):
        h = fixture_payload()[1]
        package = package_fixture()
        p = package["payload"]
        for a in ("red", "blue"):
            self.assertEqual(list(p[a]), list(h[a]))
            for key, team in p[a].items():
                self.assertEqual(team["teamNumber"], h[a][key]["teamNumber"])
                self.assertEqual(
                    team["historical"]["performance"], h[a][key]["performance"]
                )
        self.assertTrue(
            p["evidenceRoles"]["currentEvent"]["mayOverlapHistoricalAggregate"]
        )
        self.assertNotIn("auditManifest", p)
        self.assertEqual(package["auditManifest"]["payloadSha256"], source_hash(p))

    def test_wrong_alliance_sizes_duplicate_and_key_mismatch(self):
        for change in ("size", "duplicate", "key"):
            with self.subTest(change=change):
                h = fixture_payload()[1]
                if change == "size":
                    h["red"].pop("7447")
                elif change == "duplicate":
                    h["blue"]["7447"] = h["red"]["7447"]
                    h["blue"].pop("4123")
                else:
                    h["red"]["7447"]["teamNumber"] = 99
                with self.assertRaises(ValueError):
                    build_combined_package(h, {}, "event")

    def test_all_missing_event_states(self):
        h = fixture_payload()[1]
        p = build_combined_package(h, {"7447": None}, "2026caoec")["payload"]
        self.assertEqual(p["red"]["7447"]["currentEvent"], {"state": "unavailable"})
        self.assertEqual(p["red"]["9408"]["currentEvent"], {"state": "notRequested"})

    def test_event_mismatch_never_relabels_or_supplies_data(self):
        p = build_combined_package(
            fixture_payload()[1], {"7447": event_fixture()}, "2026cabl"
        )["payload"]
        self.assertEqual(
            p["red"]["7447"]["currentEvent"],
            {"state": "eventMismatch", "providedTournamentKey": "2026caoec"},
        )

    def test_partial_playoffs_remain_visible(self):
        event = package_fixture()["payload"]["red"]["7447"]["currentEvent"]
        self.assertEqual(event["state"], "partial")
        self.assertIsNone(event["data"]["matches"][-1]["matchIdentity"])

    def test_successful_empty_event_is_available_not_unavailable(self):
        from current_event_strategy import build_current_event_strategy

        raw = {
            "teamNumber": 7447,
            "tournamentKey": "2026caoec",
            "matches": [],
            "complete": True,
        }
        p = build_combined_package(
            fixture_payload()[1],
            {"7447": build_current_event_strategy(raw)},
            "2026caoec",
        )
        self.assertEqual(
            p["payload"]["red"]["7447"]["currentEvent"]["state"], "available"
        )

    def test_wrong_team_unknown_team_and_context_conflict_rejected(self):
        h = fixture_payload()[1]
        event = event_fixture()
        for events in ({"9999": event}, {"9408": event}):
            with self.assertRaises(ValueError):
                build_combined_package(h, events, "2026caoec")
        h["matchContext"]["tournamentKey"] = "other"
        with self.assertRaises(ValueError):
            build_combined_package(h, {}, "2026caoec")

    def test_no_mutation_deterministic_and_no_network(self):
        h, e = fixture_payload()[1], {"7447": event_fixture()}
        before = deepcopy((h, e))
        with patch(
            "socket.socket.connect", side_effect=AssertionError("Network forbidden")
        ):
            self.assertEqual(
                build_combined_package(h, e, "2026caoec"),
                build_combined_package(h, e, "2026caoec"),
            )
        self.assertEqual((h, e), before)

    def test_size_limit_fails_without_truncation(self):
        event = event_fixture()
        before = deepcopy(event)
        with self.assertRaises(PayloadBudgetError) as caught:
            build_combined_package(
                fixture_payload()[1], {"7447": event}, "2026caoec", max_bytes=1
            )
        self.assertGreater(caught.exception.measured["bytes"], 1)
        self.assertEqual(before, event)

    def test_token_budget_without_tokenizer_fails_explicitly(self):
        with self.assertRaises(PayloadBudgetError):
            build_combined_package(
                fixture_payload()[1], {}, "2026caoec", max_tokens=100
            )


class MeasurementTests(unittest.TestCase):
    def test_sorted_minified_utf8_bytes(self):
        self.assertEqual(
            measure_payload({"b": 1, "a": "é"}), measure_payload({"a": "é", "b": 1})
        )
        self.assertEqual(
            measure_payload({"a": "é"})["bytes"], len('{"a":"é"}'.encode())
        )
        self.assertIsNone(measure_payload({})["tokens"])
        self.assertEqual(
            set(measure_sections({"red": {}, "blue": {}})), {"red", "blue"}
        )

    def test_optional_tokenizer_missing(self):
        with patch(
            "measure_strategy_payload.importlib.import_module", side_effect=ImportError
        ):
            tokenizer, issue = load_tokenizer("o200k_base")
        self.assertIsNone(tokenizer)
        self.assertIn("unavailable", issue)

    def test_no_encoding_does_not_import(self):
        with patch("measure_strategy_payload.importlib.import_module") as imp:
            self.assertIsNone(load_tokenizer()[0])
            imp.assert_not_called()

    def test_uncached_vocabulary_never_downloads(self):
        fake = ModuleType("tiktoken")
        loader = ModuleType("tiktoken.load")

        def network_forbidden(*args, **kwargs):
            self.fail("Vocabulary download attempted")

        loader.read_file = network_forbidden
        fake.load = loader
        fake.get_encoding = lambda name: loader.read_file(
            "https://example.invalid/vocabulary"
        )
        with patch.dict("sys.modules", {"tiktoken": fake, "tiktoken.load": loader}):
            tokenizer, issue = load_tokenizer("o200k_base")
        self.assertIsNone(tokenizer)
        self.assertIn("no download", issue)

    def test_injected_tokenizer_and_budget(self):
        class Counter:
            name = "synthetic-test-counter"

            def encode(self, text, **kwargs):
                return list(text)

        measured = measure_payload({"x": 0}, Counter())
        self.assertEqual(measured["tokens"], 7)
        self.assertEqual(measured["tokenStatus"], "APPROXIMATE")
        with self.assertRaises(PayloadBudgetError):
            build_combined_package(
                fixture_payload()[1], {}, "event", max_tokens=1, tokenizer=Counter()
            )

    def test_cli_only_prints_sizes_not_scouting(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "sample.json"
            path.write_text(json.dumps({"privateNote": "DO_NOT_PRINT_THIS"}))
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(path)])
            self.assertNotIn("DO_NOT_PRINT_THIS", output.getvalue())
            self.assertIn('"tokenStatus": "unavailable"', output.getvalue())


if __name__ == "__main__":
    unittest.main()
