"""Offline browser-boundary authorization: no real password, login or API use."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode
from lead_auth import LeadGate, set_password
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend


class LeadAuthTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = CompetitionApp(
            CompetitionBackend(self.root / "runs"),
            hardware_path=self.root / "hardware.sqlite3",
            recent_path=self.root / "recent.json",
        )
        self.now = 100.0
        self.gate = LeadGate(self.app, self.root / "lead.json", clock=lambda: self.now)
        self.password = "offline-fixture-passphrase"
        set_password(self.gate.path, self.password)

    def request(self, query="", values=None, cookie="", **extra):
        values = dict(values or {})
        if (
            cookie
            and values.get("action") != "lead-login"
            and values.get("csrf") == self.app.csrf
        ):
            row = self.gate.session({"HTTP_COOKIE": cookie})
            if row:
                values["csrf"] = row["csrf"]
        body = urlencode(values or {}).encode()
        captured = []
        env = {
            "HTTP_HOST": self.app.host,
            "PATH_INFO": "/",
            "REQUEST_METHOD": "POST" if values else "GET",
            "QUERY_STRING": query,
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
            "HTTP_COOKIE": cookie,
        }
        env.update(extra)
        with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
            page = b"".join(
                self.gate(
                    env,
                    lambda status, headers: captured.append((status, dict(headers))),
                )
            ).decode()
        return captured[0], page

    def login(self, password=None):
        result, _ = self.request(
            "view=lead-login",
            dict(
                action="lead-login",
                csrf=self.app.csrf,
                password=password or self.password,
                next="lead",
            ),
        )
        return result[1].get("Set-Cookie", "").split(";")[0]

    def test_password_is_hashed_private_and_never_sent_to_browser(self):
        self.assertNotIn(self.password, self.gate.path.read_text())
        self.assertEqual(self.gate.path.stat().st_mode & 0o777, 0o600)
        page = self.request("view=lead-login")[1]
        self.assertNotIn(self.gate.config()["hash"], page)
        self.assertNotIn(self.password, page)

    def test_all_lead_get_routes_and_saved_runs_require_login(self):
        for query in (
            "view=lead",
            "view=strategy",
            "view=connections",
            "view=scout-settings",
            "view=review",
            "view=coverage",
            "view=runs",
            "run=anything",
            "view=unknown",
        ):
            status, _ = self.request(query)
            self.assertEqual(status[0], "303 See Other", query)
            self.assertIn("view=lead-login", status[1]["Location"])

    def test_member_hub_and_profile_remain_public_but_editing_is_not_rendered(self):
        for query in ("", "view=hub", "view=hardware&team=99991&season=2026"):
            status, page = self.request(query)
            self.assertEqual(status[0], "200 OK")
            self.assertNotIn('value="hardware-save"', page)
            self.assertNotIn("Read source and propose findings", page)
        self.assertFalse(self.app.hardware.path.exists())

    def test_all_unauthenticated_mutations_are_blocked(self):
        for action in (
            "generate",
            "prepare",
            "select",
            "load",
            "hardware-save",
            "hardware-research-load",
            "hardware-discover",
            "sheet-sync-now",
            "review-decision",
            "scout-links-save",
            "new",
        ):
            status, _ = self.request(
                "view=hardware",
                dict(
                    action=action,
                    csrf=self.app.csrf,
                    consent="yes",
                    team="99991",
                    season="2026",
                ),
            )
            self.assertEqual(status[0], "403 Forbidden", action)
        self.assertFalse(self.app.hardware.path.exists())

    def test_login_sets_private_cookie_and_allows_lead_page(self):
        status, _ = self.request(
            "view=lead-login",
            dict(
                action="lead-login",
                csrf=self.app.csrf,
                password=self.password,
                next="lead",
            ),
        )
        self.assertEqual(status[0], "303 See Other")
        self.assertIn("HttpOnly", status[1]["Set-Cookie"])
        self.assertIn("SameSite=Strict", status[1]["Set-Cookie"])
        cookie = status[1]["Set-Cookie"].split(";")[0]
        status, page = self.request("view=lead", cookie=cookie)
        self.assertEqual(status[0], "200 OK")
        self.assertIn("Lock lead tools", page)

    def test_wrong_password_csrf_and_origin_rejected(self):
        status, page = self.request(
            "view=lead-login",
            dict(action="lead-login", csrf=self.app.csrf, password="wrong"),
        )
        self.assertEqual(status[0], "401 Unauthorized")
        self.assertNotIn('value="wrong"', page)
        status, _ = self.request(
            "view=lead-login",
            dict(action="lead-login", csrf="bad", password=self.password),
        )
        self.assertEqual(status[0], "403 Forbidden")
        status, _ = self.request(
            "view=lead-login",
            dict(action="lead-login", csrf=self.app.csrf, password=self.password),
            HTTP_ORIGIN="https://evil.example",
        )
        self.assertEqual(status[0], "403 Forbidden")

    def test_rate_limit_and_expiry(self):
        for _ in range(5):
            self.request(
                "view=lead-login",
                dict(action="lead-login", csrf=self.app.csrf, password="wrong"),
            )
        status, _ = self.request(
            "view=lead-login",
            dict(action="lead-login", csrf=self.app.csrf, password=self.password),
        )
        self.assertEqual(status[0], "429 Too Many Requests")
        self.now += 301
        cookie = self.login()
        self.now += 14401
        self.assertEqual(
            self.request("view=lead", cookie=cookie)[0][0], "303 See Other"
        )

    def test_logout_invalidates_session(self):
        cookie = self.login()
        status, _ = self.request(
            "view=lead-login",
            dict(action="lead-logout", csrf=self.app.csrf),
            cookie=cookie,
        )
        self.assertEqual(status[0], "303 See Other")
        self.assertEqual(
            self.request("view=lead", cookie=cookie)[0][0], "303 See Other"
        )

    def test_password_reset_invalidates_existing_sessions(self):
        cookie = self.login()
        set_password(self.gate.path, "a-new-offline-passphrase")
        self.assertEqual(
            self.request("view=lead", cookie=cookie)[0][0], "303 See Other"
        )

    def test_unconfigured_or_corrupt_auth_is_locked(self):
        self.gate.path.unlink()
        self.assertIn("set_lead_password.py", self.request("view=lead-login")[1])
        self.assertEqual(self.request("view=strategy")[0][0], "303 See Other")
        self.gate.path.write_text("corrupt")
        self.assertEqual(self.request("view=lead")[0][0], "303 See Other")

    def test_authentication_does_not_bypass_paid_consent_or_preflight(self):
        cookie = self.login()
        with patch.object(self.app.backend, "generate") as paid:
            self.request(
                "view=strategy",
                dict(action="generate", csrf=self.app.csrf),
                cookie=cookie,
            )
            paid.assert_not_called()

    def test_locked_research_cannot_trigger_source_fetch(self):
        with patch("robot_research_discovery.get_public") as fetch:
            self.request(
                "view=hardware",
                dict(
                    action="hardware-discover",
                    csrf=self.app.csrf,
                    team="99991",
                    season="2026",
                ),
            )
            fetch.assert_not_called()

    def test_member_can_load_photos_without_unlocking_profile_edits(self):
        with patch("robot_media.RobotMedia.load", return_value={"items": []}) as media:
            status, _ = self.request(
                "view=hardware",
                dict(
                    action="hardware-media-load",
                    csrf=self.app.csrf,
                    team="99991",
                    season="2026",
                ),
            )
            self.assertEqual(status[0], "303 See Other")
            media.assert_called_once_with(99991, 2026)
        self.assertEqual(self.request("view=strategy")[0][0], "303 See Other")

    def test_password_session_is_required_for_profile_editor(self):
        cookie = self.login()
        status, page = self.request(
            "view=hardware&team=99991&season=2026", cookie=cookie
        )
        self.assertEqual(status[0], "200 OK")
        self.assertIn('value="hardware-save"', page)
        self.assertNotIn(
            'value="hardware-save"',
            self.request("view=hardware&team=99991&season=2026")[1],
        )

    def test_login_return_target_cannot_leave_app(self):
        status, _ = self.request(
            "view=lead-login",
            dict(
                action="lead-login",
                csrf=self.app.csrf,
                password=self.password,
                next="https://evil.example",
            ),
        )
        self.assertEqual(status[1]["Location"], "/?view=lead")

    def test_lead_cannot_open_or_post_administrator_controls(self):
        cookie = self.login()
        for view in ("admin", "scout-settings", "connections"):
            self.assertEqual(
                self.request("view=" + view, cookie=cookie)[0][0], "403 Forbidden"
            )
        for action in ("scout-links-save", "sheet-preview", "sheet-save"):
            status, _ = self.request(
                "view=hub", dict(action=action, csrf=self.app.csrf), cookie=cookie
            )
            self.assertEqual(status[0], "403 Forbidden")
        page = self.request("view=lead", cookie=cookie)[1]
        self.assertNotIn("Manage links", page)
        self.assertNotIn("Connect responses", page)

    def test_administrator_requires_own_password_and_has_admin_access(self):
        set_password(self.gate.admin_path, "offline-admin-passphrase")
        status, _ = self.request(
            "view=lead-login",
            dict(
                action="lead-login",
                role="admin",
                csrf=self.app.csrf,
                password=self.password,
            ),
        )
        self.assertEqual(status[0], "401 Unauthorized")
        status, _ = self.request(
            "view=lead-login",
            dict(
                action="lead-login",
                role="admin",
                csrf=self.app.csrf,
                password="offline-admin-passphrase",
                next="admin",
            ),
        )
        cookie = status[1]["Set-Cookie"].split(";")[0]
        for view in ("admin", "scout-settings", "connections", "strategy", "review"):
            response, page = self.request("view=" + view, cookie=cookie)
            self.assertEqual(response[0], "200 OK", view)
        page = self.request("view=admin", cookie=cookie)[1]
        self.assertIn("Team accounts", page)
        self.assertIn("Not configured", page)

    def test_client_role_parameter_does_not_grant_permissions(self):
        self.assertEqual(self.request("view=admin&role=admin")[0][0], "303 See Other")
        cookie = self.login()
        self.assertEqual(
            self.request("view=admin&role=admin", cookie=cookie)[0][0], "403 Forbidden"
        )
        self.assertEqual(
            self.request(
                "view=lead-login",
                dict(
                    action="lead-login",
                    role="administrator",
                    csrf=self.app.csrf,
                    password=self.password,
                ),
            )[0][0],
            "401 Unauthorized",
        )

    def test_duplicate_page_arguments_cannot_disclose_results(self):
        with patch.object(
            self.app, "render", return_value=b"PRIVATE STRATEGY"
        ) as render:
            for query in (
                "view=hardware&view=strategy",
                "view=hub&view=runs",
                "view=hardware&view=hardware",
                "view=&view=strategy",
            ):
                response, page = self.request(query)
                self.assertEqual(response[0], "400 Bad Request")
                self.assertNotIn("PRIVATE STRATEGY", page)
            render.assert_not_called()

    def test_csrf_is_session_bound_and_rotates_on_login(self):
        cookie = self.login()
        row = self.gate.session({"HTTP_COOKIE": cookie})
        self.assertNotEqual(row["csrf"], self.app.csrf)
        cookie2 = self.login()
        row2 = self.gate.session({"HTTP_COOKIE": cookie2})
        self.assertNotEqual(row["csrf"], row2["csrf"])
        self.assertEqual(
            self.request(
                "view=strategy", dict(action="new", csrf=row["csrf"]), cookie=cookie2
            )[0][0],
            "403 Forbidden",
        )
        self.assertEqual(
            self.request(
                "view=strategy", dict(action="new", csrf=row2["csrf"]), cookie=cookie2
            )[0][0],
            "303 See Other",
        )

    def test_duplicate_mutation_arguments_are_rejected(self):
        captured = []
        body = ("action=new&action=generate&csrf=" + self.app.csrf).encode()
        env = {
            "HTTP_HOST": self.app.host,
            "PATH_INFO": "/",
            "REQUEST_METHOD": "POST",
            "QUERY_STRING": "view=strategy",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        b"".join(self.gate(env, lambda status, headers: captured.append(status)))
        self.assertEqual(captured, ["403 Forbidden"])

    def test_methods_host_and_reset_of_request_role_are_safe(self):
        for method in ("PUT", "DELETE", "PATCH", "TRACE"):
            self.assertEqual(
                self.request("view=hub", REQUEST_METHOD=method)[0][0],
                "405 Method Not Allowed",
            )
        self.assertEqual(
            self.request("view=hub", HTTP_HOST="evil.example")[0][0], "403 Forbidden"
        )
        cookie = self.login()
        self.request("view=lead", cookie=cookie)
        self.assertFalse(self.app.lead_access)
        self.assertEqual(self.app.access_role, "scout")

    def test_admin_unconfigured_cannot_use_lead_password(self):
        status, _ = self.request(
            "view=lead-login",
            dict(
                action="lead-login",
                role="admin",
                csrf=self.app.csrf,
                password=self.password,
            ),
        )
        self.assertEqual(status[0], "401 Unauthorized")
        self.assertIn("--role admin", self.request("view=lead-login&role=admin")[1])

    def test_development_preview_cannot_expose_saved_results_anonymously(self):
        self.app.preview_only = True
        for view in ("", "view=hub", "view=hardware"):
            self.assertEqual(self.request(view)[0][0], "303 See Other")
