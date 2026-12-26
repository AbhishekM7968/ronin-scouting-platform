"""Synthetic durable identity, workspace, payment-race, backup and restart tests."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
import json
import sqlite3
import threading

from current_event_strategy import source_hash
from platform_store import PlatformStore, AccessDenied, StateConflict, user_identity


def prepared(match="QM1"):
    request = {"model": "offline-only", "input": [{"role": "user", "content": match}]}
    return {
        "request": request,
        "requestSha256": source_hash(request),
        "blockers": [],
        "maxInputTokens": 200000,
        "measurements": {"estimatedInput": {"tokens": 10, "bytes": 100}},
    }


class PlatformStoreTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "platform.sqlite3"
        self.now = 1000.0
        self.store = PlatformStore(self.path, clock=lambda: self.now)
        self.a = self.store.put_user("https://fixture.invalid", "alice", "admin", True)
        self.b = self.store.put_user("https://fixture.invalid", "bob", "admin", True)
        self.scout = self.store.put_user("https://fixture.invalid", "scout")

    def workspace(self, user=None):
        return self.store.create_workspace(
            (user or self.a)["id"], {"event": "fixture", "match": "QM1"}
        )

    def ready(self, user=None, match="QM1", hardware="hardware-one"):
        user = user or self.a
        w = self.workspace(user)
        return self.store.prepare_request(
            w["id"],
            user["id"],
            prepared(match),
            hardware,
            expected_revision=w["revision"],
        )

    def test_stable_identity_role_and_revision_no_auto_membership(self):
        self.assertEqual(
            user_identity("issuer", "subject"), user_identity("issuer", "subject")
        )
        self.assertIsNone(self.store.find_user("issuer", "unknown"))
        old = self.a
        changed = self.store.put_user(
            old["issuer"], old["subject"], "scout", expected_revision=old["revision"]
        )
        self.assertEqual(changed["id"], old["id"])
        self.assertEqual(changed["revision"], old["revision"] + 1)
        with self.assertRaises(StateConflict):
            self.store.put_user(
                old["issuer"],
                old["subject"],
                "admin",
                expected_revision=old["revision"],
            )
        with self.assertRaises(ValueError):
            self.store.put_user("issuer", "scout", "scout", True)

    def test_sessions_hashed_expiring_durable_revoked_and_revision_bound(self):
        session = self.store.create_session(self.a["id"], 300)
        self.assertNotEqual(session["token"], session["csrf"])
        with sqlite3.connect(self.path) as db:
            self.assertNotEqual(
                db.execute("SELECT token_hash FROM sessions").fetchone()[0],
                session["token"],
            )
        second = PlatformStore(self.path, clock=lambda: self.now)
        self.assertEqual(
            second.resolve_session(session["token"])["user"]["id"], self.a["id"]
        )
        self.now += 301
        self.assertIsNone(second.resolve_session(session["token"]))
        session = self.store.create_session(self.a["id"])
        self.store.revoke_session(session["token"])
        self.assertIsNone(second.resolve_session(session["token"]))
        session = self.store.create_session(self.a["id"])
        self.store.put_user(self.a["issuer"], self.a["subject"], "lead", False)
        self.assertIsNone(second.resolve_session(session["token"]))

    def test_auth_flow_one_use_wrong_browser_and_expiry(self):
        self.store.create_auth_flow("s", "browser", "n", "v", self.now + 60)
        self.assertIsNone(self.store.consume_auth_flow("s", "wrong"))
        self.assertIsNone(self.store.consume_auth_flow("s", "browser"))
        self.store.create_auth_flow(
            "s2", "browser", "n", "v", self.now + 60, "https://evil.invalid"
        )
        row = self.store.consume_auth_flow("s2", "browser")
        self.assertEqual(row["return_view"], "lead")
        self.assertIsNone(self.store.consume_auth_flow("s2", "browser"))
        self.store.create_auth_flow("s3", "browser", "n", "v", self.now + 60)
        self.now += 61
        self.assertIsNone(self.store.consume_auth_flow("s3", "browser"))

    def test_login_throttle_is_durable_and_windowed(self):
        for _ in range(5):
            self.assertTrue(self.store.allow_login("client-fixture"))
        second = PlatformStore(self.path, clock=lambda: self.now)
        self.assertFalse(second.allow_login("client-fixture"))
        self.assertTrue(second.allow_login("other-fixture"))
        self.now += 301
        self.assertTrue(second.allow_login("client-fixture"))

    def test_two_users_independent_owned_workspaces_and_refresh(self):
        a = self.workspace()
        b = self.workspace(self.b)
        self.store.save_workspace(
            a["id"], self.a["id"], {"event": "event-A"}, a["revision"]
        )
        second = PlatformStore(self.path)
        self.assertEqual(
            second.get_workspace(a["id"], self.a["id"])["state"], {"event": "event-A"}
        )
        self.assertEqual(
            second.get_workspace(b["id"], self.b["id"])["state"]["event"], "fixture"
        )
        with self.assertRaises(AccessDenied):
            second.get_workspace(a["id"], self.b["id"])
        with self.assertRaises(AccessDenied):
            second.save_workspace(a["id"], self.b["id"], {}, a["revision"])
        with self.assertRaises(AccessDenied):
            self.workspace(self.scout)

    def test_stale_writes_are_rejected_without_overwrite(self):
        w = self.workspace()
        self.store.save_workspace(
            w["id"], self.a["id"], {"match": "QM2"}, w["revision"]
        )
        with self.assertRaises(StateConflict):
            self.store.save_workspace(
                w["id"], self.a["id"], {"match": "QM3"}, w["revision"]
            )
        self.assertEqual(
            self.store.get_workspace(w["id"], self.a["id"])["state"]["match"], "QM2"
        )

    def test_request_approval_exact_frozen_and_edit_invalidates(self):
        w = self.ready()
        copy = w["prepared"]
        copy["request"]["input"][0]["content"] = "mutated caller copy"
        self.assertEqual(
            self.store.get_workspace(w["id"], self.a["id"])["prepared"], prepared()
        )
        with self.assertRaises(StateConflict):
            self.store.approve_request(w["id"], self.a["id"], "wrong")
        w = self.store.approve_request(w["id"], self.a["id"], w["request_hash"])
        self.assertEqual(w["status"], "approved")
        changed = self.store.save_workspace(
            w["id"], self.a["id"], {"match": "QM2"}, w["revision"]
        )
        self.assertIsNone(changed["approved_hash"])
        self.assertIsNone(changed["prepared"])
        with self.assertRaises(StateConflict):
            self.store.claim_generation(
                w["id"], self.a["id"], w["request_hash"], "hardware-one"
            )

    def test_unmeasured_or_bad_hash_never_prepares(self):
        w = self.workspace()
        for change in ("hash", "tokens", "blockers"):
            p = prepared()
            if change == "hash":
                p["requestSha256"] = "wrong"
            elif change == "tokens":
                p["measurements"]["estimatedInput"]["tokens"] = None
            else:
                p["blockers"] = ["fixture blocker"]
            with self.assertRaises(ValueError):
                self.store.prepare_request(
                    w["id"], self.a["id"], p, expected_revision=w["revision"]
                )

    def test_claim_requires_current_permission_owner_consent_and_hardware(self):
        w = self.ready()
        with self.assertRaises(StateConflict):
            self.store.claim_generation(
                w["id"], self.a["id"], w["request_hash"], "hardware-one"
            )
        with self.assertRaises(AccessDenied):
            self.store.claim_generation(
                w["id"], self.b["id"], w["request_hash"], "hardware-one", consent=True
            )
        with self.assertRaises(StateConflict):
            self.store.claim_generation(
                w["id"], self.a["id"], w["request_hash"], "changed", consent=True
            )
        self.store.put_user(self.a["issuer"], self.a["subject"], "lead", False)
        with self.assertRaises(AccessDenied):
            self.store.claim_generation(
                w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
            )

    def test_two_workers_claim_exactly_one_mocked_provider_call(self):
        w = self.ready()
        barrier = threading.Barrier(2)
        provider = Mock(return_value={"saved": "result"})

        def worker():
            store = PlatformStore(self.path)
            barrier.wait()
            try:
                claim = store.claim_generation(
                    w["id"],
                    self.a["id"],
                    w["request_hash"],
                    "hardware-one",
                    consent=True,
                )
            except StateConflict:
                return "blocked"
            result = provider(claim["prepared"])
            store.finish_generation(
                claim["id"], self.a["id"], "succeeded", result, {"inputTokens": 10}
            )
            return "succeeded"

        with ThreadPoolExecutor(max_workers=2) as pool:
            out = list(pool.map(lambda _: worker(), range(2)))
        self.assertEqual(sorted(out), ["blocked", "succeeded"])
        provider.assert_called_once()
        self.assertEqual(
            self.store.get_workspace(w["id"], self.a["id"])["status"], "succeeded"
        )

    def test_restart_and_uncertain_outcome_never_retry(self):
        w = self.ready()
        claim = self.store.claim_generation(
            w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
        )
        second = PlatformStore(self.path)
        self.assertTrue(
            second.get_attempt(claim["id"], self.a["id"])["outcomeUncertain"]
        )
        for op in (
            lambda: second.claim_generation(
                w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
            ),
            lambda: second.save_workspace(w["id"], self.a["id"], {}, 2),
        ):
            with self.assertRaises(StateConflict):
                op()
        second.finish_generation(claim["id"], self.a["id"], "uncertain")
        with self.assertRaises(StateConflict):
            second.finish_generation(claim["id"], self.a["id"], "succeeded", {})
        with self.assertRaises(StateConflict):
            second.claim_generation(
                w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
            )

    def test_request_hash_unique_across_users_and_new_workspaces(self):
        a = self.ready()
        self.store.claim_generation(
            a["id"], self.a["id"], a["request_hash"], "hardware-one", consent=True
        )
        b = self.ready(self.b)
        with self.assertRaises(StateConflict):
            self.store.claim_generation(
                b["id"], self.b["id"], b["request_hash"], "hardware-one", consent=True
            )
        c = self.ready(self.b, match="QM2")
        claim = self.store.claim_generation(
            c["id"], self.b["id"], c["request_hash"], "hardware-one", consent=True
        )
        with self.assertRaises(AccessDenied):
            self.store.get_attempt(claim["id"], self.a["id"])

    def test_backup_restore_preserves_owners_claims_and_no_session_tokens_in_audit(
        self,
    ):
        w = self.ready()
        claim = self.store.claim_generation(
            w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
        )
        session = self.store.create_session(self.a["id"])
        target = Path(self.tmp.name) / "backup.sqlite3"
        self.store.backup(target)
        restored = PlatformStore(target, clock=lambda: self.now)
        self.assertEqual(
            restored.get_workspace(w["id"], self.a["id"])["status"], "claimed"
        )
        self.assertTrue(
            restored.get_attempt(claim["id"], self.a["id"])["outcomeUncertain"]
        )
        self.assertNotIn(session["token"], json.dumps(restored.audit_events()))
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.store.backup(target)

    def test_future_or_unversioned_existing_schema_rejected(self):
        other = Path(self.tmp.name) / "future.sqlite3"
        with sqlite3.connect(other) as db:
            db.execute("PRAGMA user_version=99")
        with self.assertRaises(ValueError):
            PlatformStore(other)
        other.unlink()
        other.touch()
        with self.assertRaises(ValueError):
            PlatformStore(other)

    def test_disabled_account_cannot_read_old_workspace_or_create_session(self):
        w = self.workspace()
        self.store.put_user(self.a["issuer"], self.a["subject"], "lead", True, False)
        with self.assertRaises(AccessDenied):
            self.store.get_workspace(w["id"], self.a["id"])
        with self.assertRaises(AccessDenied):
            self.store.create_session(self.a["id"])

    def test_disabled_user_outcome_can_be_recorded_but_not_read(self):
        w = self.ready()
        claim = self.store.claim_generation(
            w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
        )
        self.store.put_user(self.a["issuer"], self.a["subject"], "scout", False, False)
        row = self.store.finish_generation(
            claim["id"], self.a["id"], "succeeded", {"saved": "private-output"}
        )
        self.assertEqual(row["status"], "succeeded")
        with self.assertRaises(AccessDenied):
            self.store.get_attempt(claim["id"], self.a["id"])

    def test_restore_to_new_path_revokes_authentication_and_preserves_paid_claims(self):
        from platform_store import restore_platform_backup

        w = self.ready()
        claim = self.store.claim_generation(
            w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
        )
        session = self.store.create_session(self.a["id"])
        self.store.create_auth_flow(
            "state", "browser", "nonce", "verifier", self.now + 300
        )
        snapshot = Path(self.tmp.name) / "snapshot.sqlite3"
        self.store.backup(snapshot)
        restored = restore_platform_backup(
            snapshot, Path(self.tmp.name) / "restored.sqlite3"
        )
        self.assertIsNone(restored.resolve_session(session["token"]))
        self.assertIsNone(restored.consume_auth_flow("state", "browser", now=self.now))
        self.assertTrue(
            restored.get_attempt(claim["id"], self.a["id"])["outcomeUncertain"]
        )
        with self.assertRaises(FileExistsError):
            restore_platform_backup(snapshot, self.path)
        self.assertEqual(
            self.store.get_workspace(w["id"], self.a["id"])["status"], "claimed"
        )

    def test_member_management_is_admin_only_existing_and_compare_and_swap(self):
        admin = self.store.put_user("https://fixture.invalid", "admin", "admin")
        self.a = self.store.put_user("https://fixture.invalid", "alice", "lead", True)
        self.b = self.store.put_user("https://fixture.invalid", "bob", "lead", True)
        session = self.store.create_session(self.b["id"])
        with self.assertRaises(AccessDenied):
            self.store.update_member(
                self.a["id"], self.b["id"], "scout", False, True, self.b["revision"]
            )
        with self.assertRaises(AccessDenied):
            self.store.update_member(admin["id"], "unknown-id", "scout", False, True, 1)
        self.assertEqual(len(self.store.list_users()), 4)
        changed = self.store.update_member(
            admin["id"], self.b["id"], "scout", False, True, self.b["revision"]
        )
        self.assertEqual(changed["role"], "scout")
        self.assertEqual(changed["revision"], self.b["revision"] + 1)
        self.assertIsNone(self.store.resolve_session(session["token"]))
        with self.assertRaises(StateConflict):
            self.store.update_member(
                admin["id"], self.b["id"], "lead", True, True, self.b["revision"]
            )

    def test_last_active_administrator_cannot_be_disabled_or_demoted(self):
        admin = self.store.put_user("https://fixture.invalid", "admin", "admin")
        self.store.put_user("https://fixture.invalid", "alice", "lead", True)
        self.store.put_user("https://fixture.invalid", "bob", "lead", True)
        for role, active in (("lead", True), ("admin", False), ("scout", False)):
            with self.assertRaises(StateConflict):
                self.store.update_member(
                    admin["id"], admin["id"], role, False, active, admin["revision"]
                )
        second = self.store.put_user("https://fixture.invalid", "admin-two", "admin")
        changed = self.store.update_member(
            second["id"], admin["id"], "scout", False, False, admin["revision"]
        )
        self.assertFalse(changed["active"])
        self.assertEqual(changed["role"], "scout")
        self.assertTrue(self.store.get_user(second["id"])["active"])

    def test_admin_diagnostics_only_returns_safe_counts(self):
        admin = self.store.put_user("https://fixture.invalid", "admin", "admin")
        w = self.ready()
        self.store.claim_generation(
            w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
        )
        self.a = self.store.put_user("https://fixture.invalid", "alice", "lead", True)
        with self.assertRaises(AccessDenied):
            self.store.diagnostics(self.a["id"])
        result = self.store.diagnostics(admin["id"])
        self.assertEqual(result["pendingAttempts"], 1)
        self.assertEqual(result["generations"]["claimed"], 1)
        self.assertEqual(result["users"]["total"], 4)
        self.assertEqual(result["workspaces"], 1)
        for private in (
            "alice",
            "bob",
            "fixture.invalid",
            "request_hash",
            "input",
            "csrf",
            "token",
        ):
            self.assertNotIn(private, json.dumps(result))

    def test_ui_draft_update_preserves_frozen_request_and_rejects_claimed_or_stale(
        self,
    ):
        w = self.ready()
        changed = self.store.update_workspace_state(
            w["id"],
            self.a["id"],
            {"ui": {"import_draft": {"text": "synthetic CSV"}}},
            w["revision"],
        )
        self.assertEqual(changed["prepared"], w["prepared"])
        self.assertEqual(changed["status"], "prepared")
        self.assertEqual(changed["request_hash"], w["request_hash"])
        with self.assertRaises(StateConflict):
            self.store.update_workspace_state(w["id"], self.a["id"], {}, w["revision"])
        self.store.claim_generation(
            w["id"], self.a["id"], w["request_hash"], "hardware-one", consent=True
        )
        with self.assertRaises(StateConflict):
            self.store.update_workspace_state(
                w["id"], self.a["id"], {}, changed["revision"] + 1
            )
