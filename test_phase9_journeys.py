"""Full local HTTP-role workflows against synthetic fixtures; no data API calls."""

from copy import deepcopy
from hashlib import sha256
from html.parser import HTMLParser
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import urlencode
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from lead_auth import LeadGate, set_password
from pwa import PWA

TEST_LEAD = "local-fixture-lead-password"
TEST_ADMIN = "local-fixture-admin-password"


def fixture_platform(root, port=8780):
    """Disposable browser harness. Synthetic values are never live cost/coverage proof."""
    from test_combined_llm_payload import package_fixture

    class FixtureBackend(CompetitionBackend):
        def load(self, event):
            self.event = event
            self.schedule_state = "available"
            self.selected = None
            self.prepared = None
            payload = package_fixture()["payload"]
            self.matches = [
                {
                    "id": "0",
                    "number": 70,
                    "prefix": "QM",
                    "label": "QM70",
                    "red": [int(t) for t in payload["red"]],
                    "blue": [int(t) for t in payload["blue"]],
                    "finished": True,
                    "scheduleStatus": "completed",
                }
            ]

        def prepare(self, alliance, budget):
            if not self.selected or alliance not in ("red", "blue"):
                raise ValueError()
            package = package_fixture()
            package["payload"]["matchContext"]["ourAlliance"] = alliance
            self.prepared = {
                "requestSha256": "offline-fixture-only",
                "package": package,
                "blockers": [],
                "request": {"model": "gpt-5.6-terra", "max_output_tokens": 8000},
                "measurements": {"estimatedInput": {"tokens": 12345, "bytes": 56000}},
            }

        def generate(self):
            raise AssertionError("Paid generation disabled in test harness.")

    root = Path(root)
    offline_client = Mock()
    offline_client.get_team_analysis.return_value = {}
    backend = FixtureBackend(root / "runs", client_factory=lambda: offline_client)
    catalog = Mock()
    catalog.title.side_effect = (
        lambda key: "Orange County 2026" if key == "2026caoec" else key
    )
    catalog.events.return_value = []
    catalog.error = ""
    # Use the normal catalog presentation without refreshing any remote source.
    from lovat_event_catalog import LovatEventCatalog

    catalog = LovatEventCatalog(root / "events.json", backend.client_factory)
    app = CompetitionApp(
        backend,
        port,
        root / "recent.json",
        catalog,
        root / "hardware.sqlite3",
        root / "links.json",
    )
    app.message = "OFFLINE TEST — synthetic scouting and illustrative token/cost values. Generation is disabled."
    app.scout_links.save(
        "https://docs.google.com/forms/d/e/test-fixture/viewform",
        "https://lovat.app/collection/download",
    )
    set_password(root / "lead.json", TEST_LEAD)
    set_password(root / "admin.json", TEST_ADMIN)
    gate = LeadGate(app, root / "lead.json", admin_path=root / "admin.json")
    return app, gate, PWA(gate, host=app.host)


class FormValues(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.values = {}
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        row = dict(attrs)
        if tag == "input" and row.get("name"):
            self.values[row["name"]] = row.get("value", "")


class PlatformJourneys(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app, self.gate, self.web = fixture_platform(self.tmp.name)
        self.cookie = ""

    def request(self, query="", values=None):
        body = urlencode(values or {}).encode()
        captured = []
        env = {
            "HTTP_HOST": self.app.host,
            "PATH_INFO": "/",
            "QUERY_STRING": query,
            "REQUEST_METHOD": "POST" if values is not None else "GET",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
            "HTTP_COOKIE": self.cookie,
        }
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            data = b"".join(
                self.web(
                    env,
                    lambda status, headers: captured.append((status, dict(headers))),
                )
            ).decode()
        return captured[0], data

    def login(self, role="lead"):
        _, page = self.request("view=lead-login&role=" + role)
        csrf = FormValues(page).values["csrf"]
        response, _ = self.request(
            "view=lead-login",
            {
                "action": "lead-login",
                "role": role,
                "password": TEST_ADMIN if role == "admin" else TEST_LEAD,
                "csrf": csrf,
            },
        )
        self.assertEqual(response[0], "303 See Other")
        self.cookie = response[1]["Set-Cookie"].split(";")[0]

    def post(self, action, query="view=strategy", **values):
        _, page = self.request(query)
        csrf = (
            FormValues(page).values.get("csrf")
            or self.gate.session({"HTTP_COOKIE": self.cookie})["csrf"]
        )
        return self.request(query, dict(action=action, csrf=csrf, **values))

    def test_scout_entry_external_links_return_navigation_and_unconfigured(self):
        response, page = self.request()
        self.assertEqual(response[0], "200 OK")
        self.assertIn("Scout Hub", page)
        self.assertIn("test-fixture/viewform", page)
        self.assertIn("https://lovat.app/collection/download", page)
        self.assertIn("cannot confirm an external submission", page)
        self.assertNotIn(">Strategy Center</a>", page)
        self.app.scout_links.save("", "")
        page = self.request()[1]
        self.assertIn("Form not configured", page)

    def test_lead_complete_event_match_preflight_flow_stops_before_generation(self):
        self.login()
        self.assertIn("Strategy Center", self.request("view=lead")[1])
        self.post("load", event="2026caoec")
        self.assertEqual(len(self.app.backend.matches), 1)
        self.post("select", match="0")
        page = self.request("view=strategy")[1]
        for team in (
            self.app.backend.selected["red"] + self.app.backend.selected["blue"]
        ):
            self.assertIn(str(team), page)
        self.post("prepare", alliance="red", budget="200000")
        page = self.request("view=strategy")[1]
        self.assertIn("12345 approximate input tokens", page)
        self.assertIn("I approve one paid call", page)
        self.assertIn("Not a guaranteed spending cap", page)
        self.assertIsNone(self.app.backend.result)

    def test_hardware_review_persistence_and_public_readback(self):
        self.login()
        self.post(
            "hardware-save",
            query="view=hardware",
            team="99991",
            season="2026",
            field="mechanism",
            value="shooter",
            status="unverified",
            source="Synthetic direct pit observation",
            observed_at="2026-10-30",
            scout="Fixture",
        )
        profile = self.app.hardware.read_profile(99991, 2026)
        self.assertNotEqual(profile["fields"]["mechanism"]["status"], "confirmed")
        original = profile["history"][0]
        self.post(
            "hardware-save",
            query="view=hardware",
            team="99991",
            season="2026",
            field="mechanism",
            value="shooter",
            status="confirmed",
            source="Lead confirmed original pit observation",
            observed_at="2026-10-30",
            scout="FixtureLead",
            supersedes=original["claimId"],
        )
        self.assertEqual(
            self.app.hardware.read_profile(99991, 2026)["fields"]["mechanism"]["value"],
            "shooter",
        )
        self.assertEqual(len(self.app.hardware.read_profile(99991, 2026)["history"]), 2)
        self.cookie = ""
        page = self.request("view=hardware&team=99991&season=2026")[1]
        self.assertIn("Shooter", page)
        self.assertNotIn('value="hardware-save"', page)

    def test_unauthorized_paid_and_hardware_requests_are_rejected(self):
        for action in ("prepare", "generate", "hardware-save", "scout-links-save"):
            response, _ = self.request(
                "view=strategy", dict(action=action, csrf=self.app.csrf, consent="yes")
            )
            self.assertEqual(response[0], "403 Forbidden")
        self.assertIsNone(self.app.backend.prepared)

    def test_admin_can_configure_links_lead_cannot(self):
        self.login("admin")
        response, _ = self.post(
            "scout-links-save", query="view=scout-settings", pit_url="", lovat_url=""
        )
        self.assertEqual(response[0], "303 See Other")
        self.assertIsNone(self.app.scout_links.get()["pitFormUrl"])
        self.cookie = ""
        self.login("lead")
        self.assertEqual(self.request("view=scout-settings")[0][0], "403 Forbidden")

    def test_protected_pages_are_no_store_and_keep_nonce_after_pwa_injection(self):
        self.login()
        response, page = self.request("view=strategy")
        self.assertEqual(response[1]["Cache-Control"], "no-store")
        self.assertIn("'nonce-", response[1]["Content-Security-Policy"])
        self.assertIn("/manifest.webmanifest", page)
        self.assertNotIn(TEST_LEAD, page)
