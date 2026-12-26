import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode
from unittest.mock import Mock
from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from lovat_client import LovatAPIError
from recent_tournaments import RecentTournaments


class RecentTournamentTests(unittest.TestCase):
    def test_restart_preserves_most_recent_order_without_duplicates(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "recent.json"
            recent = RecentTournaments(path)
            for key in ["2026caoec", "2026cabl", "2026caoec"]:
                recent.remember(key)
            self.assertEqual(RecentTournaments(path).keys, ["2026caoec", "2026cabl"])

    def test_ten_item_limit_and_bad_history(self):
        recent = RecentTournaments()
        for i in range(12):
            recent.remember("event" + str(i))
        self.assertEqual(len(recent.keys), 10)
        self.assertEqual(recent.keys[0], "event11")
        with TemporaryDirectory() as d:
            p = Path(d) / "recent.json"
            p.write_text(json.dumps(["valid", "/invalid", None, "valid"]))
            self.assertEqual(RecentTournaments(p).keys, ["valid"])
            p.write_text("broken json")
            self.assertEqual(RecentTournaments(p).keys, [])

    def test_suggestions_contain_names_without_auto_loading(self):
        b = CompetitionBackend("unused")
        app = CompetitionApp(b)
        app.recent.remember("2026caoec")
        b.load = Mock()
        page = app.render().decode()
        self.assertIn('list="recent-events"', page)
        self.assertIn(
            'value="2026caoec" label="2026 CA District Orange County Event"', page
        )
        b.load.assert_not_called()

    def test_failed_load_does_not_enter_history(self):
        b = CompetitionBackend("unused")
        app = CompetitionApp(b)
        b.load = Mock(side_effect=LovatAPIError("Lovat HTTP 401"))
        body = urlencode(
            {"action": "load", "event": "2026caoec", "csrf": app.csrf}
        ).encode()
        env = {
            "HTTP_HOST": app.host,
            "PATH_INFO": "/",
            "REQUEST_METHOD": "POST",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        list(app(env, lambda s, h: None))
        self.assertEqual(app.recent.keys, [])
