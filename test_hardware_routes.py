"""Offline end-to-end hardware routes, including persistence and paid separation."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend


class HardwareRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.b = CompetitionBackend(self.root / "runs")
        self.app = CompetitionApp(
            self.b,
            recent_path=self.root / "recent.json",
            hardware_path=self.root / "hardware.sqlite3",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def request(
        self,
        values=None,
        query="view=hardware&team=99991&season=2026&event=demo-event",
        **extra,
    ):
        body = urlencode(values or {}).encode()
        env = {
            "HTTP_HOST": self.app.host,
            "PATH_INFO": "/",
            "REQUEST_METHOD": "POST" if values else "GET",
            "QUERY_STRING": query,
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        env.update(extra)
        out = []
        page = b"".join(self.app(env, lambda s, h: out.append((s, dict(h))))).decode()
        return out[0], page

    def values(self, **changes):
        value = dict(
            action="hardware-save",
            csrf=self.app.csrf,
            team="99991",
            season="2026",
            event="demo-event",
            field="mechanism",
            value="shooter",
            status="confirmed",
            source="Fictional offline fixture",
            observed_at="2026-10-30",
            scout="Demo scout",
        )
        value.update(changes)
        return value

    def test_empty_profile_get_is_offline_and_nonwriting(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
            status, page = self.request()
        self.assertEqual(status[0], "200 OK")
        self.assertIn("What we know", page)
        self.assertFalse(self.app.hardware.path.exists())

    def test_save_roundtrip_and_history_survives_new_app(self):
        status, _ = self.request(self.values())
        self.assertEqual(status[0], "303 See Other")
        self.assertIn("view=hardware", status[1]["Location"])
        page = self.request()[1]
        self.assertIn("Shooter", page)
        self.assertIn("Observation saved.", page)
        other = CompetitionApp(
            self.b,
            hardware_path=self.app.hardware.path,
            recent_path=self.root / "recent.json",
        )
        self.assertEqual(
            other.hardware.read_profile(99991, 2026, "demo-event")["fields"][
                "mechanism"
            ]["value"],
            "shooter",
        )

    def test_hopper_unknown_and_zero_stay_distinct(self):
        self.request(self.values(field="hopper", value="0"))
        profile = self.app.hardware.read_profile(99991, 2026, "demo-event")
        self.assertEqual(profile["fields"]["hopper"]["value"], 0)
        self.request(self.values(field="hopper", value="", event="another-event"))
        self.assertIsNone(
            self.app.hardware.read_profile(99991, 2026, "another-event")["fields"][
                "hopper"
            ]["value"]
        )

    def test_conflicts_and_explicit_edit_preserve_every_record(self):
        self.request(self.values())
        self.request(self.values(value="dumper"))
        p = self.app.hardware.read_profile(99991, 2026, "demo-event")
        self.assertEqual(p["fields"]["mechanism"]["status"], "disputed")
        self.assertIn("Conflicting observations", self.request()[1])
        self.request(self.values(value="hybrid", supersedes=p["history"][0]["claimId"]))
        self.assertEqual(
            len(self.app.hardware.read_profile(99991, 2026, "demo-event")["history"]), 3
        )

    def test_invalid_value_is_not_saved_and_shows_recovery(self):
        self.request(self.values(field="hopper", value="-1"))
        self.assertFalse(self.app.hardware.path.exists())
        self.assertIn("Observation was not saved", self.request()[1])

    def test_csrf_and_origin_required(self):
        status, _ = self.request(self.values(csrf="bad"))
        self.assertEqual(status[0], "403 Forbidden")
        status, _ = self.request(self.values(), HTTP_ORIGIN="https://foreign.invalid")
        self.assertEqual(status[0], "403 Forbidden")
        self.assertFalse(self.app.hardware.path.exists())

    def test_save_never_fetches_or_generates_and_preflight_stays_exact(self):
        prepared = {"requestSha256": "existing"}
        self.b.prepared = prepared
        with (
            patch.object(self.b, "generate") as paid,
            patch.object(self.b, "prepare") as prepare,
            patch("socket.socket.connect", side_effect=AssertionError("No calls")),
        ):
            self.request(self.values())
            paid.assert_not_called()
            prepare.assert_not_called()
        self.assertIs(self.b.prepared, prepared)

    def test_unknown_is_the_default_mechanism_choice(self):
        self.assertIn('value="unknown" selected', self.request()[1])

    def test_bad_identity_safe_error(self):
        status, page = self.request(query="view=hardware&team=-1&season=2026")
        self.assertEqual(status[0], "400 Bad Request")
        self.assertNotIn("Traceback", page)

    def test_legacy_evidence_version_preserved_with_optional_hardware_rules(self):
        from combined_evidence_schema import EVIDENCE_VERSION

        self.assertEqual(EVIDENCE_VERSION, "6D.evidence.1")
        self.assertIn(
            "hardwareSnapshot",
            __import__("combined_strategy_prompt").COMBINED_INSTRUCTIONS,
        )

    def test_media_load_is_csrf_checked_and_never_generates_strategy(self):
        with (
            patch("robot_media.RobotMedia.load", return_value={"items": []}) as load,
            patch.object(self.b, "generate") as paid,
        ):
            status, _ = self.request(
                dict(
                    action="hardware-media-load",
                    csrf="bad",
                    team="99991",
                    season="2026",
                )
            )
            self.assertEqual(status[0], "403 Forbidden")
            load.assert_not_called()
            status, _ = self.request(
                dict(
                    action="hardware-media-load",
                    csrf=self.app.csrf,
                    team="99991",
                    season="2026",
                )
            )
            self.assertEqual(status[0], "303 See Other")
            load.assert_called_once_with(99991, 2026)
            paid.assert_not_called()
            self.assertEqual(self.app.hardware_message, "")

    def test_media_hosts_allowed_only_on_hardware_view(self):
        status, page = self.request()
        policy = status[1]["Content-Security-Policy"]
        self.assertIn("img-src https://i.imgur.com", policy)
        self.assertIn("frame-src https://www.youtube-nocookie.com", policy)
        other, _ = self.request(query="view=hub")
        self.assertNotIn("img-src", other[1]["Content-Security-Policy"])

    def test_research_stages_candidates_without_paid_call_or_automatic_approval(self):
        with (
            patch(
                "hardware_research.fetch_text",
                return_value="Scoring mechanism: Shooter",
            ),
            patch.object(self.b, "generate") as paid,
        ):
            status, _ = self.request(
                dict(
                    action="hardware-research-load",
                    csrf=self.app.csrf,
                    team="99991",
                    season="2026",
                    research_url="https://raw.githubusercontent.com/demo/robot/main/2026.md",
                    research_date="2026-10-10",
                    researcher="Demo",
                    research_confirm="yes",
                )
            )
            self.assertEqual(status[0], "303 See Other")
            paid.assert_not_called()
        self.assertEqual(
            self.app.hardware.read_profile(99991, 2026)["fields"]["mechanism"][
                "status"
            ],
            "unknown",
        )
        page = self.request(query="view=hardware&team=99991&season=2026")[1]
        self.assertIn("Findings awaiting review", page)
        item = self.app.review_queue.list_items()[0]
        self.app.review_queue.review(item["itemId"], "approve", "Demo lead")
        page = self.request(query="view=hardware&team=99991&season=2026")[1]
        self.assertIn("Source-supported", page)
