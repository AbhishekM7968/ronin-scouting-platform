"""Presentation-only atlas regressions; no external services or generated strategy."""

import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from competition_setup_view import schedule_label, event_week
from event_catalog import EVENTS
from competition_analysis_view import bar_plot, range_plot
from test_competition_web import schedule


class AtlasPresentationTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.get_event_schedule.return_value = schedule()
        self.backend = CompetitionBackend("unused", client_factory=lambda: self.client)
        self.app = CompetitionApp(self.backend)

    def test_landing_has_real_year_groups_search_and_visual_event_tiles(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            page = self.app.render().decode()
        self.assertEqual(page.count('class="event-tile"'), 4)
        for token in (
            "Filter by year",
            'data-season="2026"',
            'data-season="2025"',
            'data-event-year="2026"',
            "Schedule not checked",
            "not a complete participation timeline",
        ):
            self.assertIn(token, page)
        self.client.get_event_schedule.assert_not_called()

    def test_schedule_status_does_not_infer_an_unchecked_event(self):
        self.assertEqual(schedule_label(self.app, "2026cabl"), "Schedule not checked")
        self.backend.load("2026caoec")
        self.assertEqual(schedule_label(self.app, "2026caoec"), "1 match loaded")
        self.assertEqual(schedule_label(self.app, "2026cabl"), "Schedule not checked")
        self.backend.matches = []
        self.backend.schedule_state = "error"
        self.assertEqual(schedule_label(self.app, "2026caoec"), "Schedule check failed")

    def test_visual_match_card_uses_actual_six_team_roster_and_existing_select_action(
        self,
    ):
        raw = schedule()
        raw[0]["team6"] = {"number": 7447}
        self.client.get_event_schedule.return_value = raw
        self.backend.load("2026caoec")
        page = self.app.render().decode()
        self.assertIn('class="match-card completed"', page)
        self.assertIn('aria-label="Select QM70"', page)
        self.assertIn('name="action" value="select"', page)
        self.assertIn('<mark class="ronin-team">7447</mark>', page)
        self.assertIn("BLUE · OUR ALLIANCE", page)
        self.assertIn('class="compact-match-picker"', page)
        self.assertNotIn("Generate Strategy", page)

    def test_selected_match_card_and_state_filters_are_explicit(self):
        self.backend.load("2026caoec")
        self.backend.select("0")
        page = self.app.render().decode()
        self.assertIn("selected-match-card", page)
        for key in ("all", "pending", "completed", "ronin"):
            self.assertIn('data-match-filter="' + key + '"', page)
        self.assertIn('data-match-state="completed"', page)
        self.assertIn("Completed · rematch test · SELECTED", page)

    def test_typography_has_no_css_text_size_below_fourteen(self):
        css = (Path(__file__).parent / "competition_web.css").read_text()
        sizes = [float(n) for n in re.findall(r"font-size:\s*([0-9.]+)px", css)]
        self.assertTrue(sizes)
        self.assertGreaterEqual(min(sizes), 14)

    def test_chart_labels_are_html_and_do_not_shrink_inside_svg(self):
        metric = {
            "label": "Scoring rate",
            "unit": "fuel/sec",
            "facts": [
                {"team": 1, "alliance": "red", "value": 0},
                {"team": 2, "alliance": "blue", "value": None},
            ],
        }
        plot = bar_plot(metric)
        self.assertIn("<strong>1</strong>", plot)
        self.assertIn('class="metric-value">0', plot)
        self.assertIn("Unavailable", plot)
        self.assertNotIn("<text", plot)

    def test_disagreement_range_keeps_fractional_endpoints_and_raw_values(self):
        conflict = {
            "min": 1.1,
            "max": 1.2,
            "observations": [
                {"observation": 1, "value": 1.1},
                {"observation": 2, "value": 1.2},
            ],
        }
        plot = range_plot(conflict)
        self.assertIn('cx="40.0"', plot)
        self.assertIn('cx="600.0"', plot)
        self.assertIn("Observation 1: 1.1", plot)
        self.assertIn("Observation 2: 1.2", plot)
        self.assertIn('class="range-endpoints"', plot)

    def test_calendar_highlights_only_verified_event_dates(self):
        week = event_week(EVENTS[0])
        self.assertEqual(week.count('class="week-day event-day"'), 3)
        for day in ("2026-10-30", "2026-10-31", "2026-11-01"):
            self.assertIn(day + " event date", week)
        self.assertIn("not match times", week)
        self.assertNotIn("event-day", event_week(EVENTS[1]))
