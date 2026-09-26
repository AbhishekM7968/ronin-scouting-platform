"""Offline match workflow tests; all API responses and terminal input are fake."""

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, call, patch

import requests

from lovat_client import LovatAPIError
from main import get_match_analysis, main, prompt_for_teams


RED = [7447, 8033, 254]
BLUE = [1678, 4414, 5940]


class MatchTests(unittest.TestCase):
    def test_reuses_complete_analysis_and_preserves_raw_data(self):
        client = Mock()
        responses = [
            {"teamNumber": team, "category": {"accuracy": None},
             "breakdown": {"futureField": [{"count": 2}]}}
            for team in RED + BLUE
        ]
        responses[1]["category"] = {}
        responses[2]["breakdown"] = None
        client.get_complete_team_analysis.side_effect = responses
        result = get_match_analysis(client, RED, BLUE)
        self.assertEqual(list(result), ["red", "blue"])
        self.assertEqual(list(result["red"]), [str(team) for team in RED])
        self.assertEqual(list(result["blue"]), [str(team) for team in BLUE])
        for index, team in enumerate(RED + BLUE):
            alliance = "red" if index < 3 else "blue"
            self.assertIs(result[alliance][str(team)], responses[index])
        self.assertEqual(client.get_complete_team_analysis.call_args_list,
                         [call(team) for team in RED + BLUE])

    def test_failure_at_any_position_does_not_stop_other_teams(self):
        for failed_index in range(6):
            with self.subTest(failed_index=failed_index):
                client = Mock()
                results = [{"teamNumber": team, "category": {}, "breakdown": {}}
                           for team in RED + BLUE]
                results[failed_index] = LovatAPIError("Safe API failure")
                client.get_complete_team_analysis.side_effect = results
                match = get_match_analysis(client, RED, BLUE)
                for index, team in enumerate(RED + BLUE):
                    entry = match["red" if index < 3 else "blue"][str(team)]
                    if index == failed_index:
                        self.assertEqual(entry, {"teamNumber": team, "error": "Safe API failure"})
                    else:
                        self.assertIs(entry, results[index])
                self.assertEqual(client.get_complete_team_analysis.call_count, 6)

    def test_all_failures_are_stored(self):
        client = Mock()
        client.get_complete_team_analysis.side_effect = LovatAPIError("Safe API failure")
        match = get_match_analysis(client, RED, BLUE)
        self.assertEqual(client.get_complete_team_analysis.call_count, 6)
        self.assertTrue(all("error" in entry for alliance in match.values()
                            for entry in alliance.values()))

    def test_reusable_function_validates_before_requests(self):
        for red, blue in [
            (RED[:2], BLUE), (RED, BLUE + [1]), ([0, 2, 3], BLUE),
            ([-1, 2, 3], BLUE), ([True, 2, 3], BLUE), (["7447", 2, 3], BLUE),
            ([1.5, 2, 3], BLUE), ([7447, 7447, 254], BLUE), (RED, [7447, 2, 3]),
        ]:
            with self.subTest(red=red, blue=blue):
                client = Mock()
                with self.assertRaises(ValueError):
                    get_match_analysis(client, red, blue)
                client.get_complete_team_analysis.assert_not_called()

    def test_prompts_retry_invalid_and_duplicate_entries(self):
        entries = ["", "abc", "0", "-2", "1.5", " 7447 ", "7447", "8033", "254",
                   "8033", "1678", "4414", "5940"]
        messages = io.StringIO()
        with patch("builtins.input", side_effect=entries), redirect_stderr(messages):
            self.assertEqual(prompt_for_teams(), {"red": RED, "blue": BLUE})
        self.assertIn("positive integer", messages.getvalue())
        self.assertIn("already entered", messages.getvalue())
        for label in ["Red Alliance", "Blue Alliance", "red1", "red2", "red3",
                      "blue1", "blue2", "blue3"]:
            self.assertIn(label, messages.getvalue())

    @patch("main.load_dotenv")
    @patch("lovat_client.requests.get")
    def test_terminal_workflow_with_success_and_either_endpoint_failure(self, get, load_env):
        for failed_kind in (None, "category", "breakdown"):
            with self.subTest(failed_kind=failed_kind):
                responses = []
                for team in RED + BLUE:
                    for kind in ("category", "breakdown"):
                        if team == 8033 and kind == failed_kind:
                            responses.append(requests.exceptions.Timeout("fake-test-token"))
                            break
                        response = Mock(status_code=200)
                        response.json.return_value = {"rawField": [team, kind, None]}
                        responses.append(response)
                get.reset_mock()
                get.side_effect = responses
                output, errors = io.StringIO(), io.StringIO()
                with patch.dict(os.environ, {"LOVAT_TOKEN": "fake-test-token"}), \
                     patch("builtins.input", side_effect=[str(team) for team in RED + BLUE]), \
                     redirect_stdout(output), redirect_stderr(errors):
                    self.assertEqual(main(), 0)
                raw_output, strategy_output = output.getvalue().split(
                    "================ STRATEGY DATA =================="
                )
                match = json.loads(raw_output.split(
                    "================ RAW LOVAT DATA ================"
                )[1])
                strategy = json.loads(strategy_output)
                for team in RED + BLUE:
                    entry = match["red" if team in RED else "blue"][str(team)]
                    self.assertEqual(entry["teamNumber"], team)
                    if team == 8033 and failed_kind:
                        self.assertIn(f"Team 8033 {failed_kind} request failed", entry["error"])
                        self.assertEqual(strategy["red"][str(team)]["error"], entry["error"])
                    else:
                        for kind in ("category", "breakdown"):
                            self.assertEqual(entry[kind], {"rawField": [team, kind, None]})
                    self.assertEqual(strategy["red" if team in RED else "blue"][str(team)]["teamNumber"], team)
                self.assertEqual(get.call_count, 11 if failed_kind == "category" else 12)
                self.assertNotIn("fake-test-token", output.getvalue() + errors.getvalue())

    @patch("main.load_dotenv")
    @patch("main.LovatClient")
    def test_cancelled_input_makes_no_requests(self, client_class, load_env):
        for exception in (EOFError, KeyboardInterrupt):
            with patch("builtins.input", side_effect=exception), \
                 redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(), 1)
                self.assertEqual(output.getvalue(), "")
        client_class.return_value.get_complete_team_analysis.assert_not_called()

    @patch("main.load_dotenv")
    @patch("builtins.input")
    def test_missing_token_fails_before_prompting(self, user_input, load_env):
        with patch.dict(os.environ, {"LOVAT_TOKEN": ""}), redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main(), 1)
        self.assertIn("LOVAT_TOKEN is missing", errors.getvalue())
        user_input.assert_not_called()


if __name__ == "__main__":
    unittest.main()
