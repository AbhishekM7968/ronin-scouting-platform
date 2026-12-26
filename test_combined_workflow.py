"""Phase 6E uses mocks or an in-memory SDK transport exclusively."""

from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock

import httpx2
from openai import OpenAI

import main
from combined_ai_workflow import run_combined_phase, load_event_files
from combined_strategy_llm import (
    prepare_combined_request,
    generate_combined_strategy,
    preflight_issues,
)
from combined_strategy_schema import structured_format
from current_event_strategy import canonical_json
from strategy_llm import StrategyLLMError
from test_phase5 import fixture_payload
from test_current_event_llm_payload import event_fixture
from test_combined_strategy import combined_fixture


class FakeTokenizer:
    """Synthetic counter tests budget plumbing; not a model-token estimate."""

    name = "synthetic-test-counter"

    def encode(self, text, **kwargs):
        return list(text)


def preflight(**kwargs):
    return prepare_combined_request(
        fixture_payload()[1], {"7447": event_fixture()}, "2026caoec", **kwargs
    )


class PreflightTests(unittest.TestCase):
    def test_exact_components_without_tokenizer_or_client(self):
        with patch(
            "combined_strategy_llm.OpenAI", side_effect=AssertionError("No client")
        ):
            p = preflight()
        self.assertEqual(
            p["request"]["input"][1]["content"], canonical_json(p["package"]["payload"])
        )
        self.assertEqual(p["request"]["text"]["format"], structured_format())
        self.assertIsNone(p["measurements"]["estimatedInput"]["tokens"])
        self.assertGreater(p["measurements"]["estimatedInput"]["bytes"], 0)
        self.assertEqual(p["blockers"], [])

    def test_optional_counter_and_determinism(self):
        a = preflight(tokenizer=FakeTokenizer())
        self.assertEqual(a, preflight(tokenizer=FakeTokenizer()))
        self.assertEqual(a["measurements"]["tokenStatus"], "APPROXIMATE")
        self.assertGreater(a["measurements"]["estimatedInput"]["tokens"], 0)

    def test_budget_blocker_retains_every_report(self):
        p = preflight(
            tokenizer=FakeTokenizer(), max_input_tokens=1, max_request_bytes=1
        )
        self.assertEqual(len(p["blockers"]), 2)
        event = p["package"]["payload"]["red"]["7447"]["currentEvent"]["data"]
        self.assertEqual(
            [len(m["observations"]) for m in event["matches"]], [2, 1, 0, 0]
        )

    def test_token_budget_unavailable_is_blocker(self):
        self.assertTrue(preflight(max_input_tokens=100)["blockers"])

    def test_duplicate_ids_block_even_stale_flags(self):
        p = preflight()["package"]["payload"]
        view = p["red"]["7447"]["currentEvent"]["data"]
        view["matches"].append(deepcopy(view["matches"][0]))
        self.assertTrue(preflight_issues(p))

    def test_field_status_and_eligibility_flags_checked(self):
        for field, value in (("referenceEligible", False), ("fieldStatus", {})):
            p = preflight()["package"]["payload"]
            p["red"]["7447"]["currentEvent"]["data"]["matches"][0]["observations"][0][
                field
            ] = value
            self.assertTrue(preflight_issues(p))

    def test_mismatch_is_explicit_and_not_supplied_as_event_data(self):
        p = prepare_combined_request(
            fixture_payload()[1], {"7447": event_fixture()}, "2026cabl"
        )
        event = p["package"]["payload"]["red"]["7447"]["currentEvent"]
        self.assertEqual(event["state"], "eventMismatch")
        self.assertNotIn("data", event)

    def test_unavailable_and_not_requested_keep_historical(self):
        p = prepare_combined_request(fixture_payload()[1], {"7447": None}, "2026caoec")[
            "package"
        ]["payload"]
        self.assertEqual(p["red"]["7447"]["currentEvent"]["state"], "unavailable")
        self.assertEqual(p["red"]["9408"]["currentEvent"]["state"], "notRequested")
        self.assertIn("performance", p["red"]["7447"]["historical"])


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.prepared = preflight(tokenizer=FakeTokenizer(), max_input_tokens=1000000)

    def test_no_consent_no_client(self):
        with patch("combined_strategy_llm.OpenAI") as client:
            with self.assertRaises(StrategyLLMError):
                generate_combined_strategy(self.prepared)
            client.assert_not_called()

    def test_tampering_rejected_before_client(self):
        for target in ("request", "payload"):
            p = deepcopy(self.prepared)
            if target == "request":
                p["request"]["model"] = "changed"
            else:
                p["package"]["payload"]["matchContext"]["event"] = "changed"
            with patch("combined_strategy_llm.OpenAI") as client:
                with self.assertRaises(StrategyLLMError):
                    generate_combined_strategy(p, consent=True)
                client.assert_not_called()

    def test_missing_key_or_budget_never_calls(self):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": ""}),
            patch("combined_strategy_llm.OpenAI") as client,
        ):
            with self.assertRaises(StrategyLLMError):
                generate_combined_strategy(self.prepared, consent=True)
            with self.assertRaises(StrategyLLMError):
                generate_combined_strategy(preflight(), consent=True)
            client.assert_not_called()

    def run_transport(self, *, text=None, status="completed", refusal=False):
        recorded = []

        def handler(request):
            recorded.append(json.loads(request.content))
            content = (
                [{"type": "refusal", "refusal": "Synthetic refusal"}]
                if refusal
                else [
                    {
                        "type": "output_text",
                        "text": text
                        if text is not None
                        else json.dumps(combined_fixture()),
                        "annotations": [],
                    }
                ]
            )
            return httpx2.Response(
                200,
                json={
                    "id": "offline",
                    "object": "response",
                    "created_at": 1,
                    "model": "gpt-5.6-terra",
                    "status": status,
                    "service_tier": "default",
                    "output": [
                        {
                            "id": "offline-message",
                            "type": "message",
                            "role": "assistant",
                            "status": "completed",
                            "content": content,
                        }
                    ],
                    "usage": {
                        "input_tokens": 10,
                        "output_tokens": 10,
                        "total_tokens": 20,
                    },
                },
            )

        def factory(**kwargs):
            self.assertEqual(kwargs["max_retries"], 0)
            return OpenAI(
                **kwargs,
                http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
            )

        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-key"}),
            patch("combined_strategy_llm.OpenAI", side_effect=factory),
            patch(
                "socket.socket.connect", side_effect=AssertionError("No real network")
            ),
        ):
            result = generate_combined_strategy(self.prepared, consent=True)
        return result, recorded

    def test_real_sdk_serializes_exact_preflight_without_network(self):
        (strategy, usage), recorded = self.run_transport()
        self.assertEqual(recorded, [self.prepared["request"]])
        self.assertEqual(strategy, combined_fixture())
        self.assertEqual(usage["requestSha256"], self.prepared["requestSha256"])

    def test_refusal_incomplete_and_bad_json(self):
        for kwargs in (
            {"refusal": True},
            {"status": "incomplete"},
            {"text": "{}"},
            {"text": "not json"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(StrategyLLMError):
                self.run_transport(**kwargs)

    def test_invalid_alliance_assignment_fails(self):
        draft = combined_fixture()
        draft["robotAssignments"][0]["teamNumber"] = 9999
        with self.assertRaises(StrategyLLMError):
            self.run_transport(text=json.dumps(draft))

    def test_api_failure_is_safe_and_not_retried(self):
        from openai import APIConnectionError

        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.responses.create.side_effect = APIConnectionError(
            request=httpx2.Request("POST", "https://example.invalid")
        )
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-key"}),
            patch("combined_strategy_llm.OpenAI", return_value=client),
        ):
            with self.assertRaisesRegex(StrategyLLMError, "No retry"):
                generate_combined_strategy(self.prepared, consent=True)
        client.responses.create.assert_called_once()


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def run_workflow(self, **kwargs):
        with redirect_stdout(io.StringIO()):
            return run_combined_phase(
                fixture_payload()[1],
                {"7447": event_fixture()},
                "2026caoec",
                self.directory,
                **kwargs,
            )

    def test_default_dry_run_saves_exact_components_no_consent_or_call(self):
        with (
            patch("combined_ai_workflow.generate_combined_strategy") as generate,
            patch("builtins.input") as ask,
        ):
            self.assertEqual(self.run_workflow(), 0)
            generate.assert_not_called()
            ask.assert_not_called()
        p = json.loads((self.directory / "combined_preflight.json").read_text())
        self.assertEqual(
            json.loads((self.directory / "combined_request.json").read_text()),
            p["request"],
        )
        self.assertEqual(
            json.loads((self.directory / "combined_payload.json").read_text()),
            p["package"]["payload"],
        )

    def test_oversize_saves_preflight_and_stops(self):
        with (
            patch("combined_ai_workflow.generate_combined_strategy") as generate,
            patch("builtins.input") as ask,
        ):
            self.assertEqual(self.run_workflow(dry_run=False, max_request_bytes=1), 2)
            generate.assert_not_called()
            ask.assert_not_called()
        self.assertTrue((self.directory / "combined_preflight.json").exists())

    def test_generate_without_budget_stops_before_consent(self):
        with patch("builtins.input") as ask:
            self.assertEqual(self.run_workflow(dry_run=False), 2)
            ask.assert_not_called()

    def test_only_y_authorizes_combined_execution(self):
        for answer in ("", "n", "yes", "y"):
            with (
                self.subTest(answer=answer),
                patch(
                    "combined_ai_workflow.load_tokenizer",
                    return_value=(FakeTokenizer(), None),
                ),
                patch("builtins.input", return_value=answer),
                patch(
                    "combined_ai_workflow.generate_combined_strategy",
                    return_value=(combined_fixture(), {}),
                ) as generate,
            ):
                self.assertEqual(
                    self.run_workflow(dry_run=False, max_input_tokens=1000000), 0
                )
                self.assertEqual(generate.call_count, int(answer == "y"))
                if answer == "y":
                    self.assertTrue(generate.call_args.kwargs["consent"])

    def test_cancelled_consent_never_calls(self):
        with (
            patch(
                "combined_ai_workflow.load_tokenizer",
                return_value=(FakeTokenizer(), None),
            ),
            patch("builtins.input", side_effect=EOFError),
            patch("combined_ai_workflow.generate_combined_strategy") as generate,
        ):
            self.assertEqual(
                self.run_workflow(dry_run=False, max_input_tokens=1000000), 0
            )
        generate.assert_not_called()

    def test_verification_failure_saved_without_second_request(self):
        draft = combined_fixture()
        draft["endgamePlan"]["evidence"][0]["metricPath"] = "performance.missing"
        with (
            patch(
                "combined_ai_workflow.load_tokenizer",
                return_value=(FakeTokenizer(), None),
            ),
            patch("builtins.input", return_value="y"),
            patch(
                "combined_ai_workflow.generate_combined_strategy",
                return_value=(draft, {}),
            ) as generate,
        ):
            self.assertEqual(
                self.run_workflow(dry_run=False, max_input_tokens=1000000), 0
            )
            generate.assert_called_once()
        report = (self.directory / "combined_strategy_report.txt").read_text()
        self.assertIn("FINAL PHASE: Withheld", report)
        self.assertNotIn("EARLY TELEOP: Withheld", report)

    def test_failure_does_not_overwrite_previous_strategy(self):
        target = self.directory / "combined_strategy_report.txt"
        target.write_text("previous")
        with (
            patch(
                "combined_ai_workflow.load_tokenizer",
                return_value=(FakeTokenizer(), None),
            ),
            patch("builtins.input", return_value="y"),
            patch(
                "combined_ai_workflow.generate_combined_strategy",
                side_effect=StrategyLLMError("safe error"),
            ),
        ):
            self.assertEqual(
                self.run_workflow(dry_run=False, max_input_tokens=1000000), 1
            )
        self.assertEqual(target.read_text(), "previous")

    def test_cli_default_dispatch_unchanged(self):
        with patch("main.main", return_value=0) as old:
            self.assertEqual(main.cli([]), 0)
            old.assert_called_once_with()

    def test_cli_combined_never_fetches_lovat(self):
        path = self.directory / "historical.json"
        path.write_text(json.dumps(fixture_payload()[1]))
        with (
            patch("main.OUTPUT_DIR", self.directory),
            patch("main.load_dotenv"),
            patch("main.LovatClient", side_effect=AssertionError("No Lovat")),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(
                main.cli(
                    [
                        "--mode",
                        "combined",
                        "--historical-input",
                        str(path),
                        "--tournament",
                        "2026caoec",
                    ]
                ),
                0,
            )

    def test_combined_flags_never_fall_through_to_historical(self):
        with (
            patch("main.main") as old,
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            main.cli(["--dry-run"])
        old.assert_not_called()

    def test_duplicate_event_file_mapping_rejected(self):
        with self.assertRaises(ValueError):
            load_event_files(["7447=unavailable", "7447=unavailable"])


if __name__ == "__main__":
    unittest.main()
