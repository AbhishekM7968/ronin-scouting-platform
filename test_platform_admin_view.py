"""Admin presentation uses real local store fixtures, never creates provider accounts."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from platform_admin_view import render_administration
from platform_store import PlatformStore


class PlatformAdminViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = PlatformStore(Path(self.tmp.name) / "platform.sqlite3")
        self.admin = self.store.put_user(
            "local-development", "admin", "admin", can_generate=True
        )
        self.scout = self.store.put_user(
            "https://id.example.org", "fixture-scout", "scout"
        )
        self.app = SimpleNamespace(
            platform_store=self.store,
            current_user=self.admin,
            auth_mode="local",
            form=lambda action,
            body: '<form method="post"><input type="hidden" name="action" value="'
            + action
            + '">'
            + body
            + "</form>",
        )

    def test_existing_members_have_independent_revision_bound_forms(self):
        page = render_administration(self.app)
        self.assertEqual(page.count('value="member-update"'), 2)
        for member in (self.admin, self.scout):
            self.assertIn('value="' + member["id"] + '"', page)
        self.assertEqual(page.count('name="revision" value="1"'), 2)
        self.assertIn('name="role"', page)
        self.assertIn('name="active"', page)
        self.assertIn('name="can_generate"', page)
        self.assertIn("No accounts or invitations are created here", page)
        self.assertNotIn("Create account", page)

    def test_local_development_is_not_claimed_to_be_team_authentication(self):
        page = render_administration(self.app)
        self.assertIn("Local development access", page)
        self.assertIn("not individual team accounts", page)
        self.assertIn("Local administrator · You", page)
        self.assertNotIn("Provider connected", page)

    def test_subject_is_escaped_and_issuer_is_not_rendered(self):
        self.store.put_user(
            "https://id.example.org", "<script>fixture</script>", "lead"
        )
        page = render_administration(self.app)
        self.assertNotIn("<script>fixture</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("https://id.example.org", page)

    def test_diagnostics_are_counts_without_credentials_or_private_records(self):
        page = render_administration(self.app)
        for phrase in (
            "Active identities",
            "Strategy sessions",
            "Completed generations",
            "Requests needing attention",
        ):
            self.assertIn(phrase, page)
        for secret in (
            "token_hash",
            "Authorization:",
            "cookie",
            "request_json",
            "state_json",
        ):
            self.assertNotIn(secret, page)
        self.assertIn("must not be repeated automatically", page)

    def test_unconfigured_old_local_app_stays_honest_and_usable(self):
        page = render_administration(SimpleNamespace())
        self.assertIn("Not configured", page)
        self.assertNotIn('name="member"', page)
        for route in ("/?view=scout-settings", "/?view=connections", "/?view=lead"):
            self.assertIn(route, page)

    def test_non_admin_context_does_not_render_members(self):
        self.app.current_user = self.scout
        page = render_administration(self.app)
        self.assertNotIn("fixture-scout", page)
        self.assertNotIn('value="member-update"', page)
        self.assertIn("Administrator access is required", page)

    def test_viewing_does_not_update_members(self):
        before = self.store.list_users()
        render_administration(self.app)
        self.assertEqual(before, self.store.list_users())
