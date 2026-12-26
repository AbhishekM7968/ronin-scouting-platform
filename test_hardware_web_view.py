"""Offline rendering contracts for independent pit scouting."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from hardware_store import HardwareStore
from hardware_web_view import render_hardware, hardware_panel


class HardwareViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = SimpleNamespace(
            hardware=HardwareStore(Path(self.tmp.name) / "hardware.sqlite3"),
            csrf="test-nonce",
            form=lambda action, body: '<form><input name="action" value="'
            + action
            + '">'
            + body
            + "</form>",
        )

    def test_missing_hardware_is_not_no_capability(self):
        page = render_hardware(self.app, 99991, 2026, "example-event")
        self.assertIn("Unknown", page)
        self.assertIn("Unknown", page)
        self.assertIn("not used in this generated strategy", page)
        self.assertNotIn("cannot climb", page)

    def test_confirmed_mechanism_source_and_scope_visible(self):
        self.app.hardware.add_claim(
            99991,
            2026,
            "example-event",
            "mechanism",
            "hybrid",
            "confirmed",
            "Fictional pit observation",
            "2026-10-30",
            scout="Demo Scout",
        )
        page = render_hardware(self.app, 99991, 2026, "example-event")
        self.assertIn("Hybrid", page)
        self.assertIn("Fictional pit observation", page)
        self.assertIn("2026-10-30", page)
        self.assertIn("Demo Scout", page)
        self.assertIn("hardware-save", page)

    def test_unsafe_content_escaped_not_executed(self):
        self.app.hardware.add_claim(
            99991,
            2026,
            None,
            "drivetrain",
            "Swerve XYZ <script>bad()</script>",
            "unverified",
            "<img onerror=bad()>",
            "2026-10-30",
        )
        page = render_hardware(self.app, 99991, 2026)
        self.assertNotIn("<script>bad()", page)
        self.assertNotIn("<img onerror", page)
        self.assertIn("Swerve XYZ", page)

    def test_panel_missing_scope_offline(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            page = hardware_panel(self.app, 99991, 2026, "example-event")
        self.assertIn("Open pit profile", page)
        self.assertIn("Unknown", page)

    def test_search_contains_no_paid_action(self):
        page = render_hardware(self.app)
        self.assertIn("Robot profiles", page)
        self.assertIn('method="get"', page)
        self.assertNotIn("Generate Strategy", page)
        self.assertNotIn("OPENAI_API_KEY", page)

    def test_search_only_needs_team_and_year(self):
        page = render_hardware(self.app)
        search = page.split("</form>", 1)[0]
        self.assertIn(">Year<", search)
        self.assertNotIn('name="event"', search)

    def test_research_shortcuts_are_offline_and_do_not_claim_verified_hardware(self):
        with patch(
            "socket.socket.connect", side_effect=AssertionError("No source fetch")
        ):
            page = render_hardware(self.app, 99991, 2026)
        self.assertIn("https://www.thebluealliance.com/team/99991/2026", page)
        self.assertIn("site%3Achiefdelphi.com", page)
        self.assertIn("Behind+the+Bumpers", page)
        self.assertIn("Automatic source import is not connected", page)
        self.assertIn("Unknown", page)
        self.assertEqual(page.count('target="_blank" rel="noopener noreferrer"'), 5)
        self.assertFalse(self.app.hardware.path.exists())

    def test_year_view_retains_event_records_without_promoting_them(self):
        self.app.hardware.add_claim(
            99991,
            2026,
            "example-event",
            "mechanism",
            "hybrid",
            "confirmed",
            "Fictional event observation",
            "2026-10-30",
        )
        page = render_hardware(self.app, 99991, 2026)
        self.assertIn("example-event", page)
        self.assertIn("Fictional event observation", page)
        self.assertIn("Unknown", page)
        self.assertIn("Event-specific observation (optional)", page)

    def test_profile_omits_repetitive_unknown_header_and_filler(self):
        page = render_hardware(self.app, 99991, 2026)
        for text in (
            "Season-wide observations",
            "Hardware configuration not yet verified",
            "Hardware type is separate from a match assignment",
            "Saved locally · Retrieved",
        ):
            self.assertNotIn(text, page)
        self.assertIn("About hardware evidence", page)
        self.assertIn("Unknown", page)

    def test_source_supported_badge_and_public_readonly_profile(self):
        self.app.hardware.add_claim(
            99991,
            2026,
            None,
            "mechanism",
            "shooter",
            "sourced",
            "Published source: https://example.org/robot",
            "2026-10-10",
        )
        self.app.lead_access = False
        page = render_hardware(self.app, 99991, 2026)
        self.assertIn("Source-supported", page)
        self.assertNotIn('value="hardware-save"', page)
        self.assertNotIn('value="hardware-discover"', page)

    def test_video_embed_has_referrer_policy_compatible_with_youtube(self):
        import json

        path = self.app.hardware.path.parent / "research_media/99991-2026.json"
        path.parent.mkdir()
        path.write_text(
            json.dumps(
                {
                    "team": 99991,
                    "year": 2026,
                    "items": [{"kind": "youtube", "videoId": "abcdefghijk"}],
                }
            )
        )
        page = render_hardware(self.app, 99991, 2026)
        self.assertIn(
            'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen', page
        )
