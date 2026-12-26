"""Offline evidence discovery; fixtures are synthetic, not fabricated live claims."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from hardware_store import HardwareStore
from robot_research_discovery import RobotResearch, binder_findings, literal_text

TBA = "https://www.thebluealliance.com/team/4414/2026"
TOPIC = "https://www.chiefdelphi.com/t/519602"
BINDER = "https://2026.team4414.com"


class RobotResearchTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = HardwareStore(self.root / "hardware.sqlite3")
        self.sources = {
            TBA: '<h2 id="robot-profile">Robot Profile</h2><a href="'
            + TOPIC
            + '">Tech Binder</a>',
            TOPIC: '<script type="application/ld+json">'
            + json.dumps(
                {
                    "mainEntity": {
                        "name": "Team 4414 | 2026 Technical Binder",
                        "datePublished": "2026-04-28T12:00:00Z",
                        "text": '<a href="' + BINDER + '">Binder</a>',
                    }
                }
            )
            + "</script>",
            BINDER: '<script src="/assets/main-test.js"></script>',
            BINDER
            + "/assets/main-test.js": 'children:"Shooter."; children:"Turret."; children:"7.67:1 swerve gearing to minimize current draw"',
        }
        self.research = RobotResearch(
            self.store, self.root / "research", reader=lambda url: self.sources[url]
        )

    def test_follow_actual_link_chain_and_apply_source_supported_fields(self):
        result = self.research.discover(4414, 2026)
        self.assertEqual(result["added"], 3)
        fields = self.store.read_profile(4414, 2026)["fields"]
        self.assertEqual(fields["mechanism"]["value"], "shooter")
        self.assertEqual(fields["aiming"]["value"], "turreted")
        self.assertEqual(fields["drivetrain"]["status"], "unverified")
        self.assertEqual(fields["hopper"]["status"], "unknown")
        self.assertEqual(fields["climb"]["status"], "unknown")
        self.assertIn(TOPIC, fields["aiming"]["claims"][0]["source"])

    def test_repeated_load_deduplicates(self):
        self.research.discover(4414, 2026)
        self.assertEqual(self.research.discover(4414, 2026)["added"], 0)
        self.assertEqual(len(self.store.read_profile(4414, 2026)["history"]), 3)

    def test_conflicting_pit_report_stays_disputed(self):
        self.research.discover(4414, 2026)
        self.store.add_claim(
            4414,
            2026,
            None,
            "aiming",
            "fixed",
            "reported",
            "Pit interview",
            "2026-10-30",
        )
        self.assertEqual(
            self.store.read_profile(4414, 2026)["fields"]["aiming"]["status"],
            "disputed",
        )

    def test_no_technical_links_does_not_guess_other_sources_or_hardware(self):
        calls = []
        self.research.reader = lambda url: (
            calls.append(url) or '<h2 id="robot-profile">No CAD</h2>'
        )
        result = self.research.discover(99991, 2026)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["sources"], [])
        self.assertFalse(self.store.path.exists())

    def test_wrong_team_or_year_rejected(self):
        self.sources[TOPIC] = self.sources[TOPIC].replace(
            "Team 4414 | 2026", "Team 111 | 2025"
        )
        self.assertEqual(self.research.discover(4414, 2026)["sources"], [])

    def test_javascript_is_only_parsed_for_literals(self):
        self.assertEqual(
            literal_text('children:"Turret."; children:alert("no"); children:"hello"'),
            ["Turret.", "hello"],
        )
        self.assertEqual(binder_findings(["We might build a turret next year"]), [])

    def test_missing_date_does_not_invent_observation_date(self):
        self.sources[TOPIC] = self.sources[TOPIC].replace(
            "2026-04-28T12:00:00Z", "unknown"
        )
        result = self.research.discover(4414, 2026)
        self.assertTrue(result["sources"][0]["findings"])
        self.assertEqual(result["added"], 0)

    def test_public_source_redirect_must_stay_on_same_chiefdelphi_topic(self):
        from unittest.mock import Mock, patch
        from robot_research_discovery import get_public

        response = Mock(
            status_code=301, headers={"Location": "https://127.0.0.1/private"}
        )
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch(
            "robot_research_discovery.requests.get", return_value=response
        ) as get:
            with self.assertRaises(ValueError):
                get_public(TOPIC)
            self.assertEqual(get.call_count, 1)

    def test_failed_source_refresh_keeps_prior_claims(self):
        self.research.discover(4414, 2026)
        self.research.reader = lambda _: (_ for _ in ()).throw(ValueError("offline"))
        with self.assertRaises(ValueError):
            self.research.discover(4414, 2026)
        self.assertEqual(len(self.store.read_profile(4414, 2026)["history"]), 3)
