"""Offline request-review boundary: no payment, networking or credential exposure."""

import os
from pathlib import Path
import unittest
from unittest.mock import patch
from html.parser import HTMLParser

from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend, match_choices
from competition_review_view import request_review, workflow_steps
from test_competition_web import schedule


class Controls(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.buttons = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "button":
            self.buttons.append(dict(attrs))


class RequestReviewTests(unittest.TestCase):
    def setUp(self):
        self.backend = CompetitionBackend(Path("unused"))
        self.backend.event = "2026caoec"
        self.backend.matches = match_choices(schedule())
        self.backend.select("0")
        self.backend.prepared = {
            "requestSha256": "reviewed-request",
            "request": {"max_output_tokens": 8000},
        }
        self.app = CompetitionApp(self.backend)
        self.review = {
            "alliance": "blue",
            "red": ["1", "2", "3"],
            "blue": ["4", "5", "6"],
            "costAllowanceUSD": 0.427,
            "tokens": 12345,
            "bytes": 56000,
            "warnings": ["Historical and event scouting may overlap."],
            "coverage": {
                str(t): {
                    "state": "partial" if t == 4 else "available",
                    "counts": {
                        "matchesWithReports": 12,
                        "retainedReportObjects": 20,
                        "unresolvedMatchEntries": 2 if t == 4 else 0,
                    },
                }
                for t in range(1, 7)
            },
        }

    def render(self, key=""):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": key}),
            patch("socket.socket.connect", side_effect=AssertionError("No network")),
        ):
            return request_review(self.app, self.review)

    def test_missing_key_blocks_control_and_explains_recovery(self):
        page = self.render()
        button = next(b for b in Controls(page).buttons if b.get("class") == "generate")
        self.assertIn("disabled", button)
        self.assertEqual(button["data-credential-ready"], "false")
        self.assertIn("OpenAI key: not configured", page)
        self.assertIn("Ask an administrator to configure the server key", page)
        self.assertIn("No automatic retry", page)

    def test_staging_disabled_is_explained_even_if_key_exists(self):
        self.app.paid_disabled = True
        self.app.can_generate = False
        page = self.render("test-only-secret-do-not-render")
        self.assertIn("AI generation is disabled for staging.", page)
        self.assertNotIn("test-only-secret-do-not-render", page)
        self.assertIn(
            "disabled",
            next(b for b in Controls(page).buttons if b.get("class") == "generate"),
        )

    def test_configured_key_is_never_serialized_or_claimed_valid(self):
        page = self.render("test-only-secret-do-not-render")
        self.assertNotIn("test-only-secret-do-not-render", page)
        self.assertNotIn("Authorization", page)
        self.assertIn("OpenAI key: configured", page)
        self.assertIn("billing have not been tested", page)
        self.assertIn('name="request" value="reviewed-request"', page)
        self.assertIn('name="consent" value="yes" required', page)

    def test_coverage_counts_partial_states_and_unknown_remain_literal(self):
        page = self.render()
        self.assertIn("<span>across 12 matches</span>", page)
        self.assertIn("<strong>20 scout reports</strong>", page)
        self.assertIn("2 unresolved schedule entries", page)
        self.assertIn('data-state="partial"', page)
        self.assertNotIn("confidence score", page)
        self.review["coverage"]["1"]["counts"] = {}
        self.assertIn("<span>across Unknown matches</span>", self.render())

    def test_review_is_presentation_only_and_keeps_estimate_caveats(self):
        prepared = self.backend.prepared.copy()
        page = self.render()
        self.assertEqual(self.backend.prepared, prepared)
        self.assertIn("$0.427", page)
        self.assertIn("Not a guaranteed spending cap", page)
        self.assertIn("12345 approximate input tokens", page)
        self.assertLess(
            page.index("Scouting for all six"),
            page.index("Generate this match strategy"),
        )

    def test_usable_content_counts_and_historical_source_scope_are_visible(self):
        self.review["coverage"]["1"]["counts"].update(
            reportsWithUsableMetrics=0, reportsWithPopulatedTimelines=0
        )
        self.review["sourceSnapshot"] = {
            "before": {"tournamentKeys": ["2026caoec", "2026casan1"]},
            "after": {"tournamentKeys": ["2026caoec", "2026casan1"]},
            "unchangedAtBoundaries": True,
        }
        page = self.render()
        self.assertIn(
            "<dt>Reports containing usable metrics</dt><dd>0 of 20</dd>", page
        )
        self.assertIn("<dt>Reports containing timeline data</dt><dd>0 of 20</dd>", page)
        self.assertIn("2026 CA District Orange County Event (2026caoec)", page)
        self.assertIn("2026casan1", page)
        self.assertIn("does not prove complete coverage or live freshness", page)
        self.assertNotIn("Source selection was not recorded", page)

    def test_repeated_warnings_remain_in_collapsed_details_and_counts_are_structured(
        self,
    ):
        self.review["warnings"] = [
            "Team 4: current-event scouting partial.",
            "Actual usage determines billing.",
        ]
        page = self.render()
        self.assertIn('<details class="review-cautions">', page)
        self.assertNotIn('<details class="review-cautions" open>', page)
        for warning in self.review["warnings"]:
            self.assertIn(warning, page)
        self.assertEqual(page.count('class="coverage-facts"'), 6)
        self.assertIn("Sources and coverage definitions", page)

    def test_navigation_controls_are_buttons_with_native_fallback(self):
        self.backend.prepared = None
        page = self.app.render().decode()
        self.assertIn("data-disclosure hidden", page)
        self.assertIn("<summary>Change selected match</summary>", page)
        self.assertIn("<summary>Choose another event</summary>", page)
        self.assertIn("aria-controls", page)
        self.assertNotIn("<span></span><strong>VS</strong><span></span>", page)

    def test_wait_feedback_is_indeterminate_not_fake_percentage(self):
        self.backend.prepared = None
        page = self.app.render().decode()
        self.assertIn(
            '<progress aria-label="Waiting for the server result"></progress>', page
        )
        self.assertIn("Progress is not reported by the server", page)
        self.assertIn("operation-elapsed", page)
        self.assertIn("document.body.dataset.busy", page)
        self.assertIn("button.dataset.credentialReady==='false'", page)

    def test_workflow_reflects_prepared_state_without_implying_generated_result(self):
        page = workflow_steps(self.backend)
        self.assertIn(
            'data-workflow-step="2" data-step-state="current" aria-current="step"', page
        )
        self.assertIn('data-workflow-step="3" data-step-state="pending"', page)


if __name__ == "__main__":
    unittest.main()
