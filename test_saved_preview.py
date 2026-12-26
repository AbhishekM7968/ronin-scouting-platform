"""Read-only preview regression, using the ignored local live fixture when present."""

import io
from pathlib import Path
import unittest
from unittest.mock import patch
from competition_saved_preview import load_qm70_preview
from competition_web import SavedPreviewApp
from competition_web_backend import CompetitionBackend

ROOT = Path(__file__).resolve().parent


class PreviewRouteTests(unittest.TestCase):
    def test_every_post_rejected_without_backend_action(self):
        app = SavedPreviewApp(CompetitionBackend("unused"), 8766)
        with (
            patch.object(
                app.backend, "generate", side_effect=AssertionError("No generation")
            ),
            patch.object(
                app.backend, "load", side_effect=AssertionError("No retrieval")
            ),
        ):
            for action in ("generate", "load", "prepare"):
                status = []
                data = b"".join(
                    app(
                        {
                            "REQUEST_METHOD": "POST",
                            "wsgi.input": io.BytesIO(action.encode()),
                        },
                        lambda s, h: status.append(s),
                    )
                )
                self.assertEqual(status, ["405 Method Not Allowed"])
                self.assertIn(b"read-only", data)

    @unittest.skipUnless(
        (ROOT / "output/phase6g/qm70-rematch/combined/combined_strategy.json").exists(),
        "Local fixture absent",
    )
    def test_saved_result_renders_offline_without_touching_audit(self):
        audit = (
            ROOT / "output/phase6g/qm70-rematch/combined/combined_strategy_report.txt"
        )
        before = audit.read_bytes()
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            backend = load_qm70_preview(ROOT)
            app = SavedPreviewApp(backend, 8766)
            status = []
            page = b"".join(
                app(
                    {
                        "REQUEST_METHOD": "GET",
                        "HTTP_HOST": "127.0.0.1:8766",
                        "PATH_INFO": "/",
                    },
                    lambda s, h: status.append(s),
                )
            ).decode()
        self.assertEqual(status, ["200 OK"])
        self.assertIn("DEVELOPMENT PREVIEW", page)
        self.assertIn("Primary teleop plan", page)
        self.assertIn("2658", page)
        self.assertIn("Evidence &amp; detailed report", page)
        for control in (
            "<form",
            "Generate Strategy",
            "Load matches",
            "Change event or match",
        ):
            self.assertNotIn(control, page)
        self.assertEqual(audit.read_bytes(), before)
        self.assertIsNone(backend.prepared)
