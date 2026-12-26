"""Offline CSV imports never create verified facts before explicit review."""

from copy import deepcopy
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from hardware_store import HardwareStore
from scout_review import ReviewQueue


HEADER = "Team,Season,Event,Characteristic,Value,Source,Observed,Scout,Status\n"
MAPPING = {
    "team": "Team",
    "season": "Season",
    "event": "Event",
    "field": "Characteristic",
    "value": "Value",
    "source": "Source",
    "observed_at": "Observed",
    "scout": "Scout",
}


def csv_text(
    value="shooter",
    field="mechanism",
    team="99991",
    source="Fictional pit interview",
    status="confirmed",
):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Team",
            "Season",
            "Event",
            "Characteristic",
            "Value",
            "Source",
            "Observed",
            "Scout",
            "Status",
        ]
    )
    writer.writerow(
        [
            team,
            "2026",
            "demo-event",
            field,
            value,
            source,
            "2026-10-30",
            "Demo scout",
            status,
        ]
    )
    return out.getvalue()


class ReviewQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.hardware = HardwareStore(self.root / "profiles.sqlite3")
        self.queue = ReviewQueue(self.hardware)

    def tearDown(self):
        self.tmp.cleanup()

    def stage(self, **kwargs):
        return self.queue.stage_csv(csv_text(**kwargs), MAPPING)

    def test_empty_queue_is_nonwriting_and_offline(self):
        with patch("socket.socket.connect", side_effect=AssertionError("No network")):
            self.assertEqual(self.queue.list_items(), [])
        self.assertFalse(self.hardware.path.exists())

    def test_import_preserves_originals_and_is_unverified_despite_confirmed_column(
        self,
    ):
        text = csv_text()
        result = self.queue.stage_csv(text, MAPPING)
        self.assertEqual(
            (result["added"], result["duplicates"], result["invalid"]), (1, 0, 0)
        )
        item = self.queue.list_items()[0]
        self.assertEqual(item["state"], "unverified")
        self.assertEqual(item["originalRow"]["Status"], "confirmed")
        self.assertEqual(
            self.hardware.read_profile(99991, 2026, "demo-event")["history"], []
        )
        with self.hardware._connect(read_only=True) as db:
            stored = db.execute(
                "SELECT original_csv FROM pit_import_batches"
            ).fetchone()[0]
        self.assertEqual(stored, text)

    def test_identical_import_and_duplicate_rows_are_deduplicated(self):
        first = self.stage()
        again = self.stage()
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["duplicates"], 1)
        self.assertEqual(first["batchId"], again["batchId"])
        self.assertEqual(len(self.queue.list_items()), 1)
        text = csv_text()
        row = text.splitlines(keepends=True)[1]
        self.assertEqual(self.queue.stage_csv(text + row, MAPPING)["duplicates"], 2)

    def test_mapping_defaults_and_serialization(self):
        text = "Robot,Mechanism,When\n99991,Dumper,2026-10-30\n"
        defaults = {
            "season": "2026",
            "event": "demo-event",
            "field": "mechanism",
            "source": "Fictional form export",
            "scout": "",
        }
        mapping = {"team": "Robot", "value": "Mechanism", "observed_at": "When"}
        before = deepcopy((mapping, defaults))
        result = self.queue.stage_csv(text, mapping, defaults)
        self.assertEqual(result["items"][0]["value"], "dumper")
        self.assertEqual((mapping, defaults), before)
        self.assertEqual(
            ReviewQueue(HardwareStore(self.hardware.path)).list_items(),
            self.queue.list_items(),
        )

    def test_invalid_identity_field_values_and_dates_do_not_become_claims(self):
        text = (
            HEADER
            + "-1,2026,demo-event,mechanism,shooter,source,2026-10-30,x,confirmed\n"
        )
        result = self.queue.stage_csv(text, MAPPING)
        self.assertEqual(result["invalid"], 1)
        self.assertEqual(result["added"], 0)
        self.assertEqual(self.queue.list_items(), [])
        text = (
            HEADER
            + "99991,2026,demo-event,mechanism,laser,source,2026-10-30,x,confirmed\n"
        )
        self.assertEqual(self.queue.stage_csv(text, MAPPING)["invalid"], 1)

    def test_hybrid_unknown_and_zero_remain_distinct(self):
        for value, field, expected in [
            ("hybrid", "mechanism", "hybrid"),
            ("unknown", "mechanism", "unknown"),
            ("", "hopper", None),
            ("0", "hopper", 0),
        ]:
            item = self.stage(value=value, field=field)["items"][0]
            self.assertEqual(item["value"], expected)
            self.queue.review(item["itemId"], "approve", "Demo lead")
        history = self.hardware.read_profile(99991, 2026, "demo-event")["history"]
        self.assertEqual(len(history), 4)
        self.assertIn(None, [r["value"] for r in history])
        self.assertIn(0, [r["value"] for r in history])

    def test_approve_creates_confirmed_claim_once_with_attribution(self):
        item = self.stage()["items"][0]
        result = self.queue.review(
            item["itemId"], "approve", "Demo lead", "Checked with the demo team"
        )
        self.assertEqual(result["state"], "approved")
        again = self.queue.review(item["itemId"], "approve", "Other lead")
        self.assertEqual(result["claimId"], again["claimId"])
        history = self.hardware.read_profile(99991, 2026, "demo-event")["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["status"], "confirmed")
        self.assertIn("Demo lead", history[0]["source"])
        self.assertEqual(history[0]["scout"], "Demo scout")

    def test_conflicts_with_manual_claim_are_preserved(self):
        self.hardware.add_claim(
            99991,
            2026,
            "demo-event",
            "mechanism",
            "dumper",
            "confirmed",
            "Fictional manual observation",
            "2026-10-30",
        )
        item = self.stage()["items"][0]
        self.queue.review(item["itemId"], "approve", "Demo lead")
        profile = self.hardware.read_profile(99991, 2026, "demo-event")
        self.assertEqual(profile["fields"]["mechanism"]["status"], "disputed")
        self.assertEqual(len(profile["history"]), 2)

    def test_reject_and_clarify_do_not_create_hardware_claims(self):
        item = self.stage()["items"][0]
        self.assertEqual(
            self.queue.review(
                item["itemId"], "clarify", "Demo lead", "Confirm mechanism"
            )["state"],
            "clarification",
        )
        self.assertEqual(
            self.queue.review(
                item["itemId"], "reject", "Demo lead", "Insufficient evidence"
            )["state"],
            "rejected",
        )
        self.assertEqual(
            self.hardware.read_profile(99991, 2026, "demo-event")["history"], []
        )
        with self.assertRaises(ValueError):
            self.queue.review(item["itemId"], "approve", "Demo lead")
        with self.hardware._connect(read_only=True) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM pit_review_actions").fetchone()[0], 2
            )

    def test_reviewer_required_and_invalid_decisions_rejected(self):
        item = self.stage()["items"][0]
        for decision, reviewer in [("approve", ""), ("verify", "Demo lead")]:
            with self.assertRaises(ValueError):
                self.queue.review(item["itemId"], decision, reviewer)
        self.assertEqual(self.queue.list_items()[0]["state"], "unverified")

    def test_approval_and_claim_append_roll_back_together(self):
        item = self.stage()["items"][0]
        with self.hardware._connect() as db:
            db.execute(
                "CREATE TRIGGER fail_review_update BEFORE UPDATE ON pit_review_items BEGIN SELECT RAISE(ABORT,'test failure'); END"
            )
        import sqlite3

        with self.assertRaises(sqlite3.Error):
            self.queue.review(item["itemId"], "approve", "Demo lead")
        self.assertEqual(self.queue.list_items()[0]["state"], "unverified")
        self.assertEqual(
            self.hardware.read_profile(99991, 2026, "demo-event")["history"], []
        )

    def test_seasons_events_and_independent_submissions_stay_separate(self):
        original = csv_text()
        a = self.queue.stage_csv(original, MAPPING)["items"][0]
        b = self.queue.stage_csv(
            original.replace("demo-event", "other-event"), MAPPING
        )["items"][0]
        self.queue.review(a["itemId"], "approve", "Demo lead")
        self.queue.review(b["itemId"], "approve", "Demo lead")
        self.assertEqual(
            len(
                self.hardware.read_profile(99991, 2026, "demo-event")["fields"][
                    "mechanism"
                ]["claims"]
            ),
            1,
        )

    def test_unsafe_content_and_invalid_mapping_are_rejected_without_echo(self):
        for mapping in ({"team": "Missing"}, {"status": "Status"}):
            with self.assertRaises(ValueError):
                self.queue.stage_csv(csv_text(), mapping)
        with patch.dict("os.environ", {"LOVAT_TOKEN": "PRIVATE_CREDENTIAL_CANARY"}):
            with self.assertRaises(ValueError) as error:
                self.stage(source="PRIVATE_CREDENTIAL_CANARY")
        self.assertNotIn("PRIVATE_CREDENTIAL_CANARY", str(error.exception))

    def test_input_size_and_duplicate_headers_are_bounded(self):
        with self.assertRaises(ValueError):
            self.queue.stage_csv("x" * 128001, MAPPING)
        with self.assertRaises(ValueError):
            self.queue.stage_csv("Team,Team\n1,2\n", {"team": "Team"})
        with self.assertRaises(ValueError):
            self.queue.list_items("bad")


class WideFormReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "profiles.sqlite3"
        self.hardware = HardwareStore(self.path)
        self.queue = ReviewQueue(self.hardware)
        self.mapping = {
            "team": "Robot",
            "observed_at": "Observed date",
            "mechanism": "Mechanism",
            "intake": "Intake",
            "hopper": "Capacity",
        }
        self.defaults = {
            "season": "2026",
            "event": "demo-event",
            "source": "Fictional Google Form CSV",
            "scout": "Demo scout",
        }
        self.text = "Robot,Observed date,Mechanism,Intake,Capacity,Status\n99991,2026-10-30,Hybrid,Both,80,confirmed\n"

    def tearDown(self):
        self.tmp.cleanup()

    def test_three_explicitly_mapped_fields_expand_and_preserve_originals(self):
        result = self.queue.stage_csv(self.text, self.mapping, self.defaults)
        self.assertEqual(
            (result["added"], result["invalid"], result["duplicates"]), (3, 0, 0)
        )
        items = result["items"]
        self.assertEqual(
            {i["field"]: i["value"] for i in items},
            {"mechanism": "hybrid", "intake": "both", "hopper": 80},
        )
        self.assertTrue(
            all(
                i["state"] == "unverified"
                and i["originalRow"] == items[0]["originalRow"]
                for i in items
            )
        )
        self.assertTrue(all(i["originalRow"]["Status"] == "confirmed" for i in items))
        self.assertEqual(
            self.hardware.read_profile(99991, 2026, "demo-event")["history"], []
        )
        with self.hardware._connect(read_only=True) as db:
            row = db.execute(
                "SELECT original_csv,mapping_json,defaults_json FROM pit_import_batches"
            ).fetchone()
        self.assertEqual(row[0], self.text)
        self.assertEqual(json.loads(row[1]), self.mapping)
        self.assertEqual(json.loads(row[2]), self.defaults)

    def test_wide_repeat_deduplicates_every_characteristic_separately(self):
        self.queue.stage_csv(self.text, self.mapping, self.defaults)
        repeat = self.queue.stage_csv(self.text, self.mapping, self.defaults)
        self.assertEqual(repeat["added"], 0)
        self.assertEqual(repeat["duplicates"], 3)
        self.assertEqual(len(self.queue.list_items()), 3)

    def test_blank_cells_skip_and_explicit_unknown_is_retained(self):
        text = self.text.replace("Hybrid,Both,80", "Unknown, ,0")
        result = self.queue.stage_csv(text, self.mapping, self.defaults)
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(
            {i["field"]: i["value"] for i in result["items"]},
            {"mechanism": "unknown", "hopper": 0},
        )
        blank = self.text.replace("Hybrid,Both,80", ",,")
        result = self.queue.stage_csv(blank, self.mapping, self.defaults)
        self.assertEqual(
            (result["added"], result["skipped"], result["invalid"]), (0, 3, 0)
        )

    def test_one_bad_cell_does_not_discard_valid_cells(self):
        text = self.text.replace("Hybrid,Both,80", "Hybrid,Both,not-a-number")
        result = self.queue.stage_csv(text, self.mapping, self.defaults)
        self.assertEqual((result["added"], result["invalid"]), (2, 1))
        self.assertEqual(result["errors"][0]["field"], "hopper")
        self.assertEqual(result["errors"][0]["row"], 2)
        self.assertEqual({i["field"] for i in result["items"]}, {"mechanism", "intake"})

    def test_approved_wide_observation_does_not_overwrite_manual_claim(self):
        self.hardware.add_claim(
            99991,
            2026,
            "demo-event",
            "mechanism",
            "shooter",
            "confirmed",
            "Fictional prior observation",
            "2026-10-30",
        )
        result = self.queue.stage_csv(self.text, self.mapping, self.defaults)
        item = next(i for i in result["items"] if i["field"] == "mechanism")
        self.queue.review(item["itemId"], "approve", "Demo lead")
        profile = self.hardware.read_profile(99991, 2026, "demo-event")
        self.assertEqual(profile["fields"]["mechanism"]["status"], "disputed")
        self.assertEqual(len(profile["history"]), 2)
        self.assertEqual(len(self.queue.list_items("unverified")), 2)

    def test_mixed_mapping_is_rejected_and_dates_are_not_guessed(self):
        with self.assertRaises(ValueError):
            self.queue.stage_csv(
                self.text, dict(self.mapping, field="Mechanism"), self.defaults
            )
        text = self.text.replace("2026-10-30", "10/30/2026 12:30:00")
        result = self.queue.stage_csv(text, self.mapping, self.defaults)
        self.assertEqual((result["added"], result["invalid"]), (0, 3))
        self.assertEqual(self.queue.list_items(), [])
