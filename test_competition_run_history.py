"""Saved-run browsing is offline, read-only, and cannot renew paid approval."""

from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from combined_evidence_verifier import verify_strategy_evidence
from competition_run_history import list_runs, load_run, run_folder, render_history
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from current_event_strategy import canonical_json, source_hash
from test_combined_llm_payload import package_fixture
from test_combined_strategy import combined_fixture


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.run_id = "a" * 24
        self.folder = self.root / self.run_id
        self.folder.mkdir()
        package = package_fixture()
        strategy = combined_fixture()
        annotated, warnings = verify_strategy_evidence(strategy, package["payload"])
        request = {"input": [{}, {"content": canonical_json(package["payload"])}]}
        self.prepared = {
            "package": package,
            "request": request,
            "requestSha256": source_hash(request),
        }
        self.saved = {
            "strategy": strategy,
            "evidenceVerification": annotated,
            "verificationWarnings": warnings,
            "requestSha256": self.prepared["requestSha256"],
        }
        self.save()

    def save(self):
        (self.folder / "combined_preflight.json").write_text(json.dumps(self.prepared))
        (self.folder / "combined_strategy.json").write_text(json.dumps(self.saved))

    def request(self, app, query):
        status = []
        env = {
            "HTTP_HOST": "127.0.0.1:8765",
            "PATH_INFO": "/",
            "REQUEST_METHOD": "GET",
            "QUERY_STRING": query,
            "wsgi.input": io.BytesIO(),
        }
        page = b"".join(app(env, lambda s, h: status.append(s))).decode()
        return status[0], page

    def test_only_completed_runs_are_listed(self):
        incomplete = self.root / ("b" * 24)
        incomplete.mkdir()
        (incomplete / "combined_preflight.json").write_text("{}")
        runs, skipped = list_runs(self.root)
        self.assertEqual([r["id"] for r in runs], [self.run_id])
        self.assertEqual(skipped, 0)

    def test_reopening_uses_existing_verifier_without_writes_or_network(self):
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            backend = load_run(self.root, self.run_id)
        self.assertIsNotNone(backend.result)
        self.assertIsNone(backend.prepared)
        self.assertIn("analysis", backend.details)
        self.assertEqual(
            before, {p.name: p.read_bytes() for p in self.folder.iterdir()}
        )

    def test_invalid_and_traversal_ids_are_rejected(self):
        for value in ("../.env", "/tmp", "a" * 23, "A" * 24, "a" * 24 + "/x", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                run_folder(self.root, value)

    def test_symlinked_directory_and_file_are_rejected(self):
        alias = self.root / ("c" * 24)
        alias.symlink_to(self.folder, target_is_directory=True)
        with self.assertRaises(ValueError):
            load_run(self.root, alias.name)
        target = self.root / "external.json"
        target.write_text("{}")
        (self.folder / "combined_preflight.json").unlink()
        (self.folder / "combined_preflight.json").symlink_to(target)
        with self.assertRaises(ValueError):
            load_run(self.root, self.run_id)

    def test_changed_request_and_verification_are_not_silently_repaired(self):
        self.saved["requestSha256"] = "wrong"
        self.save()
        with self.assertRaises(ValueError):
            load_run(self.root, self.run_id)
        self.saved["requestSha256"] = self.prepared["requestSha256"]
        self.saved["verificationWarnings"] = ["Changed"]
        self.save()
        with self.assertRaises(ValueError):
            load_run(self.root, self.run_id)

    def test_corrupt_runs_and_empty_library_have_safe_messages(self):
        (self.folder / "combined_preflight.json").write_text("broken")
        runs, skipped = list_runs(self.root)
        self.assertEqual(runs, [])
        self.assertEqual(skipped, 1)
        page = render_history(self.root, "", "nonce").decode()
        self.assertIn("No completed runs yet", page)
        self.assertIn("could not be read", page)
        self.assertNotIn(str(self.root), page)

    def test_history_and_saved_routes_preserve_live_approval_without_api_calls(self):
        backend = CompetitionBackend(self.root)
        backend.prepared = {"pending": "unchanged"}
        app = CompetitionApp(backend)
        before = deepcopy(backend.prepared)
        with (
            patch("socket.socket.connect", side_effect=AssertionError("No network")),
            patch.object(backend, "generate") as paid,
        ):
            status, page = self.request(app, "view=runs")
            self.assertEqual(status, "200 OK")
            self.assertIn("Open strategy", page)
            status, page = self.request(app, "run=" + self.run_id)
            self.assertEqual(status, "200 OK")
            self.assertIn("reopened locally", page)
            self.assertNotIn("I approve one paid call", page)
            self.assertEqual(backend.prepared, before)
            paid.assert_not_called()
            self.assertEqual(self.request(app, "run=..%2F.env")[0], "400 Bad Request")

    def test_history_escapes_event_text(self):
        self.prepared["package"]["payload"]["matchContext"]["event"] = (
            "<script>bad</script>"
        )
        self.save()
        page = render_history(self.root, "", "nonce").decode()
        self.assertNotIn("<script>bad</script>", page)
        self.assertIn("&lt;script&gt;bad&lt;/script&gt;", page)


if __name__ == "__main__":
    unittest.main()
