"""Storage integrity, migration, backup and concurrent append checks; fictional data."""

from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hardware_db import main
from hardware_store import HardwareStore, SCHEMA_VERSION
from scout_review import ReviewQueue


class HardwareOperationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = HardwareStore(self.root / "profiles.sqlite3")

    def add(self, value="shooter", **kwargs):
        return self.store.add_claim(
            99991,
            2026,
            None,
            "mechanism",
            value,
            "confirmed",
            "Fictional fixture source",
            "2026-10-30",
            **kwargs,
        )

    def test_new_database_version_and_connection_pragmas(self):
        self.add()
        with self.store._connect() as db:
            self.assertEqual(
                db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION
            )
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_snapshot_preserves_claims_revisions_conflicts_and_review_queue(self):
        old = self.add()
        self.add("hybrid", supersedes=old["claimId"])
        self.add("dumper")
        queue = ReviewQueue(self.store)
        queue.stage_csv(
            "Team,Year,Value,Date\n99992,2026,shooter,2026-10-30\n",
            {"team": "Team", "season": "Year", "value": "Value", "observed_at": "Date"},
            {"field": "mechanism", "source": "Fictional CSV"},
        )
        before = self.store.read_profile(99991, 2026)
        snapshot = self.root / "backups/snapshot.sqlite3"
        self.store.backup(snapshot)
        restored = HardwareStore(snapshot)
        self.assertEqual(before, restored.read_profile(99991, 2026))
        self.assertEqual(queue.list_items(), ReviewQueue(restored).list_items())
        self.assertEqual(snapshot.stat().st_mode & 0o777, 0o600)
        self.add("other")
        self.assertEqual(len(restored.read_profile(99991, 2026)["history"]), 3)

    def test_backup_never_overwrites_original_existing_file_or_symlink(self):
        self.add()
        original = self.store.read_profile(99991, 2026)
        for path in (
            self.store.path,
            self.root / "existing.sqlite3",
            self.root / "link.sqlite3",
        ):
            if path.name == "existing.sqlite3":
                path.write_text("keep")
            if path.name == "link.sqlite3":
                path.symlink_to(self.store.path)
            with self.assertRaises((ValueError, FileExistsError)):
                self.store.backup(path)
        self.assertEqual(self.store.read_profile(99991, 2026), original)
        self.assertEqual((self.root / "existing.sqlite3").read_text(), "keep")

    def test_backup_includes_committed_wal_data_and_private_sidecars(self):
        self.add()
        with self.store._connect() as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT COUNT(*) FROM claims").fetchone()
            self.add("dumper")
            wal = Path(str(self.store.path) + "-wal")
            self.assertTrue(wal.is_file())
            self.assertEqual(wal.stat().st_mode & 0o777, 0o600)
            snapshot = self.root / "with-wal.sqlite3"
            self.store.backup(snapshot)
            self.assertEqual(
                len(HardwareStore(snapshot).read_profile(99991, 2026)["history"]), 2
            )

    def test_legacy_migration_is_explicit_backed_up_and_preserves_every_row(self):
        self.add()
        with self.store._connect() as db:
            db.execute("PRAGMA user_version=0")
        self.add("dumper")
        with self.store._connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
        before = self.store.read_profile(99991, 2026)
        backup = self.root / "before-migration.sqlite3"
        self.assertTrue(self.store.migrate(backup))
        self.assertEqual(self.store.read_profile(99991, 2026), before)
        self.assertEqual(HardwareStore(backup).read_profile(99991, 2026), before)
        with HardwareStore(backup)._connect(read_only=True) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertFalse(self.store.migrate(self.root / "unneeded.sqlite3"))
        self.assertFalse((self.root / "unneeded.sqlite3").exists())

    def test_future_database_schema_fails_closed(self):
        self.add()
        with self.store._connect() as db:
            db.execute("PRAGMA user_version=999")
        with self.assertRaises(ValueError):
            self.add("dumper")
        with self.assertRaises(ValueError):
            self.store.migrate(self.root / "future.sqlite3")
        self.assertFalse((self.root / "future.sqlite3").exists())

    def test_parallel_append_preserves_all_reports(self):
        self.add()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.add("dumper"), range(12)))
        profile = self.store.read_profile(99991, 2026)
        self.assertEqual(len(profile["history"]), 13)
        self.assertEqual(profile["fields"]["mechanism"]["status"], "disputed")

    def test_simultaneous_revisions_do_not_lose_history(self):
        old = self.add()

        def revise(value):
            try:
                self.add(value, supersedes=old["claimId"])
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(revise, ("hybrid", "dumper")))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(len(self.store.read_profile(99991, 2026)["history"]), 2)

    def test_import_legacy_autoaccept_entry_point_cannot_promote_answers(self):
        queue = ReviewQueue(self.store)
        result = queue.stage_csv(
            "Team,Year,Value,Date\n99991,2026,shooter,2026-10-30\n",
            {"team": "Team", "season": "Year", "value": "Value", "observed_at": "Date"},
            {"field": "mechanism", "source": "Fictional form"},
        )
        with self.assertRaises(ValueError):
            queue.accept_pit_batch(result["batchId"])
        self.assertEqual(queue.list_items()[0]["state"], "unverified")
        self.assertEqual(self.store.read_profile(99991, 2026)["history"], [])

    def test_backup_cli_safe_output(self):
        self.add()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(
                main(
                    [
                        "--database",
                        str(self.store.path),
                        "backup",
                        str(self.root / "cli.sqlite3"),
                    ]
                ),
                0,
            )
        self.assertNotIn("Fictional fixture source", out.getvalue())
        self.assertNotIn("shooter", out.getvalue())
