"""Offline source parsing, caching and safety contracts; no live media fetches."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from robot_media import RobotMedia, parse_media, photo_url

PHOTO = "https://i.imgur.com/Example1.jpeg"
HTML = (
    '<a class="gallery" href="https://i.imgur.com/Outside.jpeg"></a><h2 id="media">Photos</h2><a class="gallery" href="'
    + PHOTO
    + '"></a><h2 id="robot-profile">Profile</h2><a class="gallery" href="https://i.imgur.com/After.jpeg"></a>'
)


class RobotMediaTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = RobotMedia(Path(self.tmp.name) / "media")

    def test_only_year_page_media_section_is_used(self):
        self.assertEqual(parse_media(HTML), [{"kind": "image", "url": PHOTO}])

    def test_empty_and_changed_layout_are_distinct(self):
        self.assertEqual(parse_media('<h2 id="media">Empty</h2>'), [])
        with self.assertRaises(ValueError):
            parse_media("<h2>No media section</h2>")

    def test_unsafe_urls_never_become_images(self):
        for value in (
            "http://i.imgur.com/a.jpg",
            "https://user:pass@i.imgur.com/a.jpg",
            "https://127.0.0.1/a.jpg",
            "https://i.imgur.com/a.svg",
            "https://i.imgur.com/a.jpg?key=secret",
        ):
            self.assertIsNone(photo_url(value))

    def test_video_ids_are_restricted_and_deduplicated(self):
        html = (
            '<h2 id="media">Videos</h2>'
            + ('<iframe src="https://www.youtube.com/embed/abcdefghijk"></iframe>' * 2)
            + '<iframe src="https://evil.example/embed/abcdefghijk"></iframe>'
        )
        self.assertEqual(
            parse_media(html), [{"kind": "youtube", "videoId": "abcdefghijk"}]
        )

    def test_load_uses_fixed_public_url_no_credentials_and_caches(self):
        response = Mock(status_code=200, headers={"Content-Type": "text/html"})
        response.iter_content.return_value = [HTML.encode()]
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch("robot_media.requests.get", return_value=response) as get:
            data = self.store.load(99991, 2026)
        get.assert_called_once_with(
            "https://www.thebluealliance.com/team/99991/2026",
            timeout=(5, 20),
            allow_redirects=False,
            stream=True,
        )
        self.assertEqual(self.store.read(99991, 2026)["items"], data["items"])
        self.assertEqual(self.store.path(99991, 2026).stat().st_mode & 0o777, 0o600)

    def test_bad_fetch_keeps_previous_cache(self):
        path = self.store.path(99991, 2026)
        path.parent.mkdir()
        original = json.dumps(
            {"team": 99991, "year": 2026, "items": [], "retrievedAt": "earlier"}
        )
        path.write_text(original)
        response = Mock(status_code=302)
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with (
            patch("robot_media.requests.get", return_value=response),
            self.assertRaises(ValueError),
        ):
            self.store.load(99991, 2026)
        self.assertEqual(path.read_text(), original)

    def test_cached_data_revalidated(self):
        path = self.store.path(99991, 2026)
        path.parent.mkdir()
        path.write_text(
            json.dumps(
                {
                    "team": 99991,
                    "year": 2026,
                    "items": [
                        {"kind": "image", "url": "https://evil.example/a.jpg"},
                        {"kind": "youtube", "videoId": "<script>"},
                    ],
                }
            )
        )
        self.assertEqual(self.store.read(99991, 2026)["items"], [])

    def test_invalid_identity_rejected_before_network(self):
        with patch("robot_media.requests.get") as get, self.assertRaises(ValueError):
            self.store.load(-1, 2026)
        get.assert_not_called()
