"""Offline tests for one-time, explicitly provisioned Google identity."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from platform_store import PlatformStore, StateConflict


class BootstrapTests(TestCase):
    def test_only_one_worker_can_bootstrap_and_restart_cannot_repeat(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "platform.sqlite3"
            PlatformStore(path)

            def attempt(subject):
                try:
                    return PlatformStore(path).bootstrap_google_admin(subject)[
                        "subject"
                    ]
                except StateConflict:
                    return None

            with ThreadPoolExecutor(max_workers=2) as pool:
                result = list(pool.map(attempt, ["123456789", "987654321"]))
            self.assertEqual(sum(value is not None for value in result), 1)
            with self.assertRaises(StateConflict):
                PlatformStore(path).bootstrap_google_admin("555555555")

    def test_existing_member_blocks_bootstrap(self):
        with TemporaryDirectory() as root:
            store = PlatformStore(Path(root) / "platform.sqlite3")
            store.put_user("fixture", "existing", "scout")
            with self.assertRaises(StateConflict):
                store.bootstrap_google_admin("123456789")
