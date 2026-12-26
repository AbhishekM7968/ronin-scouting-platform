"""Offline event catalog and setup workflow tests; never contact scouting or AI."""

from datetime import date
import io
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend, CompetitionError, match_choices
from event_catalog import EVENTS, catalog_events, event_status
from lovat_client import LovatAPIError
from test_competition_web import schedule


class CatalogTests(unittest.TestCase):
    def test_only_four_verified_catalog_keys_no_participation_claim(self):
        self.assertEqual(
            {e["key"] for e in EVENTS},
            {"2026cabl", "2026caoec", "2026casgv", "2025cabl"},
        )
        self.assertTrue(all("participation" not in e for e in EVENTS))

    def test_official_dates_control_status_with_no_inferred_dates(self):
        beach = EVENTS[0]
        self.assertEqual(event_status(beach, date(2026, 10, 14)), "Upcoming event")
        self.assertEqual(event_status(beach, date(2026, 10, 30)), "Event dates active")
        self.assertEqual(event_status(beach, date(2026, 11, 1)), "Event dates active")
        self.assertEqual(event_status(beach, date(2026, 11, 2)), "Past event")
        self.assertEqual(
            event_status(EVENTS[1], date(2026, 10, 14)), "Historical source"
        )

    def test_upcoming_precedes_recent_then_recent_order(self):
        rows = catalog_events(["2025cabl", "2026caoec"], date(2026, 10, 14))
        self.assertEqual(
            [e["key"] for e in rows[:3]], ["2026cabl", "2025cabl", "2026caoec"]
        )

    def test_unknown_saved_key_has_no_invented_name_year_or_date(self):
        row = next(
            e
            for e in catalog_events(["otherEvent"], date(2026, 10, 14))
            if e["key"] == "otherEvent"
        )
        self.assertEqual(row["name"], "Saved event")
        self.assertIsNone(row["year"])
        self.assertNotIn("dates", row)
        self.assertNotIn("/invalid", [e["key"] for e in catalog_events(["/invalid"])])


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.get_event_schedule.return_value = schedule()
        self.b = CompetitionBackend(Path("unused"), client_factory=lambda: self.client)
        self.app = CompetitionApp(self.b)

    def post(self, **values):
        body = urlencode(dict(values, csrf=self.app.csrf)).encode()
        env = {
            "HTTP_HOST": self.app.host,
            "PATH_INFO": "/",
            "REQUEST_METHOD": "POST",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        status = []
        list(self.app(env, lambda s, h: status.append(s)))
        self.assertEqual(status, ["303 See Other"])

    def test_landing_is_named_searchable_and_manual_key_is_secondary(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            page = self.app.render().decode()
        self.assertIn("Prepare the next match", page)
        self.assertIn("Beach Blitz", page)
        self.assertIn("Orange County", page)
        self.assertIn('id="event-search"', page)
        self.assertLess(
            page.index('class="event-opening atlas-opening"'),
            page.index("Enter another event key"),
        )
        self.assertIn('<details class="manual-event">', page)
        self.assertIn("not a complete Ronin participation history", page)
        self.client.get_event_schedule.assert_not_called()

    def test_event_click_uses_only_existing_schedule_action(self):
        with patch("competition_web_backend.generate_combined_strategy") as paid:
            self.post(action="load", event="2026caoec")
        self.client.get_event_schedule.assert_called_once_with("2026caoec")
        paid.assert_not_called()
        self.assertIsNone(self.b.prepared)

    def test_empty_schedule_is_actionable_without_empty_match_dropdown(self):
        self.client.get_event_schedule.return_value = []
        self.post(action="load", event="2026cabl")
        page = self.app.render().decode()
        self.assertIn("Schedule not available yet", page)
        self.assertIn("Refresh schedule", page)
        self.assertNotIn('id="match"', page)
        self.assertNotIn("Generate Strategy", page)

    def test_connection_error_is_not_claimed_to_be_unpublished_schedule(self):
        self.client.get_event_schedule.side_effect = LovatAPIError("Lovat HTTP 401")
        self.post(action="load", event="2026cabl")
        page = self.app.render().decode()
        self.assertIn("Schedule could not be loaded", page)
        self.assertNotIn("Schedule not available yet", page)
        self.assertIn("401", page)

    def test_schedule_status_distinguishes_false_true_and_unknown(self):
        raw = schedule() * 3
        raw = [dict(row) for row in raw]
        raw[0]["finished"] = True
        raw[1]["finished"] = False
        raw[2].pop("finished")
        self.assertEqual(
            [m["scheduleStatus"] for m in match_choices(raw)],
            ["completed", "pending", "unknown"],
        )

    def test_match_selection_groups_status_and_auto_preview_has_no_paid_action(self):
        self.b.load("2026caoec")
        page = self.app.render().decode()
        self.assertIn("Completed · hypothetical rematch tests", page)
        self.assertIn("data-select-match", page)
        self.post(action="select", match="0")
        page = self.app.render().decode()
        self.assertIn('aria-label="red alliance"', page)
        self.assertIn('aria-label="blue alliance"', page)
        self.assertNotIn("Generate Strategy", page)

    def test_ronin_alliance_is_prefilled_from_actual_selected_roster(self):
        raw = schedule()
        raw[0]["team6"] = {"number": 7447}
        self.client.get_event_schedule.return_value = raw
        self.b.load("2026caoec")
        self.b.select("0")
        page = self.app.render().decode()
        blue = page.split('aria-label="blue alliance"')[1].split("</section>")[0]
        self.assertIn("OUR ALLIANCE", blue)
        self.assertIn('<option value="blue" selected>', page)

    def test_refresh_reuses_load_and_invalidates_previous_selection(self):
        self.b.load("2026caoec")
        self.b.select("0")
        self.b.prepared = {"requestSha256": "old"}
        self.post(action="load", event="2026caoec")
        self.assertIsNone(self.b.prepared)
        self.assertIsNone(self.b.selected)
        self.assertEqual(self.client.get_event_schedule.call_count, 2)
