"""Offline discovery tests: all HTTP requests are mocked."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests
import inspect_lovat_event_data as discovery


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(
            os.environ,
            {"LOVAT_TOKEN": "test-private-token", "OPENAI_API_KEY": "test-private-key"},
        )
        env.start()
        self.addCleanup(env.stop)

    def test_only_exact_same_origin_requests(self):
        path = "/v1/analysis/flag/team/7447?tournamentKey=2026cabl&flags=observed-value"
        self.assertEqual(discovery.verified_url(path), discovery.BASE_URL + path)
        for value in [
            "http://api.lovat.app/v1/a",
            "https://evil.test/v1/a",
            "//evil.test/v1/a",
            "https://api.lovat.app.evil.test/v1/a",
            "https://user:pass@api.lovat.app/v1/a",
            "/v1/a#fragment",
            "/v1/a?api_key=hidden",
            "/v1/a?access%5Ftoken=hidden",
            "/v1/a?x=test-private-token",
            "/v1/a?x=%74est-private-token",
            "/v1/a\n",
            "/v1/a?x=Bearer%20secret",
        ]:
            with self.subTest(value=value), self.assertRaises(discovery.DiscoveryError):
                discovery.verified_url(value)

    def test_recursive_sanitizing_preserves_other_values(self):
        raw = {
            "accuracy": 0.72,
            "missing": None,
            "future": [False, 4],
            "notes": [
                "test-private-token test-private-key",
                {"Authorization": "anything"},
            ],
            "api_key": "unrecognized-secret",
            "nested": {"cookie": "private"},
            "echo": "Bearer unknown-credential",
            "url": "token=unknown",
        }
        clean = discovery.sanitize(raw)
        for key in ("accuracy", "missing", "future"):
            self.assertEqual(clean[key], raw[key])
        rendered = json.dumps(clean)
        for secret in (
            "test-private-token",
            "test-private-key",
            "anything",
            "unrecognized-secret",
            "unknown-credential",
        ):
            self.assertNotIn(secret, rendered)
        self.assertEqual(raw["api_key"], "unrecognized-secret")

    @patch("inspect_lovat_event_data.requests.Session")
    def test_request_preserves_shape_and_does_not_follow_redirects(self, session_class):
        session = session_class.return_value.__enter__.return_value
        session.get.return_value = Mock(status_code=200)
        session.get.return_value.json.return_value = {
            "future": [None, {"count": 2}],
            "token": "private",
        }
        sample = discovery.inspect_request("/v1/analysis/category/team/7447")
        self.assertEqual(sample["response"]["future"], [None, {"count": 2}])
        self.assertEqual(sample["response"]["token"], discovery.REDACTED)
        self.assertEqual(sample["httpStatus"], 200)
        self.assertIn("capturedAtUtc", sample)
        self.assertFalse(session.trust_env)
        session.get.assert_called_once_with(
            discovery.BASE_URL + "/v1/analysis/category/team/7447",
            headers={"Authorization": "Bearer test-private-token"},
            timeout=(5, 30),
            allow_redirects=False,
        )

    @patch("inspect_lovat_event_data.requests.Session")
    def test_invalid_url_and_missing_token_never_send(self, session_class):
        with self.assertRaises(discovery.DiscoveryError):
            discovery.inspect_request("https://evil.test/v1/a")
        with (
            patch.dict(os.environ, {"LOVAT_TOKEN": ""}),
            self.assertRaises(discovery.DiscoveryError),
        ):
            discovery.inspect_request("/v1/analysis/category/team/7447")
        session_class.assert_not_called()

    @patch("inspect_lovat_event_data.requests.Session")
    def test_http_json_network_errors_are_safe(self, session_class):
        session = session_class.return_value.__enter__.return_value
        for status in (301, 401, 403, 404, 429, 500):
            session.get.return_value = Mock(status_code=status)
            with self.assertRaisesRegex(discovery.DiscoveryError, f"HTTP {status}"):
                discovery.inspect_request("/v1/analysis/category/team/7447")
            session.get.return_value.json.assert_not_called()
        session.get.return_value = Mock(status_code=200)
        session.get.return_value.json.side_effect = ValueError("test-private-token")
        with self.assertRaisesRegex(discovery.DiscoveryError, "not valid JSON"):
            discovery.inspect_request("/v1/analysis/category/team/7447")
        for failure in (requests.Timeout, requests.ConnectionError):
            session.get.side_effect = failure("test-private-token")
            with self.assertRaises(discovery.DiscoveryError) as caught:
                discovery.inspect_request("/v1/analysis/category/team/7447")
            self.assertNotIn("test-private-token", str(caught.exception))

    @patch("inspect_lovat_event_data.load_dotenv")
    @patch("inspect_lovat_event_data.requests.Session")
    def test_tournament_source_mode_is_exact_read_only_get(self, session_class, dotenv):
        session = session_class.return_value.__enter__.return_value
        session.get.return_value = Mock(status_code=200)
        session.get.return_value.json.return_value = {"fixture": [], "token": "private"}
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(discovery, "ROOT", Path(folder)),
        ):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(discovery.main(["--tournament-source"]), 0)
            saved = json.loads(
                next(
                    (Path(folder) / "discovery" / "samples").glob("*.json")
                ).read_text()
            )
            self.assertEqual(saved["response"]["token"], discovery.REDACTED)
        session.get.assert_called_once_with(
            discovery.BASE_URL + "/v1/manager/settings/tournamentsource",
            headers={"Authorization": "Bearer test-private-token"},
            timeout=(5, 30),
            allow_redirects=False,
        )
        session.post.assert_not_called()
        session.put.assert_not_called()
        session.patch.assert_not_called()

    def test_structure_covers_all_array_items(self):
        shape = discovery.structure({"items": [{"a": 1}, {"b": None}], "empty": []})
        self.assertIn('$["items"][]["a"]: int', shape)
        self.assertIn('$["items"][]["b"]: NoneType', shape)
        self.assertIn('$["empty"]: list', shape)

    @patch("inspect_lovat_event_data.load_dotenv")
    @patch("inspect_lovat_event_data.getpass")
    @patch("inspect_lovat_event_data.requests.Session")
    def test_observed_request_is_forwarded_exactly(self, session_class, prompt, dotenv):
        # Synthetic offline fixture; this test does not establish endpoint semantics.
        url = (
            discovery.BASE_URL
            + "/v1/analysis/flag/team/7447?tournamentKey=2026cabl&flags=fixture"
        )
        prompt.return_value = url
        session = session_class.return_value.__enter__.return_value
        session.get.return_value = Mock(status_code=200)
        session.get.return_value.json.return_value = []
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(discovery, "ROOT", Path(folder)),
        ):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(discovery.main(["--request"]), 0)
        self.assertEqual(session.get.call_args.args, (url,))
        self.assertNotIn("params", session.get.call_args.kwargs)

    @patch("inspect_lovat_event_data.load_dotenv")
    @patch("inspect_lovat_event_data.requests.Session")
    def test_failed_request_does_not_save_a_success_sample(self, session_class, dotenv):
        session = session_class.return_value.__enter__.return_value
        session.get.return_value = Mock(status_code=403)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(discovery, "ROOT", Path(folder)),
        ):
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(discovery.main(["--team", "7447"]), 1)
            self.assertIn("HTTP 403", stdout.getvalue())
            self.assertFalse((Path(folder) / "discovery" / "samples").exists())

    @patch("inspect_lovat_event_data.load_dotenv")
    @patch("inspect_lovat_event_data.requests.Session")
    def test_cli_saves_sanitized_complete_sample(self, session_class, dotenv):
        session = session_class.return_value.__enter__.return_value
        session.get.return_value = Mock(status_code=200)
        session.get.return_value.json.return_value = {
            "count": 3,
            "unknown": [None, 4],
            "note": "test-private-token",
        }
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(discovery, "ROOT", Path(folder)),
        ):
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(
                    discovery.main(["--team", "7447", "--kind", "breakdown"]), 0
                )
            files = list((Path(folder) / "discovery" / "samples").glob("*.json"))
            self.assertEqual(len(files), 1)
            saved = json.loads(files[0].read_text())
            self.assertEqual(
                saved["response"],
                {"count": 3, "unknown": [None, 4], "note": discovery.REDACTED},
            )
            self.assertNotIn(
                "test-private-token", stdout.getvalue() + files[0].read_text()
            )

    @patch("inspect_lovat_event_data.load_dotenv")
    @patch("inspect_lovat_event_data.requests.Session")
    def test_compare_is_offline_and_cli_failures_safe(self, session_class, dotenv):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ("a.json", "b.json")]
            for path, data in zip(paths, ({"a": 1}, {"b": None})):
                path.write_text(json.dumps({"response": data}))
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                self.assertEqual(discovery.main(["--compare", *map(str, paths)]), 0)
                self.assertEqual(discovery.main(["--team", "0"]), 1)
                self.assertEqual(
                    discovery.main(["--team", "7447", "--label", "../bad"]), 1
                )
            self.assertIn("onlyInFirst", stdout.getvalue())
            session_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()
