"""Offline behavior checks; no real credentials or network access required."""

import os
import unittest
from unittest.mock import Mock, patch

import requests

from lovat_client import LovatAPIError, LovatClient


class LovatClientTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {"LOVAT_TOKEN": "fake-test-token"})
        environment.start()
        self.addCleanup(environment.stop)

    def test_missing_token(self):
        with patch.dict(os.environ, {"LOVAT_TOKEN": ""}):
            with self.assertRaisesRegex(LovatAPIError, "LOVAT_TOKEN is missing"):
                LovatClient()

    @patch("lovat_client.requests.get")
    def test_preserves_full_response_and_uses_confirmed_request(self, get):
        raw = {"accuracy": None, "unknownFutureField": {"observations": [1, 2]}}
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = raw
        self.assertIs(LovatClient().get_team_analysis(7447), raw)
        get.assert_called_once_with(
            "https://api.lovat.app/v1/analysis/category/team/7447",
            headers={"Authorization": "Bearer fake-test-token"},
            timeout=(5, 30),
            allow_redirects=False,
        )

    @patch("lovat_client.requests.get")
    def test_breakdown_preserves_raw_response(self, get):
        raw = {"robotRole": {"unknownRole": 2}, "climbResult": None}
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = raw
        self.assertIs(LovatClient().get_team_breakdown(7447), raw)
        get.assert_called_once_with(
            "https://api.lovat.app/v1/analysis/breakdown/team/7447",
            headers={"Authorization": "Bearer fake-test-token"},
            timeout=(5, 30),
            allow_redirects=False,
        )

    @patch("lovat_client.requests.get")
    def test_combined_preserves_missing_null_and_unknown_fields(self, get):
        for category, breakdown in [
            ({}, {}),
            ({"accuracy": None}, {"futureField": [None, {"count": 2}]}),
            (None, []),
        ]:
            with self.subTest(category=category, breakdown=breakdown):
                responses = [Mock(status_code=200), Mock(status_code=200)]
                responses[0].json.return_value = category
                responses[1].json.return_value = breakdown
                get.reset_mock()
                get.side_effect = responses
                result = LovatClient().get_complete_team_analysis(7447)
                self.assertEqual(set(result), {"teamNumber", "category", "breakdown"})
                self.assertEqual(result["teamNumber"], 7447)
                self.assertIs(result["category"], category)
                self.assertIs(result["breakdown"], breakdown)
                self.assertEqual(
                    [call.args[0] for call in get.call_args_list],
                    [
                        f"https://api.lovat.app/v1/analysis/{kind}/team/7447"
                        for kind in ("category", "breakdown")
                    ],
                )

    @patch("lovat_client.requests.get")
    def test_combined_identifies_either_endpoint_failure_without_credentials(self, get):
        for kind in ("category", "breakdown"):
            for failure in ("timeout", "connection", "http", "json", "redirect"):
                with self.subTest(endpoint=kind, failure=failure):
                    good = Mock(status_code=200)
                    good.json.return_value = {}
                    bad = Mock(status_code=200)
                    if failure == "timeout":
                        bad = requests.exceptions.Timeout("fake-test-token")
                    elif failure == "connection":
                        bad = requests.exceptions.ConnectionError("fake-test-token")
                    elif failure == "http":
                        bad.status_code = 403
                        bad.raise_for_status.side_effect = (
                            requests.exceptions.HTTPError(
                                "fake-test-token", response=bad
                            )
                        )
                    elif failure == "json":
                        bad.json.side_effect = ValueError("fake-test-token")
                    else:
                        bad.status_code = 302
                    get.reset_mock()
                    get.side_effect = [bad] if kind == "category" else [good, bad]
                    with self.assertRaisesRegex(
                        LovatAPIError, f"Team 7447 {kind} request failed"
                    ) as caught:
                        LovatClient().get_complete_team_analysis(7447)
                    self.assertNotIn("fake-test-token", str(caught.exception))
                    self.assertEqual(get.call_count, 1 if kind == "category" else 2)

    @patch("lovat_client.requests.get")
    def test_safe_network_errors(self, get):
        for exception, expected in [
            (requests.exceptions.Timeout, "timed out"),
            (requests.exceptions.ConnectionError, "Unable to contact"),
        ]:
            with self.subTest(exception=exception):
                get.side_effect = exception("fake-test-token")
                with self.assertRaisesRegex(LovatAPIError, expected) as caught:
                    LovatClient().get_team_analysis(7447)
                self.assertNotIn("fake-test-token", str(caught.exception))

    @patch("lovat_client.requests.get")
    def test_http_failures(self, get):
        for status in [401, 403, 404, 429, 500]:
            with self.subTest(status=status):
                response = Mock(status_code=status)
                response.raise_for_status.side_effect = requests.exceptions.HTTPError(
                    "fake-test-token", response=response
                )
                get.return_value = response
                with self.assertRaisesRegex(LovatAPIError, f"HTTP {status}") as caught:
                    LovatClient().get_team_analysis(7447)
                self.assertNotIn("fake-test-token", str(caught.exception))

    @patch("lovat_client.requests.get")
    def test_invalid_json(self, get):
        get.return_value = Mock(status_code=200)
        get.return_value.json.side_effect = ValueError("fake-test-token")
        with self.assertRaisesRegex(LovatAPIError, "invalid JSON"):
            LovatClient().get_team_analysis(7447)

    @patch("lovat_client.requests.get")
    def test_redirect_is_rejected(self, get):
        get.return_value = Mock(status_code=302)
        with self.assertRaisesRegex(LovatAPIError, "unexpected redirect"):
            LovatClient().get_team_analysis(7447)

    @patch("lovat_client.requests.get")
    def test_invalid_team_does_not_send_request(self, get):
        client = LovatClient()
        for method in [
            client.get_team_analysis,
            client.get_team_breakdown,
            client.get_complete_team_analysis,
        ]:
            for team in [True, 0, -1, "7447", "../secret"]:
                with self.assertRaises(ValueError):
                    method(team)
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
