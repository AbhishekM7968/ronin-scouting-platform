"""Offline member/lead navigation, local links, and the complete CSV review flow."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend

CSV = "Team,Year,Event,Observed,Source,Scout,Mechanism,Hopper\n99991,2026,demo-event,2026-10-30,Direct pit observation,Demo scout,Hybrid,0\n"


class ScoutRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.b = CompetitionBackend(self.root / "runs")
        self.app = CompetitionApp(
            self.b,
            recent_path=self.root / "recent.json",
            hardware_path=self.root / "hardware.sqlite3",
            scout_links_path=self.root / "links.json",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def request(self, query="", values=None, **extra):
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
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            page = b"".join(
                self.app(env, lambda s, h: out.append((s, dict(h))))
            ).decode()
        return out[0], page

    def post(self, action, query="view=review", **values):
        return self.request(query, dict(action=action, csrf=self.app.csrf, **values))

    def import_csv(self):
        self.post("review-preview", csv_text=CSV)
        return self.post(
            "review-import",
            map_team="Team",
            map_season="Year",
            map_event="Event",
            map_observed_at="Observed",
            map_source="Source",
            map_scout="Scout",
            map_mechanism="Mechanism",
            map_hopper="Hopper",
        )

    def stage_research_fixture(self):
        return self.app.review_queue.stage_csv(
            CSV.replace(
                "Direct pit observation", "Published source: https://example.org/robot"
            ),
            {
                "team": "Team",
                "season": "Year",
                "event": "Event",
                "observed_at": "Observed",
                "source": "Source",
                "scout": "Scout",
                "mechanism": "Mechanism",
                "hopper": "Hopper",
            },
        )

    def test_default_entry_is_member_hub_not_strategy(self):
        status, page = self.request()
        self.assertEqual(status[0], "200 OK")
        self.assertIn("<h1>Scout Hub</h1>", page)
        self.assertIn("Open Pit Scouting Form", page)
        self.assertIn("Get Lovat Collection app", page)
        self.assertNotIn("Generate Strategy", page)
        self.assertNotIn("Input-token budget", page)
        self.assertIn("Form not configured", page)

    def test_all_workspaces_have_direct_shared_navigation(self):
        from app_navigation import DESTINATIONS

        for view, _ in DESTINATIONS:
            status, page = self.request("view=" + view)
            self.assertEqual(status[0], "200 OK", view)
            self.assertIn('aria-label="Main navigation"', page)
            for destination, label in (
                DESTINATIONS
                if view not in ("hub", "hardware")
                else (
                    ("hub", "Scout Hub"),
                    ("hardware", "Robot Profiles"),
                    ("lead", "Lead Tools"),
                )
            ):
                self.assertIn('href="/?view=' + destination + '"', page)
            self.assertIn('href="/?view=' + view + '" aria-current="page"', page)

    def test_member_navigation_does_not_offer_lead_strategy_tools(self):
        page = self.request("view=hub")[1]
        for destination in ("strategy", "runs"):
            self.assertNotIn('href="/?view=' + destination + '"', page)
        self.assertIn('href="/?view=lead"', page)
        self.assertIn('href="/?view=hardware"', page)

    def test_admin_returns_to_simple_scout_navigation_without_losing_lead_access(self):
        from app_navigation import app_navigation

        hub = app_navigation("hub", "admin")
        self.assertIn('href="/?view=lead"', hub)
        self.assertNotIn('href="/?view=admin"', hub)
        self.assertNotIn('href="/?view=strategy"', hub)
        lead = app_navigation("lead", "admin")
        self.assertIn('href="/?view=admin"', lead)
        self.assertIn('href="/?view=strategy"', lead)

    def test_lead_workspace_buttons_and_hardware_boundary_are_clear(self):
        page = self.request("view=lead")[1]
        for label in (
            "Open pit reports",
            "Open Strategy Center",
            "Find a robot",
            "View coverage",
            "Manage links",
            "Not connected yet:",
            "does not add it to the AI request",
            "Access and session details",
        ):
            self.assertIn(label, page)
        self.assertNotIn('class="lead-tool-list"', page)

    def test_explicit_strategy_and_post_stay_in_strategy_center(self):
        self.assertIn("Prepare the next match", self.request("view=strategy")[1])
        status, _ = self.post("new", query="view=strategy")
        self.assertEqual(status[1]["Location"], "/?view=strategy")

    def test_lead_navigation_is_not_misrepresented_as_security(self):
        page = self.request("view=lead")[1]
        for label in (
            "Pit reports",
            "Scouting coverage",
            "Robot profiles",
            "Strategy Center",
            "not authenticate",
        ):
            self.assertIn(label, page)
        self.assertNotIn("role=admin", page)

    def test_context_is_not_an_assignment_or_prefill(self):
        page = self.request("view=hub&event=2026caoec&match=QM8&robot=99991")[1]
        self.assertIn("QM8", page)
        self.assertIn("99991", page)
        self.assertIn("not a task assignment", page)
        self.assertIn("No scouting assignment is loaded", page)
        self.assertNotIn("?entry.", page)
        self.assertNotIn("&amp;entry.", page)
        self.assertIsNone(self.b.event)

    def test_context_never_claims_submission_and_uses_official_collection_page(self):
        page = self.request()[1]
        self.assertIn("https://lovat.app/collection/download", page)
        self.assertIn("download page", page)
        self.assertIn("cannot confirm an external submission", page)
        self.assertNotIn("https://dashboard.lovat.app/", page)

    def test_config_save_reload_invalid_edit_and_google_unconfigured(self):
        self.post(
            "scout-links-save",
            query="view=scout-settings",
            pit_url="https://forms.gle/fictionalTestOnly",
            lovat_url="https://lovat.app/collection/download",
        )
        self.assertIn("https://forms.gle/fictionalTestOnly", self.request()[1])
        previous = self.app.scout_links.path.read_bytes()
        self.post(
            "scout-links-save",
            query="view=scout-settings",
            pit_url="https://docs.google.com/forms/d/test/edit",
            lovat_url="https://lovat.app/collection/download",
        )
        self.assertEqual(previous, self.app.scout_links.path.read_bytes())

    def test_config_and_import_require_csrf_and_origin(self):
        status, _ = self.request(
            "view=scout-settings",
            {"action": "scout-links-save", "pit_url": "https://forms.gle/Test"},
        )
        self.assertEqual(status[0], "403 Forbidden")
        status, _ = self.request(
            "view=review",
            {"action": "review-preview", "csrf": self.app.csrf},
            HTTP_ORIGIN="https://foreign.invalid",
        )
        self.assertEqual(status[0], "403 Forbidden")
        self.assertFalse(self.app.hardware.path.exists())

    def test_csv_wide_mapping_queues_unverified_pit_reports_and_preserves_original(
        self,
    ):
        self.import_csv()
        items = self.app.review_queue.list_items()
        self.assertEqual(len(items), 2)
        self.assertTrue(all(i["state"] == "unverified" for i in items))
        self.assertEqual(items[0]["originalRow"]["Team"], "99991")
        self.assertEqual(
            len(self.app.hardware.read_profile(99991, 2026, "demo-event")["history"]), 0
        )
        page = self.request("view=review")[1]
        self.assertIn("hybrid", page.lower())
        self.assertIn("Original response", page)

    def test_research_approval_requires_explicit_source_confirmation_and_reviewer(self):
        self.stage_research_fixture()
        item = self.app.review_queue.list_items()[0]
        self.post(
            "review-decision", item=item["itemId"], decision="approve", reviewer="Lead"
        )
        self.assertEqual(self.app.review_queue.list_items()[0]["state"], "unverified")
        self.post(
            "review-decision",
            item=item["itemId"],
            decision="approve",
            reviewer="Lead",
            review_confirmed="yes",
        )
        history = self.app.hardware.read_profile(99991, 2026, "demo-event")["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["status"], "confirmed")
        self.post(
            "review-decision",
            item=item["itemId"],
            decision="approve",
            reviewer="Lead",
            review_confirmed="yes",
        )
        self.assertEqual(
            len(self.app.hardware.read_profile(99991, 2026, "demo-event")["history"]), 1
        )

    def test_research_duplicate_skip_and_reject_clarify_have_no_hardware_effect(self):
        self.stage_research_fixture()
        self.stage_research_fixture()
        items = self.app.review_queue.list_items()
        self.assertEqual(len(items), 2)
        self.post(
            "review-decision",
            item=items[0]["itemId"],
            decision="clarify",
            reviewer="Lead",
        )
        self.assertIn("no message was sent", self.request("view=review")[1])
        self.post(
            "review-decision",
            item=items[1]["itemId"],
            decision="reject",
            reviewer="Lead",
        )
        self.assertEqual(
            self.app.hardware.read_profile(99991, 2026, "demo-event")["history"], []
        )

    def test_workflows_leave_prepared_paid_request_unchanged(self):
        prepared = {"requestSha256": "unchanged"}
        self.b.prepared = prepared
        with (
            patch.object(self.b, "generate") as paid,
            patch.object(self.b, "prepare") as prepare,
        ):
            self.import_csv()
            self.request("view=hub")
            paid.assert_not_called()
            prepare.assert_not_called()
        self.assertIs(self.b.prepared, prepared)

    def test_large_csv_only_accepted_on_review_route(self):
        csv = "Team,Year,Field,Value,Source,Date\n" + (
            "99991,2026,mechanism,shooter,Fixture,2026-10-30\n" * 200
        )
        self.assertGreater(len(urlencode({"csv_text": csv})), 8192)
        self.post("review-preview", csv_text=csv)
        self.assertIsNotNone(self.app.import_draft)
        self.assertEqual(len(self.app.import_draft["text"]), len(csv))

    def test_empty_coverage_is_actionable_without_fetch(self):
        page = self.request("view=coverage")[1]
        self.assertIn("No match coverage is loaded", page)
        self.assertIn("No paid generation is needed", page)

    def test_google_connection_setup_readonly_and_csrf_protected(self):
        status, page = self.request("view=connections")
        self.assertEqual(status[0], "200 OK")
        self.assertIn("unverified observations", page)
        self.assertIn("read-only Sheets access", page)
        with patch.object(self.app.pit_sync, "preview") as preview:
            status, _ = self.request(
                "view=connections",
                dict(
                    action="sheet-preview",
                    csrf="bad",
                    sheet_url="anything",
                    sheet_tab="Tab",
                ),
            )
            self.assertEqual(status[0], "403 Forbidden")
            preview.assert_not_called()

    def test_sheet_preview_and_config_never_call_strategy(self):
        draft = {
            "text": "Team,Year,Date,Mechanism\n",
            "headers": ["Team", "Year", "Date", "Mechanism"],
        }
        url = (
            "https://docs.google.com/spreadsheets/d/FictionalSheetForOfflineTests/edit"
        )
        with (
            patch.object(self.app.pit_sync, "preview", return_value=draft),
            patch.object(self.b, "generate") as paid,
        ):
            self.post(
                "sheet-preview",
                query="view=connections",
                sheet_url=url,
                sheet_tab="Tab",
            )
            status, _ = self.post(
                "sheet-save",
                query="view=connections",
                sheet_url=url,
                sheet_tab="Tab",
                map_team="Team",
                map_season="Year",
                map_observed_at="Date",
                map_mechanism="Mechanism",
            )
            self.assertEqual(status[0], "303 See Other")
            paid.assert_not_called()
            self.assertFalse(self.app.pit_sync.config()["enabled"])

    def test_verified_pending_headers_are_visible_but_cannot_enable_sync_before_app_access(
        self,
    ):
        import json

        self.app.pit_sync.root.mkdir(parents=True, exist_ok=True)
        pending = {
            "sheetUrl": "https://docs.google.com/spreadsheets/d/FictionalNewResponseSheet/edit",
            "tab": "New Responses",
            "headers": ["Team Number", "Drivebase Type"],
            "mapping": {"team": "Team Number", "drivetrain": "Drivebase Type"},
            "defaults": {"season": "2026"},
        }
        (self.app.pit_sync.root / "sheet_pending.json").write_text(json.dumps(pending))
        status, page = self.request("view=connections")
        self.assertEqual(status[0], "200 OK")
        self.assertIn("New Responses", page)
        self.assertIn('value="Drivebase Type" selected', page)
        self.assertIn("disabled>Save connection and mappings", page)
        self.assertIsNone(self.app.pit_sync.config())
