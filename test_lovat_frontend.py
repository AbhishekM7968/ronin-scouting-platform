"""Offline source inspection: fixtures are text, never executable input."""

import io
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from inspect_lovat_frontend import main, search_source


class FrontendTests(unittest.TestCase):
    def test_finds_literal_hints_with_location_without_executing(self):
        source = '\nfetch("/v1/manager/settings/tournamentsource", {method: "PUT", body: JSON.stringify({tournamentKey: selected})});'
        hit = search_source(source)["matches"][0]
        self.assertEqual(hit["line"], 2)
        self.assertEqual(hit["column"], 8)
        self.assertIn("PUT", hit["nearbyMethodLiterals"])
        self.assertIn("tournamentKey", hit["nearbyPropertyNames"])

    def test_credentials_suppress_whole_context(self):
        for secret_text in [
            'Authorization: "unknown-value"',
            '"Cookie": "session-private"',
            'const apiKey = "unknown-value"',
            "Bearer abcdef",
            "configured-private-value",
        ]:
            with patch.dict(os.environ, {"LOVAT_TOKEN": "configured-private-value"}):
                hit = search_source("tournamentsource " + secret_text)["matches"][0]
            self.assertIn("SUPPRESSED", hit["context"])
            self.assertEqual(hit["nearbyMethodLiterals"], [])
            self.assertEqual(hit["nearbyPropertyNames"], [])

    def test_minified_windows_and_output_are_bounded(self):
        result = search_source("tournamentsource;" * 100)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["matches"]), 20)
        self.assertLess(len(result["matches"][0]["context"]), 500)

    def test_no_match_is_not_proof_of_unavailability(self):
        self.assertEqual(
            search_source("unrelated code"), {"matches": [], "truncated": False}
        )

    @patch("inspect_lovat_frontend.load_dotenv")
    def test_cli_local_only_and_safe_errors(self, dotenv):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snippet.js"
            path.write_text(
                'client.patch("tournamentsource", {tournaments: selected});'
            )
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main([str(path)]), 0)
                self.assertEqual(main([str(Path(directory) / ".env")]), 1)
                self.assertEqual(main([str(Path(directory) / "missing.js")]), 1)
            self.assertIn("PATCH", out.getvalue())
            self.assertIn("NOT VERIFIED", out.getvalue())


if __name__ == "__main__":
    unittest.main()
