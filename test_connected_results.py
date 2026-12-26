"""Connected presentation and fresh-session safety, entirely offline."""

from copy import deepcopy
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from competition_results_view import overview, alliance_rows, primary_teams
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
import test_results_workstation


class ConnectedResultsTests(unittest.TestCase):
    def setUp(self):
        fixture = test_results_workstation.ResultsWorkstationTests()
        fixture.setUp()
        self.brief, self.data, self.summaries = fixture.data()

    def test_gold_follows_explicit_primary_assignment_not_numeric_output(self):
        friendly = [r for r in self.data["robots"] if r["friendly"]]
        friendly[0]["assignment"]["role"] = "Primary scorer"
        friendly[1]["assignment"]["role"] = "Support"
        expected = {
            r["team"]
            for r in friendly
            if r["assignment"] and "primary scorer" in r["assignment"]["role"].lower()
        }
        self.assertEqual(primary_teams(self.data), expected)
        page = overview(self.brief, self.data, self.summaries)
        for team in expected:
            self.assertIn(
                'data-rteam="'
                + str(team)
                + '" aria-pressed="false" data-hero="true" data-primary-scorer="true"',
                page,
            )
        self.assertIn('data-primary-scorer="true"', page)

    def test_failed_dependencies_cannot_promote_roles_or_gold(self):
        self.data["teleopAvailable"] = False
        for r in self.data["robots"]:
            if r["friendly"] and r["assignment"]:
                r["assignment"].update(
                    role="Primary scorer CANARY_ROLE", reason="CANARY_REASON"
                )
        self.assertEqual(primary_teams(self.data), set())
        page = overview(self.brief, self.data, self.summaries)
        self.assertNotIn("CANARY_", page)

    def test_both_alliances_share_rows_but_keep_distinct_content(self):
        for friendly in (True, False):
            page = alliance_rows(self.data, self.summaries, friendly)
            self.assertEqual(page.count('class="assignment-row"'), 3)
            self.assertIn("Event scouting:", page)
            self.assertIn('data-rdeep="true"', page)
        self.assertIn(
            "Our plan for this opponent",
            alliance_rows(self.data, self.summaries, False),
        )

    def test_render_is_nonmutating_and_has_no_network_or_fixture_tactics(self):
        before = deepcopy((self.brief, self.data, self.summaries))
        with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
            page = overview(self.brief, self.data, self.summaries)
        self.assertEqual(before, (self.brief, self.data, self.summaries))
        self.assertNotIn("3476", page)
        self.assertNotIn(
            "No robot positions", page
        )  # Non-2026 fixture gets no 2026 field.

    def test_2026_reference_is_labeled_and_not_tactical_positions(self):
        self.brief["match"] = "2026 Orange County QM8"
        page = overview(self.brief, self.data, self.summaries)
        self.assertIn("2026 field reference", page)
        self.assertIn(
            "No robot positions, starting points or routes were supplied", page
        )
        self.assertNotIn("mock.js", page)

    def test_new_match_invalidates_pending_approval_preserves_saved_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            saved = root / "saved.json"
            saved.write_text("existing saved result")
            backend = CompetitionBackend(root)
            backend.event = "2026caoec"
            backend.prepared = {"requestSha256": "old"}
            backend.selected = {"id": "0"}
            backend.matches = [backend.selected]
            app = CompetitionApp(backend, recent_path=root / "recent.json")
            values = {"action": "new", "csrf": app.csrf}
            body = urlencode(values).encode()
            status = []
            env = {
                "HTTP_HOST": app.host,
                "PATH_INFO": "/",
                "REQUEST_METHOD": "POST",
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
            }
            with (
                patch.object(backend, "generate") as paid,
                patch.object(backend, "load") as lovat,
            ):
                b"".join(app(env, lambda s, h: status.append(s)))
                paid.assert_not_called()
                lovat.assert_not_called()
            self.assertEqual(status, ["303 See Other"])
            self.assertIsNone(backend.prepared)
            self.assertIsNone(backend.event)
            self.assertEqual(saved.read_text(), "existing saved result")
            self.assertIn("Prepare the next match", app.render().decode())

    def test_new_match_still_requires_csrf(self):
        with TemporaryDirectory() as tmp:
            backend = CompetitionBackend(tmp)
            backend.event = "2026caoec"
            app = CompetitionApp(backend, recent_path=Path(tmp) / "recent.json")
            body = urlencode({"action": "new"}).encode()
            status = []
            env = {
                "HTTP_HOST": app.host,
                "PATH_INFO": "/",
                "REQUEST_METHOD": "POST",
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
            }
            b"".join(app(env, lambda s, h: status.append(s)))
            self.assertEqual(status, ["403 Forbidden"])
            self.assertEqual(backend.event, "2026caoec")
