"""Offline Scout Hub presentation and link-boundary contracts."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from scout_hub_view import render_scout_hub, render_lead_tools


class ScoutHubViewTests(unittest.TestCase):
    def app(self, **links):
        settings = {"pitFormUrl": None, "lovatUrl": None, "lovatVerified": False}
        settings.update(links)
        return SimpleNamespace(scout_links=SimpleNamespace(get=lambda: settings))

    def test_unconfigured_links_are_disabled_and_honest(self):
        page = render_scout_hub(self.app())
        self.assertEqual(page.count("disabled aria-describedby="), 2)
        for copy in (
            "Form not configured",
            "Scouting link not configured or not verified",
            "No scouting assignment is loaded",
        ):
            self.assertIn(copy, page)
        self.assertNotIn('href="https://docs.google.com', page)
        self.assertNotIn('href="https://lovat.app/collection/download', page)

    def test_actual_urls_new_tabs_and_no_invented_prefill(self):
        pit = "https://docs.google.com/forms/d/e/demo/viewform"
        lovat = "https://lovat.app/collection/download"
        page = render_scout_hub(
            self.app(pitFormUrl=pit, lovatUrl=lovat, lovatVerified=True),
            {"event": "demo-event", "robot": 99991},
        )
        self.assertIn('href="' + pit + '"', page)
        self.assertIn('href="' + lovat + '"', page)
        self.assertEqual(page.count('target="_blank" rel="noopener noreferrer"'), 5)
        self.assertNotRegex(page, r"entry\.\d+=")
        self.assertNotIn("usp=pp_url", page)
        self.assertIn("Context only—not a task assignment", page)

    def test_lovat_link_requires_verified_configuration(self):
        page = render_scout_hub(
            self.app(lovatUrl="https://example.org/", lovatVerified=False)
        )
        self.assertNotIn('href="https://example.org/', page)

    def test_no_fake_submission_or_confirmation(self):
        page = render_scout_hub(self.app())
        self.assertIn("Opening a form or Lovat does not submit a report", page)
        self.assertIn("cannot confirm an external submission", page)
        self.assertIn("Open Lovat Collection", page)
        self.assertIn("Upload Failed", page)
        self.assertIn("Lovat Collection mobile app", page)
        self.assertIn("tap the gear on its home screen", page)
        self.assertIn("select your tournament", page)
        self.assertIn("Change displayed event / match", page)
        self.assertIn("This changes the labels on Scout Hub only", page)
        self.assertNotIn("Lovat account and team access", page)
        self.assertIn(
            "answers wait for lead review before updating confirmed hardware facts",
            page,
        )
        self.assertNotIn("Report submitted", page)

    def test_context_is_escaped_and_not_inferred_assignment(self):
        page = render_scout_hub(
            self.app(),
            {"event": "<script>bad()</script>", "match": "QM5", "robot": 99991},
        )
        self.assertNotIn("<script>bad()", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("No scouting assignment is loaded", page)
        self.assertNotIn("<h2>Your assignment</h2>", page)

    def test_explicit_assignment_is_only_shown_when_supplied(self):
        page = render_scout_hub(
            self.app(), {"assignedTask": "Watch fictional team 99991 in QM5."}
        )
        self.assertIn("<h2>Your assignment</h2>", page)
        self.assertNotIn("No scouting assignment is loaded", page)

    def test_member_view_keeps_lead_security_language_secondary(self):
        page = render_scout_hub(self.app())
        self.assertIn('href="/?view=lead"', page)
        self.assertNotIn("Hardware review queue", page)
        self.assertNotIn("Generate Strategy", page)
        self.assertNotIn('role="admin"', page)

    def test_lead_tools_are_navigation_not_access_control(self):
        page = render_lead_tools(self.app())
        for token in (
            "Pit reports",
            "Robot profiles",
            "Scouting coverage",
            "Strategy Center",
            "Scouting link settings",
            "do not authenticate a lead",
        ):
            self.assertIn(token, page)
        self.assertIn("/?view=strategy", page)

    def test_offline_nonmutating_render(self):
        app = self.app()
        with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
            self.assertEqual(render_scout_hub(app), render_scout_hub(app))
        for secret in ("OPENAI_API_KEY", "LOVAT_TOKEN", "Authorization:"):
            self.assertNotIn(secret, render_scout_hub(app))

    def test_non_https_and_credential_links_never_render_as_links(self):
        for url in (
            "javascript:alert(1)",
            "http://example.org/",
            "https://user:pass@example.org/",
        ):
            self.assertNotIn('href="' + url, render_scout_hub(self.app(pitFormUrl=url)))
