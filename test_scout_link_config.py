"""Offline Scout Hub destination validation and persistence safety."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import unittest
from unittest.mock import patch

from scout_link_config import ScoutLinks, ScoutLinkError, google_form_url

VERIFIED = "https://dashboard.lovat.app/"


class ScoutLinksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "links.json"
        self.links = ScoutLinks(self.path, VERIFIED, (VERIFIED,))

    def tearDown(self):
        self.tmp.cleanup()

    def test_absent_file_is_unconfigured_and_offline(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
            value = self.links.get()
        self.assertIsNone(value["pitFormUrl"])
        self.assertEqual(value["lovatUrl"], VERIFIED)
        self.assertTrue(value["lovatVerified"])
        self.assertFalse(self.path.exists())

    def test_no_verified_default_has_no_lovat_url(self):
        self.assertEqual(
            ScoutLinks(self.path).get(),
            {"pitFormUrl": None, "lovatUrl": None, "lovatVerified": False},
        )

    def test_published_responder_links_and_short_links(self):
        for url in (
            "https://docs.google.com/forms/d/e/DEMO-ID/viewform",
            "https://docs.google.com/forms/d/DEMO-ID/viewform",
            "https://forms.gle/DemoForm123",
        ):
            with self.subTest(url=url):
                self.assertEqual(google_form_url(url), url)
        self.assertEqual(
            google_form_url("https://forms.gle/DemoForm123?usp=sf_link"),
            "https://forms.gle/DemoForm123",
        )

    def test_rejects_management_non_google_or_non_https_links(self):
        bad = (
            "http://forms.gle/demo",
            "https://docs.google.com/forms/d/demo/edit",
            "https://docs.google.com/forms/d/demo/viewanalytics",
            "https://forms.gle.evil.test/demo",
            "javascript:alert(1)",
            "https://user:secret@forms.gle/demo",
            "https://forms.gle:443/demo",
            "https://forms.gle/demo#secret",
            "https://forms.gle/a/b",
            "https://forms.gle/%2fprivate",
        )
        for url in bad:
            with self.subTest(url=url), self.assertRaises(ScoutLinkError):
                google_form_url(url)

    def test_unknown_prefill_and_auth_queries_are_rejected(self):
        for query in (
            "entry.123=7447",
            "usp=pp_url&entry.123=7447",
            "token=PRIVATE_CANARY",
            "authuser=0",
            "foo=bar",
            "usp=sharing",
            "usp=sf_link&usp=sf_link",
        ):
            with self.subTest(query=query), self.assertRaises(ScoutLinkError):
                google_form_url("https://forms.gle/demo?" + query)

    def test_roundtrip_local_file_is_private_and_no_network(self):
        form = "https://forms.gle/DemoForm123"
        with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
            self.links.save(form, VERIFIED)
            restored = ScoutLinks(self.path, VERIFIED, (VERIFIED,)).get()
        self.assertEqual(restored["pitFormUrl"], form)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(self.path.read_text())["version"], 1)

    def test_unverified_lovat_destinations_rejected_and_prior_preserved(self):
        self.links.save("https://forms.gle/demo", VERIFIED)
        before = self.path.read_bytes()
        for url in (
            "https://scout.lovat.app/",
            "https://dashboard.lovat.app/#/guessed",
            "https://dashboard.lovat.app/?token=PRIVATE_CANARY",
            "https://evil.test/",
        ):
            with self.subTest(url=url), self.assertRaises(ScoutLinkError):
                self.links.save("", url)
            self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_google_does_not_replace_good_config(self):
        self.links.save("https://forms.gle/demo", VERIFIED)
        before = self.path.read_bytes()
        with self.assertRaises(ScoutLinkError):
            self.links.save("https://other.test/form", VERIFIED)
        self.assertEqual(self.path.read_bytes(), before)

    def test_blank_clears_destinations(self):
        self.links.save("https://forms.gle/demo", VERIFIED)
        self.assertEqual(
            self.links.save("", ""),
            {"pitFormUrl": None, "lovatUrl": None, "lovatVerified": False},
        )

    def test_corrupt_config_falls_back_and_safe_error(self):
        self.path.write_text("{PRIVATE_CANARY")
        self.assertEqual(self.links.get()["lovatUrl"], VERIFIED)
        self.assertNotIn("PRIVATE_CANARY", self.links.error)

    def test_symlink_is_never_followed_or_overwritten(self):
        target = self.path.parent / "target"
        target.write_text("leave untouched")
        self.path.symlink_to(target)
        self.assertIsNone(self.links.get()["pitFormUrl"])
        with self.assertRaises(ScoutLinkError):
            self.links.save("", VERIFIED)
        self.assertEqual(target.read_text(), "leave untouched")

    def test_errors_never_echo_credentials(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "PRIVATE_SECRET_CANARY"}):
            for url in (
                "https://forms.gle/PRIVATE_SECRET_CANARY",
                "https://forms.gle/demo?token=PRIVATE_SECRET_CANARY",
            ):
                try:
                    google_form_url(url)
                except ScoutLinkError as error:
                    self.assertNotIn("PRIVATE_SECRET_CANARY", str(error))
                else:
                    self.fail("Credential must be rejected")

    def test_explicit_verified_fragment_destination_can_be_allowlisted(self):
        url = "https://dashboard.lovat.app/#/known-verified-example"
        self.assertEqual(ScoutLinks(None, url, (url,)).get()["lovatUrl"], url)
