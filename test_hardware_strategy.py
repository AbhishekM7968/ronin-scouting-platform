"""Synthetic hardware snapshot/citation contracts; no network or model calls."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hardware_store import HardwareStore
from hardware_strategy import (
    SNAPSHOT_VERSION,
    build_hardware_snapshot,
    resolve_hardware_evidence,
    snapshot_current,
    validate_snapshot,
)

TEAMS = [99991, 99992, 99993, 99994, 99995, 99996]


class HardwareSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = HardwareStore(Path(self.tmp.name) / "hardware.sqlite3")

    def add(
        self,
        field="mechanism",
        value="shooter",
        status="confirmed",
        event=None,
        team=99991,
        season=2026,
        **extra,
    ):
        return self.store.add_claim(
            team,
            season,
            event,
            field,
            value,
            status,
            "Synthetic pit source https://example.org/robot",
            "2026-10-30",
            **extra,
        )

    def snapshot(self, teams=TEAMS, season=2026, event="fixture-event"):
        return build_hardware_snapshot(self.store, teams, season, event)

    def reference(self, snapshot, claim):
        return {
            "source": "hardware",
            "teamNumber": claim["teamNumber"],
            "snapshotVersion": SNAPSHOT_VERSION,
            "snapshotSha256": snapshot["snapshotSha256"],
            "claimId": claim["claimId"],
            "fieldPath": "/value",
            "value": claim["value"],
        }

    def claims(self, snapshot, team=99991):
        return snapshot["teams"][str(team)]["claims"]

    def test_only_confirmed_applicable_hardware_is_selected(self):
        valid = self.add()
        for field, value, status in [
            ("intake", "ground", "unverified"),
            ("aiming", "turreted", "sourced"),
            ("drivetrain", "Swerve", "reported"),
            ("climb", "Level 1", "disputed"),
        ]:
            self.add(field, value, status)
        snapshot = self.snapshot()
        self.assertEqual(
            [claim["claimId"] for claim in self.claims(snapshot)], [valid["claimId"]]
        )
        self.assertEqual(len(snapshot["teams"]), 6)
        self.assertEqual(len(self.store.read_profile(99991, 2026)["history"]), 5)
        self.assertNotIn("scout", self.claims(snapshot)[0])

    def test_zero_is_preserved_and_unknown_is_not_false(self):
        zero = self.add("hopper", 0)
        self.add("climb", None)
        self.add("intake", "unknown")
        snapshot = self.snapshot()
        self.assertEqual(self.claims(snapshot)[0]["value"], 0)
        self.assertEqual(
            resolve_hardware_evidence(self.reference(snapshot, zero), snapshot)[
                "status"
            ],
            "verified",
        )
        self.assertFalse(any(claim["value"] is None for claim in self.claims(snapshot)))
        wrong = self.reference(snapshot, zero)
        wrong["value"] = False
        self.assertEqual(
            resolve_hardware_evidence(wrong, snapshot)["status"], "invalid"
        )
        wrong["value"] = 0.0
        self.assertEqual(
            resolve_hardware_evidence(wrong, snapshot)["status"], "invalid"
        )

    def test_event_confirmed_fact_overrides_season_scope_without_averaging(self):
        self.add("hopper", 50)
        event = self.add("hopper", 70, event="fixture-event")
        snapshot = self.snapshot()
        self.assertEqual(
            [claim["claimId"] for claim in self.claims(snapshot)], [event["claimId"]]
        )
        self.assertEqual(
            self.snapshot(event="other-event")["teams"]["99991"]["claims"][0]["value"],
            50,
        )

    def test_unverified_event_change_does_not_silently_reuse_season_fact(self):
        self.add()
        self.add(value="dumper", status="unverified", event="fixture-event")
        self.assertEqual(self.claims(self.snapshot()), [])
        self.assertEqual(len(self.claims(self.snapshot(event="other-event"))), 1)

    def test_same_scope_conflicts_include_unverified_contrary_reports(self):
        self.add()
        self.add(value="dumper", status="unverified")
        snapshot = self.snapshot()
        self.assertEqual(self.claims(snapshot), [])
        self.assertIn(
            {"field": "mechanism", "reason": "conflicting observations"},
            snapshot["teams"]["99991"]["omissions"],
        )

    def test_disputed_claim_blocks_otherwise_confirmed_value(self):
        self.add()
        self.add(status="disputed")
        self.assertEqual(self.claims(self.snapshot()), [])

    def test_revisions_are_preserved_but_retired_claim_is_not_citable(self):
        old = self.add()
        new = self.add(value="hybrid", supersedes=old["claimId"])
        snapshot = self.snapshot()
        self.assertEqual(
            [claim["claimId"] for claim in self.claims(snapshot)], [new["claimId"]]
        )
        self.assertEqual(len(self.store.read_profile(99991, 2026)["history"]), 2)
        self.assertEqual(
            resolve_hardware_evidence(self.reference(snapshot, old), snapshot)[
                "status"
            ],
            "invalid",
        )
        self.assertEqual(self.claims(snapshot)[0]["supersedes"], old["claimId"])

    def test_matching_confirmed_reports_remain_individual_observations(self):
        first = self.add()
        second = self.add()
        snapshot = self.snapshot()
        self.assertEqual(len(self.claims(snapshot)), 2)
        for claim in (first, second):
            result = resolve_hardware_evidence(
                self.reference(snapshot, claim), snapshot
            )
            self.assertEqual(result["status"], "verified")
            self.assertEqual(result["value"], "shooter")

    def test_different_seasons_events_and_teams_do_not_leak(self):
        self.add(season=2025)
        self.add(event="other-event")
        self.add(team=88888)
        self.assertEqual(self.claims(self.snapshot()), [])
        self.assertEqual(self.snapshot()["season"], 2026)
        self.assertEqual(self.snapshot()["tournamentKey"], "fixture-event")

    def test_snapshot_is_deterministic_private_and_read_only(self):
        self.assertFalse(self.store.path.exists())
        first = self.snapshot()
        self.assertFalse(self.store.path.exists())
        self.assertEqual(first, self.snapshot(teams=list(reversed(TEAMS))))
        self.add()
        first = self.snapshot()
        second = self.snapshot()
        self.assertEqual(first, second)
        validate_snapshot(first)
        self.assertEqual(len(first["snapshotSha256"]), 64)
        self.assertEqual(
            first["teams"]["99991"]["claims"][0]["observedAt"], "2026-10-30"
        )

    def test_snapshot_frozen_values_do_not_follow_later_store_edits(self):
        self.add()
        snapshot = self.snapshot()
        before = deepcopy(snapshot)
        self.assertTrue(snapshot_current(self.store, snapshot))
        self.add("intake", "ground")
        self.assertFalse(snapshot_current(self.store, snapshot))
        self.assertEqual(snapshot, before)
        self.add(event="other-event", value="dumper")
        self.assertEqual(snapshot, before)

    def test_applicable_unverified_revision_also_invalidates_preflight(self):
        self.add()
        snapshot = self.snapshot()
        self.add("notes", "Awaiting current drive-team check", status="unverified")
        self.assertFalse(snapshot_current(self.store, snapshot))

    def test_unrelated_team_season_and_event_do_not_invalidate(self):
        self.add()
        snapshot = self.snapshot()
        self.add(team=88888)
        self.add(season=2025)
        self.add(event="other-event")
        self.assertTrue(snapshot_current(self.store, snapshot))

    def test_invalid_rosters_are_rejected(self):
        for teams in (
            TEAMS[:5],
            TEAMS + [99997],
            [True, *TEAMS[1:]],
            [99991, *TEAMS[1:5], 99991],
        ):
            with self.assertRaises(ValueError):
                self.snapshot(teams=teams)
        for season, event in ((2026, "not/a/key"), (True, None), (1980, None)):
            with self.assertRaises(ValueError):
                self.snapshot(season=season, event=event)

    def test_tampered_snapshot_and_wrong_version_fail_closed(self):
        claim = self.add()
        snapshot = self.snapshot()
        ref = self.reference(snapshot, claim)
        for key, value in (
            ("schemaVersion", "bogus"),
            ("season", 2027),
            ("tournamentKey", "other"),
        ):
            changed = deepcopy(snapshot)
            changed[key] = value
            self.assertEqual(
                resolve_hardware_evidence(ref, changed)["status"], "invalid"
            )
        changed = deepcopy(snapshot)
        self.claims(changed)[0]["value"] = "dumper"
        self.assertEqual(resolve_hardware_evidence(ref, changed)["status"], "invalid")

    def test_citations_require_exact_match_team_claim_version_hash_and_scalar(self):
        claim = self.add()
        snapshot = self.snapshot()
        ref = self.reference(snapshot, claim)
        self.assertEqual(resolve_hardware_evidence(ref, snapshot)["status"], "verified")
        for key, value in (
            ("teamNumber", 99992),
            ("teamNumber", True),
            ("claimId", "missing"),
            ("snapshotVersion", "old"),
            ("snapshotSha256", "0" * 64),
            ("fieldPath", "/"),
            ("fieldPath", "/claims"),
            ("value", "dumper"),
            ("value", {"mechanism": "shooter"}),
        ):
            changed = deepcopy(ref)
            changed[key] = value
            self.assertEqual(
                resolve_hardware_evidence(changed, snapshot)["status"],
                "invalid",
                (key, value),
            )

    def test_missing_null_and_non_object_evidence_fail_cleanly(self):
        self.add()
        snapshot = self.snapshot()
        for value in (None, {}, [], {"source": "hardware", "value": None}):
            self.assertEqual(
                resolve_hardware_evidence(value, snapshot)["status"], "invalid"
            )
