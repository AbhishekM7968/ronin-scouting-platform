"""Hardware-aware request/evidence integration; synthetic data, never paid calls."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pydantic import ValidationError
from combined_evidence_schema import EVIDENCE_ADAPTER
from combined_evidence_verifier import resolve_evidence, verify_strategy_evidence
from combined_strategy_llm import (
    prepare_combined_request,
    preflight_issues,
    generate_combined_strategy,
)
from combined_strategy_prompt import COMBINED_INSTRUCTIONS, PROMPT_VERSION
from combined_strategy_schema import CombinedMatchStrategy, structured_format
from combined_strategy_report import format_report
from competition_strategy_report import build_competition_strategy
from current_event_strategy import source_hash, canonical_json
from hardware_store import HardwareStore
from hardware_strategy import build_hardware_snapshot, SNAPSHOT_VERSION
from strategy_llm import StrategyLLMError
from test_phase5 import fixture_payload
from test_combined_llm_payload import package_fixture
from test_combined_strategy import combined_fixture


class CharacterCounter:
    name = "synthetic-character-counter"

    def encode(self, text, **kwargs):
        return text


class HardwareCombinedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = HardwareStore(Path(self.tmp.name) / "hardware.sqlite3")
        self.payload = package_fixture()["payload"]
        self.teams = [
            entry["teamNumber"]
            for alliance in ("red", "blue")
            for entry in self.payload[alliance].values()
        ]
        self.claim = self.store.add_claim(
            7447,
            2026,
            None,
            "aiming",
            "turreted",
            "confirmed",
            "Synthetic direct pit confirmation",
            "2026-10-30",
        )
        self.snapshot = build_hardware_snapshot(
            self.store, self.teams, 2026, "2026caoec"
        )
        self.ref = {
            "source": "hardware",
            "teamNumber": 7447,
            "snapshotVersion": SNAPSHOT_VERSION,
            "snapshotSha256": self.snapshot["snapshotSha256"],
            "claimId": self.claim["claimId"],
            "fieldPath": "/value",
            "value": "turreted",
            "whyRelevant": "Synthetic mechanism context only.",
        }

    def aware_payload(self):
        payload = deepcopy(self.payload)
        payload["hardwareSnapshot"] = deepcopy(self.snapshot)
        return payload

    def prepare(self, **kwargs):
        with (
            patch("socket.socket.connect", side_effect=AssertionError("No network")),
            patch(
                "combined_strategy_llm.OpenAI",
                side_effect=AssertionError("No paid call"),
            ),
        ):
            return prepare_combined_request(
                fixture_payload()[1],
                {},
                "2026caoec",
                tokenizer=CharacterCounter(),
                max_input_tokens=2_000_000,
                max_request_bytes=2_000_000,
                **kwargs,
            )

    def test_hardware_variant_strict_schema_and_old_variants_coexist(self):
        parsed = EVIDENCE_ADAPTER.validate_python(self.ref)
        self.assertEqual(parsed.source, "hardware")
        strategy = combined_fixture()
        strategy["matchSummary"]["evidence"].append(self.ref)
        CombinedMatchStrategy.model_validate(strategy)
        schema = structured_format()["schema"]["$defs"]["HardwareEvidence"]
        self.assertFalse(schema["additionalProperties"])
        for key in (
            "snapshotVersion",
            "snapshotSha256",
            "claimId",
            "fieldPath",
            "value",
        ):
            self.assertIn(key, schema["required"])
        for extra in (
            {"reportUuid": "invalid"},
            {"metricPath": "performance.invalid"},
            {"fieldPath": "/claims"},
            {"value": None},
        ):
            with self.assertRaises(ValidationError):
                EVIDENCE_ADAPTER.validate_python(dict(self.ref, **extra))

    def test_combined_verifier_resolves_hardware_separately_from_performance(self):
        result = resolve_evidence(self.ref, self.aware_payload())
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["value"], "turreted")
        self.assertEqual(result["alliance"], "red")
        self.assertEqual(result["field"], "aiming")
        self.assertNotIn("matchIdentity", result)
        self.assertNotIn("metricPath", result)
        self.assertEqual(result["evidenceVersion"], SNAPSHOT_VERSION)

    def test_absent_wrong_event_year_roster_or_hash_cannot_verify(self):
        for change in ("absent", "event", "year", "roster", "hash"):
            payload = self.aware_payload()
            if change == "absent":
                payload.pop("hardwareSnapshot")
            else:
                snapshot = payload["hardwareSnapshot"]
                if change == "event":
                    snapshot["tournamentKey"] = "2026other"
                if change == "year":
                    snapshot["season"] = 2025
                if change == "roster":
                    snapshot["teams"].pop("7447")
                if change == "hash":
                    snapshot["snapshotSha256"] = "0" * 64
            with self.subTest(change=change):
                self.assertEqual(
                    resolve_evidence(self.ref, payload)["status"], "invalid"
                )

    def test_invalid_hardware_reference_withholds_only_affected_section(self):
        strategy = combined_fixture()
        strategy["robotAssignments"][0]["evidence"].append(
            dict(self.ref, value="fixed")
        )
        annotated, warnings = verify_strategy_evidence(strategy, self.aware_payload())
        self.assertTrue(annotated["robotAssignments"][0]["verificationIssues"])
        self.assertFalse(annotated["autonomousPlan"]["verificationIssues"])
        self.assertTrue(any("robotAssignments[0]" in warning for warning in warnings))
        self.assertIn(
            "Withheld pending evidence review",
            format_report(annotated, self.aware_payload(), warnings),
        )
        simple = build_competition_strategy(annotated, self.aware_payload())
        self.assertIsNotNone(simple)

    def test_hardware_specific_wording_requires_same_section_hardware_evidence(self):
        strategy = combined_fixture()
        strategy["teleopPlan"]["plan"] = (
            "Use its turreted shooter during confirmed scoring opportunities."
        )
        annotated, warnings = verify_strategy_evidence(strategy, self.aware_payload())
        self.assertIn(
            "Hardware-dependent wording lacks verified hardware evidence in this section.",
            annotated["teleopPlan"]["verificationIssues"],
        )
        self.assertFalse(annotated["autonomousPlan"]["verificationIssues"])
        strategy["teleopPlan"]["evidence"].append(self.ref)
        annotated, warnings = verify_strategy_evidence(strategy, self.aware_payload())
        self.assertFalse(annotated["teleopPlan"]["verificationIssues"])

    def test_manual_checks_and_generic_scoring_do_not_create_hardware_failures(self):
        strategy = combined_fixture()
        strategy["autonomousPlan"]["manualChecksRequired"].append(
            "Confirm whether a turret is installed."
        )
        strategy["teleopPlan"]["plan"] = (
            "Keep the shooting lane clear and support scoring cycles."
        )
        annotated, warnings = verify_strategy_evidence(strategy, self.aware_payload())
        self.assertFalse(annotated["autonomousPlan"]["verificationIssues"])
        self.assertFalse(annotated["teleopPlan"]["verificationIssues"])

    def test_old_saved_payload_and_schema_continue_verifying_without_hardware(self):
        strategy = combined_fixture()
        annotated, warnings = verify_strategy_evidence(strategy, self.payload)
        self.assertEqual(warnings, [])
        self.assertNotIn("Hardware", format_report(annotated, self.payload, warnings))
        # Old plain performance references are never upgraded to hardware evidence.
        self.assertTrue(
            all(
                reference["source"] != "hardware"
                for reference in annotated["matchSummary"]["evidence"]
            )
        )

    def test_request_payload_audit_hashes_and_measurements_include_hardware(self):
        old = self.prepare()
        new = self.prepare(hardware_snapshot=self.snapshot)
        self.assertNotEqual(old["requestSha256"], new["requestSha256"])
        self.assertGreater(
            new["measurements"]["payload"]["bytes"],
            old["measurements"]["payload"]["bytes"],
        )
        self.assertGreater(
            new["measurements"]["estimatedInput"]["tokens"],
            old["measurements"]["estimatedInput"]["tokens"],
        )
        payload = new["package"]["payload"]
        self.assertEqual(
            json.loads(new["request"]["input"][1]["content"])["hardwareSnapshot"],
            self.snapshot,
        )
        self.assertEqual(
            new["package"]["auditManifest"]["payloadSha256"], source_hash(payload)
        )
        self.assertEqual(
            new["package"]["auditManifest"]["hardwareSnapshotSha256"],
            self.snapshot["snapshotSha256"],
        )
        self.assertEqual(new["requestSha256"], source_hash(new["request"]))
        self.assertEqual(
            new["package"]["size"]["bytes"], len(canonical_json(payload).encode())
        )
        new["package"]["payload"]["hardwareSnapshot"]["teams"]["7447"]["claims"][0][
            "value"
        ] = "fixed"
        self.assertEqual(
            self.snapshot["teams"]["7447"]["claims"][0]["value"], "turreted"
        )

    def test_hardware_can_exceed_budget_and_nothing_is_truncated(self):
        old = self.prepare()
        new = self.prepare(hardware_snapshot=self.snapshot)
        budget = old["measurements"]["estimatedInput"]["tokens"]
        prepared = prepare_combined_request(
            fixture_payload()[1],
            {},
            "2026caoec",
            tokenizer=CharacterCounter(),
            max_input_tokens=budget,
            hardware_snapshot=self.snapshot,
        )
        self.assertTrue(
            any("Oversized request" in issue for issue in prepared["blockers"])
        )
        self.assertEqual(
            prepared["package"]["payload"]["hardwareSnapshot"], self.snapshot
        )

    def test_wrong_snapshot_cannot_be_attached_or_sent(self):
        wrong = deepcopy(self.snapshot)
        wrong["tournamentKey"] = "2026other"
        with self.assertRaises(ValueError):
            self.prepare(hardware_snapshot=wrong)
        prepared = self.prepare(hardware_snapshot=self.snapshot)
        prepared["package"]["payload"]["hardwareSnapshot"]["season"] = 2025
        with (
            patch("combined_strategy_llm.OpenAI") as provider,
            self.assertRaises(StrategyLLMError),
        ):
            generate_combined_strategy(prepared, consent=True)
        provider.assert_not_called()
        self.assertTrue(
            any(
                "Hardware snapshot" in issue
                for issue in preflight_issues(prepared["package"]["payload"])
            )
        )

    def test_hardware_report_names_configuration_source_without_event_relabeling(self):
        strategy = combined_fixture()
        strategy["teleopPlan"]["evidence"].append(self.ref)
        annotated, warnings = verify_strategy_evidence(strategy, self.aware_payload())
        report = format_report(annotated, self.aware_payload(), warnings)
        self.assertIn('Hardware — Team 7447: aiming = "turreted"', report)
        self.assertIn("Synthetic direct pit confirmation", report)
        self.assertIn("observed: 2026-10-30", report)

    def test_prompt_enforces_separation_unknowns_and_non_inferences(self):
        self.assertEqual(PROMPT_VERSION, "10.prompt.1")
        for phrase in (
            "A turret must not imply accuracy",
            "a dumper must not imply weak scoring",
            "Hardware configuration describes physical mechanisms",
            "same section",
            "snapshotSha256",
            "fieldPath='/value'",
            "scalar leaf",
            "not a hardware characteristic",
        ):
            self.assertIn(
                phrase.casefold(), " ".join(COMBINED_INSTRUCTIONS.casefold().split())
            )
