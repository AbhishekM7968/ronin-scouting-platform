"""Team bubble navigation and opponent wording are presentation-only."""

from copy import deepcopy
import unittest
from competition_web_view import alliances
from competition_results_view import focus_workspace, opponent_explanation
import test_results_workstation


class TeamBubbleTests(unittest.TestCase):
    def test_review_bubbles_link_to_coverage_for_exact_teams(self):
        page = alliances(
            [3295, 115, 4414], [4984, 8521, 3476], "blue", inspect_coverage=True
        )
        self.assertEqual(page.count('class="team-bubble"'), 6)
        for team in (3295, 115, 4414, 4984, 8521, 3476):
            self.assertIn(f'href="#coverage-team-{team}"', page)
        self.assertNotIn('aria-hidden="true">/</span>', page)
        self.assertIn("OUR ALLIANCE", page)

    def test_other_rosters_do_not_link_to_absent_coverage(self):
        page = alliances([1, 2, 3], [4, 5, 6])
        self.assertNotIn('href="#coverage-team-', page)
        self.assertEqual(page.count('<span class="team-bubble">'), 6)

    def test_only_narrow_unestablished_response_wording_changes(self):
        original = "Scoring comparison; response beyond maintaining Blue scoring flow is unestablished."
        shown = opponent_explanation(original)
        self.assertIn(
            "no separate response is specified beyond maintaining Blue scoring flow.",
            shown,
        )
        self.assertEqual(
            opponent_explanation("Climb capability is unestablished."),
            "Climb capability is unestablished.",
        )

    def test_opponent_label_does_not_mutate_calibrated_summary_or_strategy(self):
        fixture = test_results_workstation.ResultsWorkstationTests()
        fixture.setUp()
        brief, data, summaries = fixture.data()
        original = deepcopy((data, summaries))
        page = focus_workspace(data, summaries, "overview")
        self.assertIn("Opponent to watch", page)
        self.assertNotIn("Strategy-identified", page)
        self.assertEqual((data, summaries), original)
