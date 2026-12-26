"""Fictional hardware observations only; no external calls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from hardware_store import HardwareStore, FIELDS


class HardwareStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "pit.sqlite3"
        self.store = HardwareStore(self.path)

    def add(
        self,
        field="mechanism",
        value="shooter",
        event="example-a",
        status="confirmed",
        **kw,
    ):
        return self.store.add_claim(
            99991,
            2026,
            event,
            field,
            value,
            status,
            "Fictional pit fixture",
            "2026-10-30",
            **kw,
        )

    def test_shooter_dumper_hybrid_other_and_unknown(self):
        for value in ("shooter", "dumper", "hybrid", "other", "unknown"):
            self.add(value=value, event=value)
            f = self.store.read_profile(99991, 2026, value)["fields"]["mechanism"]
            self.assertEqual(
                f["status"], "unknown" if value == "unknown" else "confirmed"
            )
            self.assertEqual(f["value"], None if value == "unknown" else value)

    def test_missing_and_explicit_unknown_are_never_false(self):
        self.assertTrue(
            all(
                f["value"] is None
                for f in self.store.read_profile(99991, 2026)["fields"].values()
            )
        )
        self.add(field="hopper", value=None)
        self.assertIsNone(
            self.store.read_profile(99991, 2026, "example-a")["fields"]["hopper"][
                "value"
            ]
        )

    def test_conflicts_preserve_both_confirmed_reports(self):
        self.add(value="shooter")
        self.add(value="dumper")
        p = self.store.read_profile(99991, 2026, "example-a")
        self.assertEqual(p["fields"]["mechanism"]["status"], "disputed")
        self.assertIsNone(p["fields"]["mechanism"]["value"])
        self.assertEqual(len(p["history"]), 2)

    def test_offline_backup_and_restore_preserves_disagreement(self):
        import shutil

        self.add(value="shooter")
        self.add(value="dumper")
        backup = Path(self.tmp.name) / "hardware-backup.sqlite3"
        self.store.backup(backup)
        restored = Path(self.tmp.name) / "hardware-restored.sqlite3"
        shutil.copyfile(backup, restored)
        profile = HardwareStore(restored).read_profile(99991, 2026, "example-a")
        self.assertEqual(profile["fields"]["mechanism"]["status"], "disputed")
        self.assertEqual(len(profile["history"]), 2)
        with self.assertRaises(FileExistsError):
            self.store.backup(backup)

    def test_revisions_append_instead_of_overwriting(self):
        old = self.add()
        new = self.add(value="hybrid", supersedes=old["claimId"])
        p = HardwareStore(self.path).read_profile(99991, 2026, "example-a")
        self.assertEqual(len(p["history"]), 2)
        self.assertEqual(p["fields"]["mechanism"]["value"], "hybrid")
        self.assertEqual(new["supersedes"], old["claimId"])
        with self.assertRaises(ValueError):
            self.add(supersedes=old["claimId"])

    def test_revision_cannot_cross_team_field_or_event(self):
        old = self.add()
        with self.assertRaises(ValueError):
            self.add(event="example-b", supersedes=old["claimId"])
        with self.assertRaises(ValueError):
            self.add(field="drivetrain", value="example", supersedes=old["claimId"])

    def test_configuration_scope_does_not_leak_between_events_or_seasons(self):
        self.add(value="shooter")
        self.add(value="dumper", event="example-b")
        self.assertEqual(
            self.store.read_profile(99991, 2026, "example-a")["fields"]["mechanism"][
                "value"
            ],
            "shooter",
        )
        self.assertEqual(
            self.store.read_profile(99991, 2026, "example-b")["fields"]["mechanism"][
                "value"
            ],
            "dumper",
        )
        self.assertEqual(
            self.store.read_profile(99991, 2027, "example-a")["fields"]["mechanism"][
                "status"
            ],
            "unknown",
        )
        self.assertEqual(
            self.store.read_profile(99991, 2026, "example-c")["fields"]["mechanism"][
                "status"
            ],
            "unknown",
        )

    def test_conflicting_unverified_suggestion_preserves_both_claims(self):
        self.add()
        self.add(value="dumper", status="unverified")
        p = self.store.read_profile(99991, 2026, "example-a")
        self.assertEqual(p["fields"]["mechanism"]["status"], "disputed")
        self.assertIsNone(p["fields"]["mechanism"]["value"])
        self.assertEqual(len(p["fields"]["mechanism"]["claims"]), 2)

    def test_season_wide_and_event_specific_claims(self):
        self.add(event=None)
        self.add(value="hybrid", event="example-b")
        self.assertEqual(
            self.store.read_profile(99991, 2026, "example-a")["fields"]["mechanism"][
                "value"
            ],
            "shooter",
        )
        self.assertEqual(
            self.store.read_profile(99991, 2026, "example-b")["fields"]["mechanism"][
                "value"
            ],
            "hybrid",
        )

    def test_reads_and_constructor_do_not_create_store(self):
        self.assertFalse(self.path.exists())
        self.store.read_profile(99991, 2026, "example-a")
        self.assertFalse(self.path.exists())

    def test_zero_capacity_is_preserved(self):
        self.add(field="hopper", value=0)
        self.assertEqual(
            self.store.read_profile(99991, 2026, "example-a")["fields"]["hopper"][
                "value"
            ],
            0,
        )

    def test_validation(self):
        for field, value in [
            ("mechanism", "laser"),
            ("hopper", True),
            ("hopper", -1),
            ("hopper", "50"),
            ("bogus", "x"),
        ]:
            with self.assertRaises(ValueError):
                self.add(field=field, value=value)
        with self.assertRaises(ValueError):
            self.store.add_claim(
                True, 2026, None, "notes", "x", "confirmed", "source", "2026-10-30"
            )
        with self.assertRaises(ValueError):
            self.store.add_claim(
                99991, 2026, None, "notes", "x", "confirmed", "", "2026-10-30"
            )
        with self.assertRaises(ValueError):
            self.store.add_claim(
                99991, 2026, None, "notes", "x", "confirmed", "source", "2026-02-30"
            )

    def test_explicit_dispute_is_not_verified(self):
        self.add(value="shooter", status="disputed")
        self.assertEqual(
            self.store.read_profile(99991, 2026, "example-a")["fields"]["mechanism"][
                "status"
            ],
            "disputed",
        )

    def test_other_fields_serialize_and_persist(self):
        for field, value in [
            ("intake", "both"),
            ("aiming", "turreted"),
            ("drivetrain", "Fictional drivetrain"),
            ("climb", "Unconfirmed demo climb"),
            ("notes", "Example limitation"),
        ]:
            self.add(field=field, value=value, status="unverified")
        p = HardwareStore(self.path).read_profile(99991, 2026, "example-a")
        self.assertEqual(len(p["history"]), 5)
        self.assertEqual(p["fields"]["aiming"]["status"], "unverified")
