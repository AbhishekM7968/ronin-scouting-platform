"""Real local password gate around owner-isolated workspaces; no external calls."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlencode
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from lead_auth import LeadGate, set_password
from platform_store import PlatformStore
from workspace_web import WorkspaceRouter


class LocalGateIntegrationTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.core = CompetitionApp(
            CompetitionBackend(root / "runs"),
            hardware_path=root / "hardware.sqlite3",
            recent_path=root / "recent.json",
        )
        self.store = PlatformStore(root / "platform.sqlite3")
        self.router = WorkspaceRouter(self.core, self.store)
        self.gate = LeadGate(
            self.router, root / "lead.json", admin_path=root / "admin.json"
        )
        set_password(root / "lead.json", "fixture-lead-password")
        set_password(root / "admin.json", "fixture-admin-password")

    def request(self, query="", data=None, cookie=""):
        body = urlencode(data or {}).encode()
        captured = []
        env = {
            "HTTP_HOST": self.core.host,
            "PATH_INFO": "/",
            "QUERY_STRING": query,
            "REQUEST_METHOD": "POST" if data else "GET",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
            "HTTP_COOKIE": cookie,
        }
        with patch(
            "socket.socket.connect",
            side_effect=AssertionError("External connection forbidden"),
        ):
            page = b"".join(
                self.gate(
                    env, lambda status, headers: captured.append((status, headers))
                )
            ).decode()
        return captured[0], page

    def test_lead_login_workspace_and_admin_denial(self):
        result, _ = self.request(
            "view=lead-login",
            {
                "action": "lead-login",
                "csrf": self.router.csrf,
                "password": "fixture-lead-password",
            },
        )
        auth = next(v for k, v in result[1] if k == "Set-Cookie").split(";")[0]
        result, page = self.request("view=lead", cookie=auth)
        self.assertEqual(result[0], "200 OK")
        self.assertIn("Scouting lead", page)
        self.assertTrue(
            any(k == "Set-Cookie" and "ronin_work_" in v for k, v in result[1])
        )
        self.assertEqual(self.request("view=admin", cookie=auth)[0][0], "403 Forbidden")

    def test_admin_login_opens_local_member_management(self):
        result, _ = self.request(
            "view=lead-login",
            {
                "action": "lead-login",
                "role": "admin",
                "csrf": self.router.csrf,
                "password": "fixture-admin-password",
            },
        )
        auth = next(v for k, v in result[1] if k == "Set-Cookie").split(";")[0]
        result, page = self.request("view=admin", cookie=auth)
        self.assertEqual(result[0], "200 OK")
        self.assertIn("Member access", page)
