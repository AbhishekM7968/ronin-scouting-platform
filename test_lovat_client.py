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
        for team in [True, 0, -1, "7447", "../secret"]:
            with self.assertRaises(ValueError):
                LovatClient().get_team_analysis(team)
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
