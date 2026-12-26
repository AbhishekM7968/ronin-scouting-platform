"""Real durable claim + existing verifier/output pipeline, with provider mocked."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import threading
from unittest import TestCase
from unittest.mock import patch

from ai_workflow import write_outputs
from combined_strategy_llm import prepare_combined_request
from competition_web_backend import CompetitionBackend, CompetitionError
from durable_strategy import DurableBackend
from hardware_store import HardwareStore
from platform_store import PlatformStore
from strategy_llm import StrategyLLMError


class FixtureCounter:
    name = "synthetic-offline-token-counter"

    def encode(self, text, **kwargs):
        return [0] * max(1, len(text) // 10)


def preflight_fixture(label="QM1", hardware=None, alliance="red"):
    from test_phase5 import fixture_payload
    from test_current_event_llm_payload import event_fixture

    historical = fixture_payload()[1]
    historical["matchContext"]["event"] = "Synthetic Orange County " + label
    historical["matchContext"]["ourAlliance"] = alliance
    return prepare_combined_request(
        historical,
        {"7447": event_fixture()},
        "2026caoec",
        tokenizer=FixtureCounter(),
        max_input_tokens=200000,
        max_request_bytes=2_000_000,
        hardware_snapshot=hardware,
    )


def fake_prepare(backend, alliance, budget):
    if backend.selected is None:
        raise ValueError("Select a match first.")
    backend.folder = backend.output / secrets.token_hex(12)
    backend.folder.mkdir(parents=True)
    backend.prepared = preflight_fixture(backend.selected["label"], alliance=alliance)
    write_outputs(backend.folder, {"combined_preflight.json": backend.prepared})


class DurableStrategyTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = PlatformStore(self.root / "platform.sqlite3")
        self.user = self.store.put_user("fixture", "owner", "admin", True)
        self.hardware = HardwareStore(self.root / "hardware.sqlite3")
        self.output = self.root / "runs"

    def ready(self, label="QM1", hardware=None):
        folder = self.output / secrets.token_hex(12)
        folder.mkdir(parents=True)
        prepared = preflight_fixture(label, hardware)
        write_outputs(folder, {"combined_preflight.json": prepared})
        workspace = self.store.create_workspace(
            self.user["id"], {"event": "2026caoec", "run": folder.name}
        )
        row = self.store.prepare_request(
            workspace["id"],
            self.user["id"],
            prepared,
            hardware["snapshotSha256"] if hardware else "",
            expected_revision=workspace["revision"],
        )
        return row

    def backend(self, row):
        return DurableBackend(
            self.output, self.store, row, self.user["id"], self.hardware
        )

    def test_two_workers_issue_one_mocked_provider_call_and_run_real_verifier(self):
        from test_combined_strategy import combined_fixture
        from combined_evidence_verifier import verify_strategy_evidence

        row = self.ready()
        barrier = threading.Barrier(2)

        def execute():
            store = PlatformStore(self.store.path)
            backend = DurableBackend(
                self.output,
                store,
                store.get_workspace(row["id"], self.user["id"]),
                self.user["id"],
                self.hardware,
            )
            barrier.wait()
            try:
                backend.generate()
                return "succeeded"
            except CompetitionError:
                return "blocked"

        with (
            patch("socket.socket.connect", side_effect=AssertionError("No network")),
            patch(
                "competition_web_backend.generate_combined_strategy",
                return_value=(combined_fixture(), {"inputTokens": 10}),
            ) as provider,
            patch(
                "competition_web_backend.verify_strategy_evidence",
                wraps=verify_strategy_evidence,
            ) as verifier,
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                out = list(pool.map(lambda _: execute(), range(2)))
        self.assertEqual(sorted(out), ["blocked", "succeeded"])
        provider.assert_called_once()
        verifier.assert_called_once()
        reopened = self.backend(self.store.get_workspace(row["id"], self.user["id"]))
        self.assertIsNotNone(reopened.result)
        self.assertIn("verificationWarnings", reopened.details)
        self.assertTrue((reopened.folder / "competition_strategy.json").exists())

    def test_provider_failure_stays_uncertain_across_restart_no_retry(self):
        row = self.ready()
        with patch(
            "competition_web_backend.generate_combined_strategy",
            side_effect=StrategyLLMError("Synthetic uncertain outcome"),
        ) as provider:
            with self.assertRaises(StrategyLLMError):
                self.backend(row).generate()
            fresh = self.store.get_workspace(row["id"], self.user["id"])
            self.assertEqual(fresh["status"], "uncertain")
            with self.assertRaises(CompetitionError):
                self.backend(fresh).generate()
            with self.assertRaises(CompetitionError):
                self.backend(row).generate()
            provider.assert_called_once()

    def test_current_paid_permission_revocation_blocks_before_provider(self):
        row = self.ready()
        self.store.put_user("fixture", "owner", "lead", False)
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            with self.assertRaises(CompetitionError):
                self.backend(row).generate()
            provider.assert_not_called()
        self.assertEqual(
            self.store.get_workspace(row["id"], self.user["id"])["status"], "prepared"
        )

    def test_changed_hardware_snapshot_blocks_before_claim_and_provider(self):
        from hardware_strategy import build_hardware_snapshot

        p = preflight_fixture()["package"]["payload"]
        teams = [int(t) for a in ("red", "blue") for t in p[a]]
        snapshot = build_hardware_snapshot(self.hardware, teams, 2026, "2026caoec")
        row = self.ready(hardware=snapshot)
        self.hardware.add_claim(
            7447,
            2026,
            None,
            "mechanism",
            "shooter",
            "confirmed",
            "Synthetic direct verification",
            "2026-10-30",
        )
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            with self.assertRaises(CompetitionError):
                self.backend(row).generate()
            provider.assert_not_called()
        self.assertEqual(
            self.store.get_workspace(row["id"], self.user["id"])["status"], "prepared"
        )

    def test_legacy_lead_paid_flag_never_authorizes_generation(self):
        row = self.ready()
        self.store.put_user("fixture", "owner", "lead", True)
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            with self.assertRaises(CompetitionError):
                self.backend(row).generate()
            provider.assert_not_called()
        self.assertEqual(
            self.store.get_workspace(row["id"], self.user["id"])["status"], "prepared"
        )

    def test_hardware_writer_waits_until_paid_claim_is_committed(self):
        from hardware_strategy import build_hardware_snapshot

        p = preflight_fixture()["package"]["payload"]
        teams = [int(t) for a in ("red", "blue") for t in p[a]]
        snapshot = build_hardware_snapshot(self.hardware, teams, 2026, "2026caoec")
        row = self.ready(hardware=snapshot)
        claim_entered = threading.Event()
        release_claim = threading.Event()
        writer_started = threading.Event()
        writer_done = threading.Event()
        original = self.store.claim_generation

        def paused_claim(*args, **kwargs):
            claim_entered.set()
            self.assertTrue(release_claim.wait(3))
            return original(*args, **kwargs)

        def generate():
            try:
                self.backend(row).generate()
            except StrategyLLMError:
                pass

        def edit():
            writer_started.set()
            HardwareStore(self.hardware.path).add_claim(
                7447,
                2026,
                None,
                "mechanism",
                "shooter",
                "confirmed",
                "Synthetic direct verification",
                "2026-10-30",
            )
            writer_done.set()

        with (
            patch.object(self.store, "claim_generation", side_effect=paused_claim),
            patch(
                "competition_web_backend.generate_combined_strategy",
                side_effect=StrategyLLMError("Synthetic stop"),
            ),
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                generation = pool.submit(generate)
                self.assertTrue(claim_entered.wait(3))
                writer = pool.submit(edit)
                self.assertTrue(writer_started.wait(3))
                self.assertFalse(writer_done.wait(0.2))
                release_claim.set()
                generation.result(timeout=5)
                writer.result(timeout=5)
        self.assertTrue(writer_done.is_set())
        reopened = PlatformStore(self.store.path).get_workspace(
            row["id"], self.user["id"]
        )
        self.assertEqual(reopened["status"], "uncertain")
        with patch("competition_web_backend.generate_combined_strategy") as provider:
            with self.assertRaises(CompetitionError):
                self.backend(reopened).generate()
            provider.assert_not_called()

    def test_snapshot_source_request_is_frozen_not_mutated_caller_copy(self):
        row = self.ready()
        backend = self.backend(row)
        before = deepcopy(row["prepared"])
        backend.prepared["request"]["model"] = "mutated-caller-request"
        with patch(
            "competition_web_backend.generate_combined_strategy",
            side_effect=StrategyLLMError("Test stop"),
        ) as provider:
            with self.assertRaises(StrategyLLMError):
                backend.generate()
        self.assertEqual(provider.call_args.args[0]["request"], before["request"])
