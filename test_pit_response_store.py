import tempfile
import unittest
from pathlib import Path

from hardware_store import HardwareStore
from pit_response_store import PitResponseStore, team_number


class PitResponseStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = PitResponseStore(
            HardwareStore(Path(self.tmp.name) / "profiles.sqlite3")
        )

    def test_distinct_responses_are_preserved_and_reimport_deduplicates(self):
        rows = [
            ["Timestamp", "Team Number", "Climb"],
            ["10/31/2026 10:00", "2658 - Team Name", "L1"],
            ["10/31/2026 11:00", "2658", "L2"],
        ]
        result = self.store.import_rows(rows, "fixture", 2026, "2026cabl")
        self.assertEqual(result["added"], 2)
        self.assertEqual(
            self.store.import_rows(rows, "fixture", 2026, "2026cabl")["duplicates"], 2
        )
        responses = self.store.for_team(2658, 2026)
        self.assertEqual([r["answers"]["Climb"] for r in responses], ["L1", "L2"])
        self.assertEqual(responses[0]["event"], "2026cabl")

    def test_ambiguous_team_values_are_not_silently_assigned(self):
        for value in ("123/456", "1.5", "-42", "team 123", "123 456"):
            with self.assertRaises(ValueError):
                team_number(value)
        self.assertEqual(team_number("4141 monarch robotics"), 4141)
        self.assertEqual(team_number("2658- E Motion"), 2658)

    def test_invalid_rows_are_reported_without_losing_valid_rows(self):
        result = self.store.import_rows(
            [["Team Number"], ["123"], ["123/456"]], "fixture", 2026, "2026cabl"
        )
        self.assertEqual(result["invalidRows"], [3])
        self.assertEqual(result["added"], 1)

    def test_season_team_and_event_remain_separate(self):
        rows = [["Team Number", "Question"], ["123", "answer"]]
        self.store.import_rows(rows, "fixture", 2026, "2026cabl")
        self.assertEqual(len(self.store.for_team(123, 2026)), 1)
        self.assertEqual(self.store.for_team(124, 2026), [])
        self.assertEqual(self.store.for_team(123, 2025), [])
