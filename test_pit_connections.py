"""Offline end-to-end source + Sheet imports, review, provenance and duplicates."""

import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from hardware_store import HardwareStore
from scout_review import ReviewQueue
from pit_sheet_sync import (
    PitSheetSync,
    values_csv,
    sheet_id,
    read_sheet,
    safe_credential_path,
)
from hardware_research import extract_findings, stage_research, source_url


class PitConnectionTests(TestCase):
    def test_response_sync_configuration_persists_and_validates(self):
        self.sync.save_response_config(self.url, "Responses", 2026, "2026cabl")
        self.assertEqual(self.sync.response_config()["event"], "2026cabl")
        with self.assertRaises(ValueError):
            self.sync.save_response_config(
                "https://example.com/x", "Responses", 2026, "2026cabl"
            )

    def test_summary_preserves_disagreement_and_escapes_text(self):
        from hardware_web_view import pit_answers

        reports = [
            {"event": "2026cabl", "answers": {"Drivebase Type": "Swerve"}},
            {"event": "2026cabl", "answers": {"Drivebase Type": "<other>"}},
        ]
        self.assertEqual(
            pit_answers(reports, "Drivebase Type"),
            [("Swerve", "2026cabl"), ("<other>", "2026cabl")],
        )

    def test_render_secret_link_must_stay_inside_secret_mount(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "secrets"
            root.mkdir()
            version = root / "version"
            version.mkdir()
            target = version / "token"
            target.write_text("test")
            link = root / "token"
            link.symlink_to(target)
            self.assertTrue(safe_credential_path(link, root))
            link.unlink()
            outside = Path(folder) / "outside"
            outside.write_text("test")
            link.symlink_to(outside)
            self.assertFalse(safe_credential_path(link, root))
            other = Path(folder) / "other"
            other.symlink_to(target)
            self.assertFalse(safe_credential_path(other, root))

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.hardware = HardwareStore(self.root / "profiles.sqlite3")
        self.queue = ReviewQueue(self.hardware)
        self.rows = [
            ["Team", "Year", "Observed", "Drive", "Hopper"],
            ["99991", "2026", "2026-10-30", "Swerve", "0"],
        ]
        self.sync = PitSheetSync(
            self.root, self.queue, reader=lambda _id, _tab: self.rows
        )
        self.mapping = {
            "team": "Team",
            "season": "Year",
            "observed_at": "Observed",
            "drivetrain": "Drive",
            "hopper": "Hopper",
        }
        self.url = (
            "https://docs.google.com/spreadsheets/d/FictionalSheetForOfflineTests/edit"
        )

    def save(self, enabled=True):
        self.sync.save(self.url, "Actual response tab", self.mapping, {}, enabled)

    def test_private_sheet_id_not_form_or_arbitrary_host(self):
        self.assertEqual(sheet_id(self.url), "FictionalSheetForOfflineTests")
        for value in (
            "https://evil.example/spreadsheets/d/abcdef123456/edit",
            "https://docs.google.com/forms/d/abc/viewform",
            "https://user:pass@docs.google.com/spreadsheets/d/abcdef123456/edit",
        ):
            with self.assertRaises(ValueError):
                sheet_id(value)

    def test_sync_queues_unverified_answers_preserving_zero_and_source(self):
        self.save()
        result = self.sync.sync()
        self.assertEqual(result["added"], 2)
        self.assertEqual(
            self.hardware.read_profile(99991, 2026)["fields"]["hopper"]["status"],
            "unknown",
        )
        items = self.queue.list_items()
        self.assertTrue(all(item["state"] == "unverified" for item in items))
        hopper = next(item for item in items if item["field"] == "hopper")
        self.assertEqual(hopper["value"], 0)
        self.assertIn("docs.google.com/spreadsheets", hopper["source"])
        self.assertIsNone(
            self.hardware.read_profile(99991, 2026)["fields"]["hopper"]["value"]
        )
        self.queue.review(hopper["itemId"], "approve", "Demo lead")
        self.assertEqual(
            self.hardware.read_profile(99991, 2026)["fields"]["hopper"]["value"], 0
        )

    def test_repeat_sync_deduplicates_and_new_rows_arrive(self):
        self.save()
        self.sync.sync()
        self.assertEqual(self.sync.sync()["added"], 0)
        self.rows.append(["99992", "2026", "2026-10-30", "Tank", "40"])
        result = self.sync.sync()
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["duplicates"], 2)

    def test_conflicting_answers_survive_as_separate_claims(self):
        self.rows.append(["99991", "2026", "2026-10-30", "Tank", "40"])
        self.save()
        self.sync.sync()
        self.assertEqual(self.hardware.read_profile(99991, 2026)["history"], [])
        for item in self.queue.list_items():
            self.queue.review(item["itemId"], "approve", "Demo lead")
        self.assertEqual(
            self.hardware.read_profile(99991, 2026)["fields"]["hopper"]["status"],
            "disputed",
        )

    def test_missing_observation_date_not_inferred_from_submission_time(self):
        self.mapping.pop("observed_at")
        with self.assertRaises(ValueError):
            self.save()

    def test_no_access_or_failed_sync_preserves_existing_records_and_no_raw_error(self):
        self.save()
        self.sync.sync()
        before = len(self.queue.list_items())
        self.sync.reader = lambda *_: (_ for _ in ()).throw(
            ValueError("sensitive authentication error")
        )
        result = self.sync.sync()
        self.assertEqual(result["state"], "error")
        self.assertNotIn("sensitive", str(result))
        self.assertEqual(len(self.queue.list_items()), before)

    def test_changed_headers_fail_explicitly_without_overwriting(self):
        self.save()
        self.rows[0][0] = "Changed"
        self.assertEqual(self.sync.sync()["state"], "error")
        self.assertEqual(self.queue.list_items(), [])

    def test_unsupported_enum_flagged_not_guessed(self):
        self.mapping["aiming"] = "Drive"
        self.rows[1][3] = "Turret-like prototype"
        self.save()
        result = self.sync.sync()
        self.assertEqual(result["state"], "partial")
        self.assertGreater(result["invalid"], 0)

    def test_sheet_rows_padded_and_limits_not_truncated(self):
        text, _ = values_csv([["A", "B"], ["x"]])
        self.assertIn("x,", text)
        with self.assertRaises(ValueError):
            values_csv([["A"]] + [["x"]] * 501)
        with self.assertRaises(ValueError):
            values_csv([["A", "A"], ["x"]])

    def test_credentials_absent_never_calls_google(self):
        with (
            patch("pit_sheet_sync.Path.is_file", return_value=False),
            patch("requests.get") as get,
            self.assertRaises(ValueError),
        ):
            read_sheet("Fictional", "Tab")
        get.assert_not_called()

    def test_disabled_config_and_constructor_make_no_network_calls(self):
        self.save(False)
        with patch.object(self.sync, "sync") as run:
            self.sync.start()
            self.sync.stop()
            self.sync.thread.join(timeout=1)
        run.assert_not_called()

    def test_structured_research_is_suggestion_until_approved(self):
        text = "Scoring mechanism: Shooter\nDrivetrain: Swerve\nHopper capacity: 80 fuel\nShooter configuration: Turret"
        url = "https://raw.githubusercontent.com/demo/robot/main/2026.md"
        result = stage_research(
            self.queue,
            self.root / "research",
            99991,
            2026,
            url,
            "2026-10-10",
            "Demo researcher",
            reader=lambda _: text,
        )
        self.assertEqual(result["added"], 4)
        self.assertEqual(
            self.hardware.read_profile(99991, 2026)["fields"]["mechanism"]["status"],
            "unknown",
        )
        item = next(i for i in self.queue.list_items() if i["field"] == "mechanism")
        self.assertIn("Supporting text: Scoring mechanism: Shooter", item["source"])
        self.assertIn(url, item["source"])
        self.queue.review(item["itemId"], "approve", "Demo lead")
        self.assertEqual(
            self.hardware.read_profile(99991, 2026)["fields"]["mechanism"]["value"],
            "shooter",
        )

    def test_narrative_negation_ambiguous_and_planned_values_not_extracted(self):
        text = "We might add a turret.\nScoring mechanism: not a shooter\nShooter configuration: turret (planned)\nHopper capacity: about 80\nIntake: no intake\nClimbing: maybe L3"
        self.assertEqual(extract_findings(text), [])

    def test_research_cannot_fetch_internal_or_authenticated_destinations(self):
        for url in (
            "http://localhost/x",
            "https://127.0.0.1/x",
            "https://raw.githubusercontent.com.evil.example/a/b/c.md",
            "https://raw.githubusercontent.com/a/b/main/x.md?token=abc",
        ):
            with self.assertRaises(ValueError):
                source_url(url)

    def test_repeated_research_deduplicates_without_erasing_conflicts(self):
        url = "https://www.chiefdelphi.com/t/robot/12345"
        for value in ("Shooter", "Shooter", "Dumper"):
            stage_research(
                self.queue,
                self.root / "research",
                99991,
                2026,
                url,
                "2026-10-10",
                "Demo",
                reader=lambda _, v=value: "Scoring mechanism: " + v,
            )
        self.assertEqual(len(self.queue.list_items()), 2)

    def test_automatic_sync_cannot_reuse_a_fixed_observation_date(self):
        self.mapping.pop("observed_at")
        with self.assertRaises(ValueError):
            self.sync.save(
                self.url, "Tab", self.mapping, {"observed_at": "2026-10-30"}, True
            )
        self.sync.save(
            self.url, "Tab", self.mapping, {"observed_at": "2026-10-30"}, False
        )
        self.assertFalse(self.sync.config()["enabled"])

    def test_google_oauth_client_restricts_authorization_destination(self):
        from connect_google_sheets import validated_client

        path = self.root / "client.json"
        path.write_text(
            '{"installed":{"auth_uri":"https://evil.example","token_uri":"https://oauth2.googleapis.com/token","client_id":"fake"}}'
        )
        with self.assertRaises(ValueError):
            validated_client(path)

    def test_google_token_stays_private_under_local_data(self):
        import connect_google_sheets
        from unittest.mock import Mock

        credentials = Mock()
        credentials.to_json.return_value = '{"token":"fictional-test-only"}'
        with patch.object(
            connect_google_sheets,
            "__file__",
            str(self.root / "connect_google_sheets.py"),
        ):
            with self.assertRaises(ValueError):
                connect_google_sheets.save_token(
                    self.root / "outside.json", credentials
                )
            target = self.root / "local_data/google-token.json"
            connect_google_sheets.save_token(target, credentials)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_authorized_sheet_read_is_bounded_readonly_and_server_side(self):
        import json
        import pit_sheet_sync
        from types import SimpleNamespace
        from unittest.mock import Mock

        token = self.root / "local_data/hardware/google_sheets_token.json"
        token.parent.mkdir(parents=True)
        from pit_sheet_sync import SCOPE

        token.write_text(
            json.dumps(
                {"token_uri": "https://oauth2.googleapis.com/token", "scopes": [SCOPE]}
            )
        )
        response = Mock(status_code=200, content=b"{}")
        response.json.return_value = {"values": self.rows}
        with (
            patch.object(
                pit_sheet_sync, "__file__", str(self.root / "pit_sheet_sync.py")
            ),
            patch(
                "google.oauth2.credentials.Credentials.from_authorized_user_info",
                return_value=SimpleNamespace(valid=True, token="fictional-not-secret"),
            ),
            patch("pit_sheet_sync.requests.get", return_value=response) as get,
        ):
            self.assertEqual(read_sheet("FictionalSheet", "Responses"), self.rows)
        self.assertEqual(get.call_count, 1)
        args = get.call_args
        self.assertTrue(
            args.args[0].startswith(
                "https://sheets.googleapis.com/v4/spreadsheets/FictionalSheet/values/"
            )
        )
        self.assertIn("A1%3ACV502", args.args[0])
        self.assertFalse(args.kwargs["allow_redirects"])
        self.assertEqual(args.kwargs["params"]["majorDimension"], "ROWS")

    def test_hosted_sheet_credential_path_requires_absolute_path(self):
        import os

        with patch.dict(
            os.environ, {"RONIN_SHEETS_CREDENTIAL_FILE": "relative-token.json"}
        ):
            with self.assertRaisesRegex(ValueError, "absolute"):
                read_sheet("FictionalSheet", "Responses")

    def test_sheet_access_denial_does_not_expose_google_error_or_token(self):
        import json
        import pit_sheet_sync
        from types import SimpleNamespace
        from unittest.mock import Mock
        from pit_sheet_sync import SCOPE

        token = self.root / "local_data/hardware/google_sheets_token.json"
        token.parent.mkdir(parents=True)
        token.write_text(
            json.dumps(
                {"token_uri": "https://oauth2.googleapis.com/token", "scopes": [SCOPE]}
            )
        )
        with (
            patch.object(
                pit_sheet_sync, "__file__", str(self.root / "pit_sheet_sync.py")
            ),
            patch(
                "google.oauth2.credentials.Credentials.from_authorized_user_info",
                return_value=SimpleNamespace(valid=True, token="fictional-not-secret"),
            ),
            patch("pit_sheet_sync.requests.get", return_value=Mock(status_code=403)),
        ):
            with self.assertRaises(ValueError) as raised:
                read_sheet("FictionalSheet", "Responses")
        self.assertNotIn("fictional-not-secret", str(raised.exception))
        self.assertIn("access denied", str(raised.exception))

    def test_real_form_turret_choice_is_normalized_but_original_is_retained(self):
        self.mapping["aiming"] = "Drive"
        self.rows[1][3] = "Turret"
        self.save()
        self.sync.sync()
        item = next(row for row in self.queue.list_items() if row["field"] == "aiming")
        self.assertEqual(item["value"], "turreted")
        self.assertEqual(item["originalRow"]["Drive"], "Turret")
        self.assertEqual(item["state"], "unverified")

    def test_form_does_not_infer_shooter_mechanism_from_turret_choice(self):
        self.mapping["aiming"] = "Drive"
        self.rows[1][3] = "Stationary Single Shooter"
        self.save()
        self.sync.sync()
        self.assertEqual(
            next(row for row in self.queue.list_items() if row["field"] == "aiming")[
                "value"
            ],
            "fixed",
        )
        self.assertFalse(
            any(row["field"] == "mechanism" for row in self.queue.list_items())
        )

    def test_reviewed_reports_cannot_be_double_inserted(self):
        self.save()
        self.sync.sync()
        item = self.queue.list_items()[0]
        self.queue.review(item["itemId"], "approve", "Demo lead")
        self.queue.review(item["itemId"], "approve", "Demo lead")
        self.assertEqual(len(self.hardware.read_profile(99991, 2026)["history"]), 1)

    def test_report_conflicting_with_confirmed_fact_is_not_silently_overridden(self):
        self.hardware.add_claim(
            99991,
            2026,
            None,
            "hopper",
            50,
            "confirmed",
            "Earlier direct observation",
            "2026-10-29",
        )
        self.save()
        self.sync.sync()
        self.assertEqual(
            self.hardware.read_profile(99991, 2026)["fields"]["hopper"]["value"], 50
        )
        item = next(row for row in self.queue.list_items() if row["field"] == "hopper")
        self.queue.review(item["itemId"], "approve", "Demo lead")
        self.assertEqual(
            self.hardware.read_profile(99991, 2026)["fields"]["hopper"]["status"],
            "disputed",
        )
