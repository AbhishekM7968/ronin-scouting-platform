"""Phase 5 tests use synthetic scouting and mocked OpenAI, never paid requests."""

from copy import deepcopy
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import httpx2
from openai import OpenAI, APIConnectionError, RateLimitError
from pydantic import ValidationError

from ai_workflow import run_ai_phase, write_outputs
from data_safety import DataSafetyError, ensure_no_credentials
from evidence_verifier import resolve_evidence, verify_strategy_evidence
from llm_payload import build_llm_payload
from strategy_data import build_strategy_match_data
from strategy_llm import generate_strategy, StrategyLLMError
from strategy_prompt import STRATEGY_INSTRUCTIONS
from strategy_report import format_report, format_usage
from strategy_schema import MatchStrategy, validate_team_assignments


RED = [7447, 9408, 2601]
BLUE = [4123, 4415, 5124]


def fixture_payload():
    raw = {
        alliance: {
            str(team): {
                "teamNumber": team,
                "category": {
                    "totalPoints": 10,
                    "accuracy": 0,
                    "fuelPerSecond": 2,
                    "driverAbility": 3,
                    "totalDefenseTime": 1,
                },
                "breakdown": {
                    "feederType": {
                        "CONTINUOUS": 0.33,
                        "STOP_TO_SHOOT": 0.33,
                        "DUMP": 0.33,
                    },
                    "robotRole": {"SCORING": 0.5, "DEFENDING": 0.5},
                },
            }
            for team in teams
        }
        for alliance, teams in (("red", RED), ("blue", BLUE))
    }
    normalized = build_strategy_match_data(raw)
    return normalized, build_llm_payload(normalized, {"event": "Test event"})


def evidence(team=7447, path="performance.scoring.fuelPerSecond"):
    return {
        "teamNumber": team,
        "metricPath": path,
        "whyRelevant": "Supports a tentative scoring role.",
    }


def fixture_strategy():
    ev = [evidence()]
    return {
        "matchSummary": {
            "ourAllianceSummary": "Historical data suggests complementary roles.",
            "opponentAllianceSummary": "Review opponent scoring.",
            "keyStrategicDynamic": "Coordinate roles.",
            "evidence": deepcopy(ev),
        },
        "robotAssignments": [
            {
                "teamNumber": team,
                "role": "Flexible offense",
                "reason": "Use supplied scoring evidence.",
                "evidence": [evidence(team)],
            }
            for team in RED
        ],
        "autonomousPlan": {
            "plan": "Confirm available routines manually.",
            "manualChecksRequired": ["Confirm paths."],
            "evidence": deepcopy(ev),
        },
        "teleopPlan": {"plan": "Coordinate offense.", "evidence": deepcopy(ev)},
        "opponentThreats": [
            {
                "teamNumber": BLUE[0],
                "threat": "Scoring output",
                "whyItMatters": "Consider disruption.",
                "evidence": [evidence(BLUE[0])],
            }
        ],
        "defensivePlan": {
            "recommendDefense": False,
            "plan": "Prioritize offense provisionally.",
            "assignments": [],
            "evidence": deepcopy(ev),
        },
        "endgamePlan": {
            "plan": "Insufficient scouting evidence for a reliable endgame assignment.",
            "limitations": ["Climb observations unavailable."],
            "evidence": deepcopy(ev),
        },
        "risksAndUncertainty": ["Sample counts unknown."],
        "driveTeamQuickPlan": {
            "auto": "Confirm routines.",
            "earlyTeleop": "Coordinate offense.",
            "midMatch": "Reassess roles.",
            "finalPhase": "Confirm climb capability manually.",
        },
    }


def mock_response(data=None, status="completed", refusal=False):
    usage = Mock()
    usage.model_dump.return_value = {
        "input_tokens": 100,
        "input_tokens_details": {"cached_tokens": 50, "cache_write_tokens": 10},
        "output_tokens": 40,
        "output_tokens_details": {"reasoning_tokens": 12},
        "total_tokens": 140,
    }
    return SimpleNamespace(
        output_parsed=MatchStrategy.model_validate(data or fixture_strategy()),
        output=[SimpleNamespace(content=[SimpleNamespace(type="refusal")])]
        if refusal
        else [],
        status=status,
        usage=usage,
        model="test-model",
        id="test-response",
        service_tier="default",
    )


class PayloadTests(unittest.TestCase):
    def test_python_sources_have_no_developer_specific_absolute_paths(self):
        root = Path(__file__).resolve().parent
        pattern = re.compile(r"/(?:Users|home)/[^/\s]+/|[A-Za-z]:\\Users\\")
        for source in root.glob("*.py"):
            self.assertIsNone(pattern.search(source.read_text()), source.name)

    def test_deployment_environment_overrides_local_dotenv(self):
        from dotenv import load_dotenv

        with TemporaryDirectory() as folder:
            env_file = Path(folder) / ".env"
            env_file.write_text("OPENAI_API_KEY=synthetic-local-secret\n")
            with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-team-secret"}):
                load_dotenv(env_file)
                self.assertEqual(os.environ["OPENAI_API_KEY"], "synthetic-team-secret")

    def test_six_teams_alliances_and_compact_fields(self):
        normalized, payload = fixture_payload()
        self.assertEqual(list(payload["red"]), [str(t) for t in RED])
        self.assertEqual(list(payload["blue"]), [str(t) for t in BLUE])
        team = payload["red"]["7447"]
        self.assertEqual(team["performance"], normalized["red"]["7447"]["performance"])
        self.assertEqual(
            team["tendencies"]["feederTypePercent"],
            {"CONTINUOUS": 33, "STOP_TO_SHOOT": 33, "DUMP": 33},
        )
        self.assertNotIn("primaryTendencies", team)
        self.assertNotIn("interpretationNotes", json.dumps(payload))
        self.assertNotIn('"proportion"', json.dumps(payload))

    def test_raw_and_normalized_are_not_mutated(self):
        normalized, _ = fixture_payload()
        before = deepcopy(normalized)
        payload = build_llm_payload(normalized)
        payload["red"]["7447"]["performance"]["scoring"]["fuelPerSecond"] = 123
        self.assertEqual(normalized, before)

    def test_missing_zero_and_failed_teams(self):
        normalized, _ = fixture_payload()
        normalized["blue"]["5124"] = build_strategy_match_data(
            {"red": {}, "blue": {"5124": {"teamNumber": 5124, "error": "Safe error"}}}
        )["blue"]["5124"]
        payload = build_llm_payload(normalized)
        self.assertEqual(
            payload["red"]["7447"]["performance"]["scoring"][
                "lovatAccuracyEstimatePercent"
            ],
            0,
        )
        self.assertIsNone(
            payload["red"]["7447"]["performance"]["estimatedAutoPointsPerMatch"]
        )
        self.assertEqual(payload["blue"]["5124"]["error"], "Safe error")
        self.assertIsNone(payload["blue"]["5124"]["tendencies"]["feederTypePercent"])

    def test_event_is_configuration_not_api_filter(self):
        normalized, _ = fixture_payload()
        with patch.dict(
            os.environ,
            {"MATCH_EVENT": "Custom match", "MATCH_EVENT_HAS_OCCURRED": "false"},
        ):
            context = build_llm_payload(normalized)["matchContext"]
        self.assertEqual(context["event"], "Custom match")
        self.assertFalse(context["eventHasOccurred"])
        self.assertFalse(context["sourceCoverageKnown"])
        self.assertFalse(context["sampleCountsKnown"])

    def test_credentials_are_not_in_prompt_or_payload(self):
        with patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "synthetic-openai-secret",
                "LOVAT_TOKEN": "synthetic-lovat-secret",
            },
        ):
            _, payload = fixture_payload()
            text = STRATEGY_INSTRUCTIONS + json.dumps(payload)
            self.assertNotIn("synthetic-openai-secret", text)
            self.assertNotIn("synthetic-lovat-secret", text)
            payload["red"]["7447"]["dataWarnings"].append("synthetic-lovat-secret")
            with self.assertRaises(DataSafetyError):
                ensure_no_credentials(payload)


class SchemaEvidenceTests(unittest.TestCase):
    def setUp(self):
        _, self.payload = fixture_payload()
        self.data = fixture_strategy()

    def test_strict_schema_parsing(self):
        parsed = MatchStrategy.model_validate_json(json.dumps(self.data))
        validate_team_assignments(parsed, self.payload)
        self.assertEqual(len(parsed.robotAssignments), 3)
        self.data["robotAssignments"][0]["evidence"][0]["value"] = 999
        with self.assertRaises(ValidationError):
            MatchStrategy.model_validate(self.data)

    def test_alliance_context_can_change_without_color_specific_summary_keys(self):
        self.payload["matchContext"]["ourAlliance"] = "blue"
        for assignment, team in zip(self.data["robotAssignments"], BLUE):
            assignment["teamNumber"] = team
            assignment["evidence"] = [evidence(team)]
        self.data["opponentThreats"][0]["teamNumber"] = RED[0]
        self.data["opponentThreats"][0]["evidence"] = [evidence(RED[0])]
        validate_team_assignments(MatchStrategy.model_validate(self.data), self.payload)
        annotated, warnings = verify_strategy_evidence(self.data, self.payload)
        report = format_report(annotated, self.payload, warnings)
        self.assertIn("OUR ALLIANCE: 4123 / 4415 / 5124", report)
        self.assertIn("OPPONENT ALLIANCE: 7447 / 9408 / 2601", report)

    def test_exactly_three_friendly_teams_and_no_duplicates(self):
        for teams in ([7447, 9408], [7447, 9408, 4123], [7447, 7447, 2601]):
            self.data = fixture_strategy()
            self.data["robotAssignments"] = [
                {
                    "teamNumber": team,
                    "role": "Support",
                    "reason": "Reason",
                    "evidence": [],
                }
                for team in teams
            ]
            with self.assertRaises((ValueError, ValidationError)):
                validate_team_assignments(
                    MatchStrategy.model_validate(self.data), self.payload
                )

    def test_opponent_threat_must_be_blue(self):
        self.data["opponentThreats"][0]["teamNumber"] = 7447
        with self.assertRaises(ValueError):
            validate_team_assignments(
                MatchStrategy.model_validate(self.data), self.payload
            )

    def test_defense_membership_and_consistency(self):
        defense = self.data["defensivePlan"]
        defense["recommendDefense"] = True
        with self.assertRaises(ValueError):
            validate_team_assignments(
                MatchStrategy.model_validate(self.data), self.payload
            )
        defense["assignments"] = [
            {
                "defenderTeamNumber": BLUE[0],
                "targetTeamNumber": RED[0],
                "reason": "Reason",
                "evidence": [],
            }
        ]
        with self.assertRaises(ValueError):
            validate_team_assignments(
                MatchStrategy.model_validate(self.data), self.payload
            )

    def test_valid_evidence_and_zero(self):
        item = resolve_evidence(evidence(), self.payload)
        self.assertEqual(
            (item["status"], item["alliance"], item["value"]), ("verified", "red", 2)
        )
        zero = resolve_evidence(
            evidence(path="performance.scoring.lovatAccuracyEstimatePercent"),
            self.payload,
        )
        self.assertEqual(zero["value"], 0)
        self.assertEqual(zero["status"], "verified")

    def test_invalid_team_path_object_and_null(self):
        for ref in (
            evidence(99999),
            evidence(path="performance.invented"),
            evidence(path="performance"),
            evidence(path="teamNumber"),
        ):
            self.assertEqual(resolve_evidence(ref, self.payload)["status"], "invalid")
        missing = resolve_evidence(
            evidence(path="performance.estimatedAutoPointsPerMatch"), self.payload
        )
        self.assertEqual(missing["status"], "unavailable")
        self.assertIsNone(missing["value"])

    def test_recursive_verification_and_no_input_mutation(self):
        before = deepcopy(self.data)
        annotated, warnings = verify_strategy_evidence(self.data, self.payload)
        self.assertFalse(warnings)
        self.assertEqual(self.data, before)
        self.assertEqual(
            annotated["opponentThreats"][0]["evidence"][0]["alliance"], "blue"
        )

    def test_invalid_evidence_warns_and_withholds_quick_plan(self):
        self.data["teleopPlan"]["evidence"] = [evidence(path="performance.invented")]
        annotated, warnings = verify_strategy_evidence(self.data, self.payload)
        report = format_report(annotated, self.payload, warnings)
        self.assertTrue(warnings)
        self.assertIn("UNVERIFIED", report)
        self.assertIn("Withheld pending evidence review", report)
        self.assertIn("performance.invented", report)

    def test_defense_needs_both_teams_evidence(self):
        self.data["defensivePlan"].update(
            recommendDefense=True,
            assignments=[
                {
                    "defenderTeamNumber": RED[0],
                    "targetTeamNumber": BLUE[0],
                    "reason": "Consider defense",
                    "evidence": [evidence()],
                }
            ],
        )
        _, warnings = verify_strategy_evidence(self.data, self.payload)
        self.assertTrue(any("both defender and target" in w for w in warnings))

    def test_report_is_deterministic_and_values_come_from_payload(self):
        annotated, warnings = verify_strategy_evidence(self.data, self.payload)
        report = format_report(annotated, self.payload, warnings)
        self.assertEqual(report, format_report(annotated, self.payload, warnings))
        self.assertIn("2 fuel/sec while scoring", report)
        self.assertIn("Autonomous path coordination must be confirmed manually", report)
        self.assertIn("DRIVE TEAM QUICK PLAN", report)


class LLMTests(unittest.TestCase):
    def setUp(self):
        _, self.payload = fixture_payload()
        env = patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "synthetic-api-key",
                "OPENAI_MODEL": "gpt-5.6-terra",
                "OPENAI_REASONING_EFFORT": "medium",
                "OPENAI_VERBOSITY": "low",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        factory = patch("strategy_llm.OpenAI")
        self.factory = factory.start()
        self.addCleanup(factory.stop)
        self.client = self.factory.return_value.__enter__.return_value
        self.client.responses.parse.return_value = mock_response()

    def test_one_standard_call_static_first_usage_and_no_tools(self):
        data, usage = generate_strategy(self.payload)
        self.assertEqual(data, fixture_strategy())
        kwargs = self.client.responses.parse.call_args.kwargs
        self.assertEqual(self.client.responses.parse.call_count, 1)
        self.assertEqual(kwargs["model"], "gpt-5.6-terra")
        self.assertEqual(kwargs["reasoning"], {"effort": "medium"})
        self.assertEqual(kwargs["text"], {"verbosity": "low"})
        self.assertEqual(kwargs["service_tier"], "default")
        self.assertEqual(kwargs["tools"], [])
        self.assertEqual(kwargs["tool_choice"], "none")
        self.assertFalse(kwargs["store"])
        self.assertEqual(kwargs["input"][0]["role"], "developer")
        self.assertEqual(json.loads(kwargs["input"][1]["content"]), self.payload)
        self.assertIs(kwargs["text_format"], MatchStrategy)
        self.assertEqual(self.factory.call_args.kwargs["max_retries"], 0)
        self.assertEqual(usage["inputTokens"], 100)
        self.assertEqual(usage["cachedInputTokens"], 50)
        self.assertEqual(usage["outputTokens"], 40)
        self.assertEqual(usage["reasoningTokens"], 12)
        self.assertIn("Reasoning tokens: 12", format_usage(usage))
        self.assertEqual(usage["totalTokens"], 140)
        self.assertEqual(
            usage["apiUsage"]["input_tokens_details"]["cache_write_tokens"], 10
        )

    def test_configurable_model_and_settings(self):
        with patch.dict(
            os.environ,
            {
                "OPENAI_MODEL": "configured-model",
                "OPENAI_REASONING_EFFORT": "high",
                "OPENAI_VERBOSITY": "medium",
            },
        ):
            generate_strategy(self.payload)
        kwargs = self.client.responses.parse.call_args.kwargs
        self.assertEqual(kwargs["model"], "configured-model")
        self.assertEqual(kwargs["reasoning"]["effort"], "high")

    def test_default_model_when_no_override_exists(self):
        with patch.dict(os.environ):
            os.environ.pop("OPENAI_MODEL", None)
            generate_strategy(self.payload)
        self.assertEqual(
            self.client.responses.parse.call_args.kwargs["model"], "gpt-5.6-terra"
        )

    def test_developer_and_team_keys_use_same_code_path(self):
        for secret in ("synthetic-developer-secret", "synthetic-team-service-secret"):
            with patch.dict(os.environ, {"OPENAI_API_KEY": secret}):
                generate_strategy(self.payload)
            self.assertEqual(self.factory.call_args.kwargs["api_key"], secret)
            self.assertNotIn(
                secret,
                json.dumps(self.client.responses.parse.call_args.kwargs, default=str),
            )

    def test_missing_key_never_constructs_client(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            with self.assertRaisesRegex(StrategyLLMError, "local .env"):
                generate_strategy(self.payload)
        self.factory.assert_not_called()

    def test_invalid_configuration_makes_no_request(self):
        with patch.dict(os.environ, {"OPENAI_REASONING_EFFORT": "pro"}):
            with self.assertRaises(StrategyLLMError):
                generate_strategy(self.payload)
        self.factory.assert_not_called()

    def test_api_and_network_errors_are_safe_without_retry(self):
        request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
        for failure in (
            APIConnectionError(request=request),
            RateLimitError(
                "synthetic-api-key",
                response=httpx2.Response(429, request=request),
                body=None,
            ),
        ):
            self.client.responses.parse.reset_mock()
            self.client.responses.parse.side_effect = failure
            with self.assertRaises(StrategyLLMError) as caught:
                generate_strategy(self.payload)
            self.assertNotIn("synthetic-api-key", str(caught.exception))
            self.assertEqual(self.client.responses.parse.call_count, 1)

    def test_refusal_incomplete_absent_or_malformed_output(self):
        variants = [
            mock_response(refusal=True),
            mock_response(status="incomplete"),
            mock_response(),
        ]
        variants[-1].output_parsed = None
        for response in variants:
            self.client.responses.parse.return_value = response
            with self.assertRaises(StrategyLLMError):
                generate_strategy(self.payload)
        self.client.responses.parse.side_effect = ValueError("synthetic-api-key")
        with self.assertRaisesRegex(StrategyLLMError, "could not be parsed"):
            generate_strategy(self.payload)

    def test_missing_usage_is_unavailable_not_zero(self):
        self.client.responses.parse.return_value.usage = None
        _, usage = generate_strategy(self.payload)
        self.assertIsNone(usage["inputTokens"])
        self.assertIsNone(usage["cachedInputTokens"])
        self.assertIsNone(usage["reasoningTokens"])
        self.assertIn("Reasoning tokens: unavailable", format_usage(usage))

    def test_missing_reasoning_details_are_unavailable(self):
        self.client.responses.parse.return_value.usage.model_dump.return_value.pop(
            "output_tokens_details"
        )
        _, usage = generate_strategy(self.payload)
        self.assertIsNone(usage["reasoningTokens"])

    def test_real_sdk_serialization_and_parsing_with_offline_transport(self):
        recorded = []

        def handler(request):
            body = json.loads(request.content)
            recorded.append(body)
            return httpx2.Response(
                200,
                json={
                    "id": "offline-response",
                    "object": "response",
                    "created_at": 1,
                    "model": "gpt-5.6-terra",
                    "status": "completed",
                    "service_tier": "default",
                    "output": [
                        {
                            "id": "offline-message",
                            "type": "message",
                            "role": "assistant",
                            "status": "completed",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": json.dumps(fixture_strategy()),
                                    "annotations": [],
                                }
                            ],
                        }
                    ],
                    "usage": {
                        "input_tokens": 5,
                        "output_tokens": 5,
                        "total_tokens": 10,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens_details": {"reasoning_tokens": 0},
                    },
                },
            )

        self.factory.side_effect = lambda **kwargs: OpenAI(
            **kwargs, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))
        )
        strategy, _ = generate_strategy(self.payload)
        self.assertEqual(strategy, fixture_strategy())
        self.assertEqual(len(recorded), 1)
        format_config = recorded[0]["text"]["format"]
        self.assertEqual(format_config["type"], "json_schema")
        self.assertTrue(format_config["strict"])
        self.assertFalse(format_config["schema"]["additionalProperties"])
        self.assertEqual(recorded[0]["prompt_cache_options"], {"mode": "explicit"})


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.normalized, self.payload = fixture_payload()
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "output"
        no_network = patch(
            "strategy_llm.OpenAI",
            side_effect=AssertionError(
                "Real SDK construction forbidden in workflow tests"
            ),
        )
        no_network.start()
        self.addCleanup(no_network.stop)

    def run_workflow(self, answer):
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        with (
            patch("builtins.input", return_value=answer),
            redirect_stdout(self.stdout),
            redirect_stderr(self.stderr),
        ):
            return run_ai_phase(self.normalized, self.directory)

    @patch("strategy_llm.generate_strategy")
    def test_only_y_can_make_call(self, generate):
        for answer in ("", "n", "N", "yes", "anything"):
            self.assertEqual(self.run_workflow(answer), 0)
        generate.assert_not_called()
        self.assertTrue((self.directory / "llm_payload.json").exists())
        self.assertFalse((self.directory / "llm_strategy.json").exists())

    @patch("strategy_llm.generate_strategy")
    def test_yes_saves_outputs_and_exact_dynamic_payload(self, generate):
        generate.return_value = (
            fixture_strategy(),
            {"model": "test", "payloadSha256": "test-hash", "inputTokens": 10},
        )
        self.assertEqual(self.run_workflow("y"), 0)
        self.assertEqual(generate.call_count, 1)
        saved_payload = json.loads((self.directory / "llm_payload.json").read_text())
        self.assertEqual(generate.call_args.args[0], saved_payload)
        self.assertIn(
            "DRIVE TEAM QUICK PLAN",
            (self.directory / "strategy_report.txt").read_text(),
        )
        self.assertEqual(
            json.loads((self.directory / "llm_strategy.json").read_text())["strategy"],
            fixture_strategy(),
        )
        self.assertEqual(
            json.loads((self.directory / "usage.json").read_text())["inputTokens"], 10
        )

    @patch(
        "strategy_llm.generate_strategy", side_effect=StrategyLLMError("Safe failure")
    )
    def test_failure_keeps_previous_files_and_scouting(self, generate):
        self.directory.mkdir()
        names = [
            "raw_match_data.json",
            "strategy_match_data.json",
            "llm_strategy.json",
            "strategy_report.txt",
            "usage.json",
        ]
        for name in names:
            (self.directory / name).write_text("previous")
        self.assertEqual(self.run_workflow("y"), 1)
        self.assertTrue((self.directory / "llm_payload.json").exists())
        for name in names:
            self.assertEqual((self.directory / name).read_text(), "previous")

    @patch("strategy_llm.generate_strategy")
    def test_invalid_evidence_warns_without_second_call(self, generate):
        strategy = fixture_strategy()
        strategy["teleopPlan"]["evidence"][0]["metricPath"] = "performance.fake"
        generate.return_value = (
            strategy,
            {"model": "test", "payloadSha256": "test-hash"},
        )
        self.assertEqual(self.run_workflow("y"), 0)
        self.assertEqual(generate.call_count, 1)
        self.assertIn("Evidence warning", self.stderr.getvalue())
        self.assertIn("Withheld pending evidence review", self.stdout.getvalue())

    def test_missing_team_warning_before_consent(self):
        self.normalized["red"]["7447"]["error"] = "Safe request error"
        self.assertEqual(self.run_workflow("n"), 0)
        self.assertIn("Red team 7447 could not be retrieved", self.stderr.getvalue())

    def test_empty_successful_response_is_reported_as_missing_data(self):
        self.normalized["red"]["7447"] = build_strategy_match_data(
            {
                "red": {"7447": {"teamNumber": 7447, "category": {}, "breakdown": {}}},
                "blue": {},
            }
        )["red"]["7447"]
        self.assertEqual(self.run_workflow("n"), 0)
        self.assertIn(
            "Red team 7447 has no available scouting metrics", self.stderr.getvalue()
        )

    @patch("strategy_llm.generate_strategy")
    def test_end_of_input_is_not_consent(self, generate):
        with (
            patch("builtins.input", side_effect=EOFError),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(run_ai_phase(self.normalized, self.directory), 0)
        generate.assert_not_called()

    def test_missing_api_key_preserves_payload_and_makes_no_call(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            self.assertEqual(self.run_workflow("y"), 1)
        self.assertIn("OPENAI_API_KEY is missing", self.stderr.getvalue())
        self.assertTrue((self.directory / "llm_payload.json").exists())

    def test_credential_check_prevents_file_write(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "synthetic-secret"}):
            with self.assertRaises(DataSafetyError):
                write_outputs(
                    self.directory, {"llm_strategy.json": {"bad": "synthetic-secret"}}
                )
        self.assertFalse((self.directory / "llm_strategy.json").exists())

    @patch("strategy_llm.generate_strategy")
    def test_generated_files_contain_no_credentials(self, generate):
        generate.return_value = (
            fixture_strategy(),
            {"model": "test", "payloadSha256": "test-hash"},
        )
        with patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "synthetic-openai-secret",
                "LOVAT_TOKEN": "synthetic-lovat-secret",
            },
        ):
            self.run_workflow("y")
        for file in self.directory.iterdir():
            text = file.read_text()
            self.assertNotIn("synthetic-openai-secret", text)
            self.assertNotIn("synthetic-lovat-secret", text)


if __name__ == "__main__":
    unittest.main()
