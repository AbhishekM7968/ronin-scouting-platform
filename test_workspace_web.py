"""Owner-isolated WSGI journeys use real persistence and synthetic scouting only."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http.cookies import SimpleCookie
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from lovat_event_catalog import LovatEventCatalog
from platform_store import PlatformStore
from workspace_web import WorkspaceRouter
from test_durable_strategy import preflight_fixture, fake_prepare


class WorkspaceWebTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = PlatformStore(self.root / "platform.sqlite3")
        self.a = self.store.put_user("fixture", "alice", "lead", True)
        self.b = self.store.put_user("fixture", "bob", "lead", True)
        self.scout = self.store.put_user("fixture", "scout")
        self.client = Mock()
        payload = preflight_fixture()["package"]["payload"]
        teams = [int(t) for alliance in ("red", "blue") for t in payload[alliance]]
        self.client.get_event_schedule.return_value = [
            dict(
                matchNumber=n,
                matchType=0,
                finished=True,
                **{f"team{i + 1}": {"number": team} for i, team in enumerate(teams)},
            )
            for n in (1, 2)
        ]
        backend = CompetitionBackend(
            self.root / "runs", client_factory=lambda: self.client
        )
        catalog = LovatEventCatalog(self.root / "events.json", lambda: self.client)
        self.public = CompetitionApp(
            backend,
            8765,
            self.root / "recent.json",
            catalog,
            self.root / "hardware.sqlite3",
            self.root / "links.json",
        )
        self.router = WorkspaceRouter(self.public, self.store, mode="production")
        self.cookies = {}

    def request(self, user=None, query="view=strategy", values=None, cookie=None):
        raw = urlencode(values or {}).encode()
        captured = []
        env = {
            "HTTP_HOST": self.public.host,
            "PATH_INFO": "/",
            "QUERY_STRING": query,
            "REQUEST_METHOD": "POST" if values is not None else "GET",
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": io.BytesIO(raw),
        }
        if user:
            env["ronin.user"] = user
            env["ronin.session"] = {"csrf": "csrf-" + user["id"]}
            env["HTTP_COOKIE"] = (
                self.cookies.get(user["id"], "") if cookie is None else cookie
            )
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            page = b"".join(
                self.router(
                    env,
                    lambda status, headers: captured.append((status, dict(headers))),
                )
            ).decode()
        response = captured[0]
        if user and response[1].get("Set-Cookie"):
            self.cookies[user["id"]] = response[1]["Set-Cookie"].split(";")[0]
        return response, page

    def post(self, user, action, query="view=strategy", **values):
        return self.request(
            user, query, dict(action=action, csrf="csrf-" + user["id"], **values)
        )

    def row(self, user):
        cookies = SimpleCookie()
        cookies.load(self.cookies[user["id"]])
        return self.store.get_workspace(next(iter(cookies.values())).value, user["id"])

    def ready(self, user, match="0", alliance="red"):
        self.request(user)
        self.post(user, "load", event="2026caoec")
        self.post(user, "select", match=match)
        with patch.object(CompetitionBackend, "prepare", fake_prepare):
            self.post(user, "prepare", alliance=alliance, budget="200000")
        return self.row(user)

    def test_two_leads_select_prepare_and_refresh_independently(self):
        a = self.ready(self.a, "0", "red")
        b = self.ready(self.b, "1", "blue")
        self.assertNotEqual(a["id"], b["id"])
        self.assertNotEqual(a["request_hash"], b["request_hash"])
        self.assertEqual(a["state"]["selected"]["number"], 1)
        self.assertEqual(b["state"]["selected"]["number"], 2)
        self.assertEqual(
            a["prepared"]["package"]["payload"]["matchContext"]["ourAlliance"], "red"
        )
        self.assertEqual(
            b["prepared"]["package"]["payload"]["matchContext"]["ourAlliance"], "blue"
        )
        self.router = WorkspaceRouter(
            self.public, PlatformStore(self.store.path), mode="production"
        )
        self.assertEqual(self.request(self.a)[0][0], "200 OK")
        self.assertEqual(self.request(self.b)[0][0], "200 OK")
        self.assertEqual(self.row(self.a)["request_hash"], a["request_hash"])
        self.assertEqual(self.row(self.b)["request_hash"], b["request_hash"])
        self.post(self.a, "new")
        self.assertIsNone(self.row(self.a)["prepared"])
        self.assertEqual(self.row(self.b)["request_hash"], b["request_hash"])

    def test_forged_workspace_and_other_owners_saved_run_are_denied(self):
        a = self.ready(self.a)
        response, page = self.request(self.b, "view=strategy&workspace=" + a["id"])
        self.assertEqual(response[0], "403 Forbidden")
        self.assertNotIn(a["request_hash"], page)
        response, _ = self.request(self.b, "run=" + a["state"]["run"])
        self.assertIn(response[0], ("400 Bad Request", "403 Forbidden"))
        response, _ = self.request(self.scout, "view=strategy&workspace=" + a["id"])
        self.assertNotEqual(response[0], "200 OK")

    def test_current_role_disable_and_paid_permission_not_browser_claimed_role(self):
        self.ready(self.a)
        disabled = self.store.put_user("fixture", "alice", "lead", True, False)
        self.assertEqual(self.request(self.a)[0][0], "403 Forbidden")
        self.store.put_user("fixture", "alice", "scout")
        self.assertEqual(self.request(self.a)[0][0], "303 See Other")
        row = self.ready(self.b)
        self.store.put_user("fixture", "bob", "lead", False)
        response, _ = self.post(
            self.b, "generate", consent="yes", request=row["request_hash"]
        )
        self.assertEqual(response[0], "403 Forbidden")
        self.assertEqual(self.row(self.b)["status"], "prepared")

    def test_missing_consent_wrong_request_and_csrf_never_generate(self):
        row = self.ready(self.a)
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            self.post(self.a, "generate", request=row["request_hash"])
            self.post(self.a, "generate", consent="yes", request="stale-hash")
            response, _ = self.request(
                self.a,
                "view=strategy",
                {
                    "action": "generate",
                    "consent": "yes",
                    "request": row["request_hash"],
                    "csrf": "wrong",
                },
            )
            self.assertEqual(response[0], "403 Forbidden")
            provider.assert_not_called()
        self.assertEqual(self.row(self.a)["status"], "prepared")

    def test_legacy_paid_lead_is_denied_at_route(self):
        row = self.ready(self.a)
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            response, _ = self.post(
                self.a, "generate", consent="yes", request=row["request_hash"]
            )
            self.assertEqual(response[0], "403 Forbidden")
            provider.assert_not_called()
        self.assertEqual(self.row(self.a)["status"], "prepared")

    def test_paid_generation_requires_configured_google_administrator(self):
        allowed = self.store.put_user(
            "https://accounts.google.com", "123456789", "admin", True
        )
        other = self.store.put_user(
            "https://accounts.google.com", "987654321", "admin", True
        )
        self.router.paid_google_subject = "123456789"
        self.assertTrue(self.router.may_generate(allowed))
        self.assertFalse(self.router.may_generate(other))
        self.assertFalse(self.router.may_generate(self.a))
        row = self.ready(other)
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            response, _ = self.post(
                other, "generate", consent="yes", request=row["request_hash"]
            )
            self.assertEqual(response[0], "403 Forbidden")
            provider.assert_not_called()
        self.router.paid_google_subject = ""
        self.assertFalse(self.router.may_generate(allowed))
        self.router.paid_google_subject = "not-a-subject"
        self.assertFalse(self.router.may_generate(allowed))

    def test_staging_disable_blocks_authorized_admin_generation(self):
        row = self.ready(self.a)
        self.store.put_user("fixture", "alice", "admin", True)
        self.router.paid_disabled = True
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            response, _ = self.post(
                self.a, "generate", consent="yes", request=row["request_hash"]
            )
            self.assertEqual(response[0], "403 Forbidden")
            provider.assert_not_called()
        self.assertEqual(self.row(self.a)["status"], "prepared")

    def test_admin_actions_cannot_be_invoked_by_lead_on_public_page(self):
        self.request(self.a)
        response, _ = self.post(self.a, "sheet-sync-now", query="view=connections")
        self.assertEqual(response[0], "403 Forbidden")
        for action in (
            "member-update",
            "scout-links-save",
            "sheet-save",
            "sheet-sync-responses",
        ):
            self.assertEqual(
                self.post(self.a, action, query="view=hub")[0][0], "403 Forbidden"
            )
        for query in ("view=admin", "view=connections", "view=scout-settings"):
            self.assertEqual(self.request(self.a, query)[0][0], "403 Forbidden")

    def test_anonymous_direct_paid_requests_rejected_and_public_profiles_readonly(self):
        response, page = self.request(None, "view=hardware&team=99991&season=2026")
        self.assertEqual(response[0], "200 OK")
        self.assertNotIn('value="hardware-save"', page)
        response, _ = self.request(
            None,
            "view=strategy",
            {"action": "generate", "consent": "yes", "csrf": self.router.csrf},
        )
        self.assertEqual(response[0], "403 Forbidden")

    def test_profile_hides_raw_pit_reports_for_signed_in_members(self):
        from pit_response_store import PitResponseStore

        PitResponseStore(self.public.hardware).import_rows(
            [
                ["Timestamp", "Team Number", "Climb"],
                ["10/31/2026 10:00", "99991", "fixture-private-climb-value"],
            ],
            "fixture",
            2026,
            "2026cabl",
        )
        self.client.get_team_analysis.return_value = {"autoPoints": 12.5}
        query = "view=hardware&team=99991&season=2026"
        self.assertNotIn("fixture-private-climb-value", self.request(None, query)[1])
        page = self.request(self.scout, query)[1]
        self.assertNotIn("fixture-private-climb-value", page)
        self.assertNotIn("Pit scouting reports</h2>", page)
        self.assertIn("12.5", page)
        self.assertNotIn("Authorization", page)
        hub = self.request(self.scout, "view=hub")[1]
        self.assertIn('action="/auth/logout"', hub)
        self.assertNotIn("Member sign-in", hub)

    def test_public_profile_shows_lovat_without_exposing_full_pit_reports(self):
        self.client.get_team_analysis.return_value = {
            "autoPoints": 7.4,
            "feedingRate": 2.46,
        }
        _, page = self.request(None, "view=hardware&team=99991&season=2026")
        self.assertIn("Lovat match scouting", page)
        self.assertIn("7.4", page)
        self.assertIn("2.46", page)
        self.assertIn("Not available", page)
        self.assertIn("Lead sign-in", page)
        self.assertNotIn("Pit scouting reports</h2>", page)

    def test_public_profile_handles_lovat_failure(self):
        from lovat_client import LovatAPIError

        self.client.get_team_analysis.side_effect = LovatAPIError("fixture failure")
        response, page = self.request(None, "view=hardware&team=99991&season=2026")
        self.assertEqual(response[0], "200 OK")
        self.assertIn("Match scouting could not be loaded", page)
        self.assertNotIn("fixture failure", page)

    def test_what_we_know_shows_original_pit_answers_without_verification(self):
        from pit_response_store import PitResponseStore

        PitResponseStore(self.public.hardware).import_rows(
            [
                [
                    "Timestamp",
                    "Team Number",
                    "Drivebase Type",
                    "Can you climb?",
                    "What can you reliably do in auto?",
                ],
                ["one", "99991", "Swerve", "Yes", "Collect and score"],
                ["two", "99991", "Tank", "No", ""],
            ],
            "fixture",
            2026,
            "2026cabl",
        )
        page = self.request(self.scout, "view=hardware&team=99991&season=2026")[1]
        section = page.split("<h2>What we know</h2>", 1)[1].split("</section>", 1)[0]
        for value in (
            "Swerve",
            "Tank",
            "Yes",
            "No",
            "Collect and score",
            "Pit reports differ",
            "not independently verified",
        ):
            self.assertIn(value, section)
        public = self.request(None, "view=hardware&team=99991&season=2026")[1]
        self.assertIn("Swerve", public)
        self.assertIn("Tank", public)
        self.assertNotIn("Pit scouting reports</h2>", public)

    def test_harmless_csv_preview_survives_redirect_without_invalidating_preflight(
        self,
    ):
        row = self.ready(self.a)
        response, _ = self.post(
            self.a,
            "review-preview",
            query="view=review",
            csv_text="Team,Year,Field,Value,Source,Date\n99991,2026,mechanism,shooter,Synthetic,2026-10-30\n",
        )
        self.assertEqual(response[0], "303 See Other")
        response, page = self.request(self.a, "view=review")
        self.assertIn("columns found", page)
        self.assertEqual(self.row(self.a)["request_hash"], row["request_hash"])
