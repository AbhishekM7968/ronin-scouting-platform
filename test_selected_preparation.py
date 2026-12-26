"""Offline selected-match presentation and unchanged preparation boundary."""

import unittest
from unittest.mock import Mock, patch
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from test_competition_web import schedule


class SelectedPreparationTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.get_event_schedule.return_value = schedule()
        self.b = CompetitionBackend("unused", client_factory=lambda: self.client)
        self.b.load("2025cabl")
        self.b.select("0")
        self.app = CompetitionApp(self.b)

    def page(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            return self.app.render().decode()

    def test_actual_match_is_hero_with_versus_and_six_roster_numbers(self):
        page = self.page()
        self.assertTrue("2025 Beach Blitz · QM70" in page)
        self.assertTrue('class="match-hero"' in page)
        self.assertEqual(page.count('class="hero-team"'), 6)
        self.assertTrue('class="match-versus"' in page)
        self.assertEqual(page.count('id="alliance"'), 1)

    def test_preparation_is_single_existing_action_without_paid_generation(self):
        page = self.page()
        self.assertEqual(page.count('name="action" value="prepare"'), 1)
        self.assertTrue('name="budget" type="number" value="200000"' in page)
        self.assertTrue("No paid generation during this step" in page)
        self.assertFalse('name="action" value="generate"' in page)
        self.assertTrue("Prepare Strategy" in page)

    def test_readiness_and_steps_are_planned_not_fake_completion(self):
        page = self.page()
        self.assertTrue('data-readiness="unestablished"' in page)
        self.assertTrue("strategy evidence checked after generation" in page)
        self.assertTrue("Six robots in this matchup" in page)
        self.assertTrue("Historical + current-event scouting" in page)
        self.assertTrue('class="preparation-loading" hidden' in page)
        self.assertTrue("if(action==='prepare')" in page)

    def test_scenario_without_ronin_is_explicit_and_alliance_can_be_selected(self):
        page = self.page()
        self.assertTrue("7447 is not in this matchup" in page)
        self.assertTrue('<option value="red" selected>' in page)
        self.assertTrue("Our alliance" in page)

    def test_ronin_alliance_matches_roster_and_existing_update_hook(self):
        raw = schedule()
        raw[0]["team6"] = {"number": 7447}
        self.client.get_event_schedule.return_value = raw
        self.b.load("2025cabl")
        self.b.select("0")
        page = self.page()
        blue = page.split('aria-label="blue alliance"')[1].split("</section>")[0]
        self.assertTrue("OUR ALLIANCE" in blue)
        self.assertTrue('<option value="blue" selected>' in page)
        self.assertTrue(".selected-match ." in page)

    def test_field_motif_is_season_specific_and_watermark_is_removed(self):
        page = self.page()
        self.assertFalse('class="prep-field"' in page)
        self.b.event = "2026casan1"
        self.assertIn('preserveAspectRatio="xMidYMid meet"', self.page())
        self.assertIn("four bumps, four trenches", self.page())
        self.assertNotIn('class="match-watermark"', page)
        self.assertFalse("QM1</span>" in page)

    def test_failed_preparation_does_not_imply_data_ready(self):
        self.app.message = "Preflight blocked. No paid call made."
        self.assertTrue('data-readiness="unestablished"' in self.page())
        self.assertTrue("Preflight blocked" in self.page())
