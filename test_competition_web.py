"""Offline UI routing and orchestration tests; no service calls."""

import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from competition_web import CompetitionApp
from competition_web_backend import (
    CompetitionBackend,
    match_choices,
    preflight_summary,
    CompetitionError,
)
from strategy_llm import StrategyLLMError


def schedule():
    return [
        dict(
            matchNumber=70,
            matchType=0,
            finished=True,
            **{f"team{i}": {"number": i} for i in range(1, 7)},
        )
    ]


class WebTests(unittest.TestCase):
    def setUp(self):
        self.b = CompetitionBackend(Path("unused"))
        self.app = CompetitionApp(self.b)

    def request(self, values=None, **overrides):
        body = urlencode(values or {}).encode()
        # Strategy-specific regressions now address the explicit Strategy Center.
        env = {
            "HTTP_HOST": "127.0.0.1:8765",
            "PATH_INFO": "/",
            "QUERY_STRING": "view=strategy",
            "REQUEST_METHOD": "POST" if values else "GET",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        env.update(overrides)
        status = []
        data = b"".join(self.app(env, lambda s, h: status.append(s))).decode()
        return status[0], data

    def test_initial_page_has_no_generated_strategy_or_secrets(self):
        status, page = self.request()
        self.assertEqual(status, "200 OK")
        self.assertIn("Prepare the next match", page)
        self.assertNotIn("No strategy generated yet", page)
        for secret in ("LOVAT_TOKEN", "OPENAI_API_KEY", "Generate Strategy"):
            self.assertNotIn(secret, page)

    def test_foreign_host_origin_and_missing_csrf_rejected(self):
        self.assertEqual(self.request(HTTP_HOST="evil.test")[0], "403 Forbidden")
        self.assertEqual(
            self.request({"action": "load"}, HTTP_ORIGIN="http://evil.test")[0],
            "403 Forbidden",
        )
        self.assertEqual(self.request({"action": "load"})[0], "403 Forbidden")

    def test_get_never_generates(self):
        with patch.object(self.b, "generate") as call:
            self.request()
            call.assert_not_called()

    def test_match_preview_before_paid_generation(self):
        self.b.matches = match_choices(schedule())
        self.b.select("0")
        _, page = self.request()
        self.assertIn('aria-label="red alliance"', page)
        self.assertIn('aria-label="blue alliance"', page)
        for team in range(1, 7):
            self.assertIn(str(team), page)
        self.assertNotIn("Generate Strategy", page)

    def test_preflight_does_not_render_payload_or_provenance(self):
        self.b.prepared = {
            "requestSha256": "abc",
            "measurements": {"estimatedInput": {"tokens": 100, "bytes": 400}},
            "package": __import__("test_combined_llm_payload").package_fixture(),
            "blockers": [],
            "request": {"max_output_tokens": 8000, "model": "gpt-5.6-terra"},
        }
        _, page = self.request()
        self.assertIn("Generate Strategy", page)
        self.assertIn("100 approximate input tokens", page)
        self.assertIn("I approve one paid call", page)
        with patch.object(self.b, "generate") as call:
            self.request(
                {
                    "action": "generate",
                    "consent": "yes",
                    "csrf": self.app.csrf,
                    "request": "stale",
                }
            )
            call.assert_not_called()

    def test_only_exact_reviewed_request_can_generate(self):
        self.b.prepared = {"requestSha256": "abc"}
        with patch.object(self.b, "generate") as call:
            self.b.details = {"verificationWarnings": []}
            status, _ = self.request(
                {
                    "action": "generate",
                    "consent": "yes",
                    "csrf": self.app.csrf,
                    "request": "abc",
                }
            )
            self.assertEqual(status, "303 See Other")
            call.assert_called_once()

    def test_model_strings_html_escaped(self):
        self.app.message = "<script>bad</script>"
        self.assertNotIn("<script>", self.request()[1])


class BackendTests(unittest.TestCase):
    def test_invalid_schedule_and_playoffs_excluded(self):
        self.assertEqual(match_choices([{"matchType": 1}]), [])
        bad = schedule()
        bad[0]["team6"]["number"] = 1
        self.assertEqual(match_choices(bad), [])
        with self.assertRaises(ValueError):
            match_choices({})

    def test_load_uses_existing_client_and_handles_empty_schedule(self):
        client = Mock()
        client.get_event_schedule.return_value = schedule()
        b = CompetitionBackend("unused", client_factory=lambda: client)
        b.load("2026caoec")
        self.assertEqual(len(b.matches), 1)
        client.get_event_schedule.assert_called_once_with("2026caoec")
        client.get_event_schedule.return_value = []
        with self.assertRaises(ValueError):
            b.load("2026cabl")
        self.assertEqual(b.matches, [])

    def test_approval_consumed_before_failure_no_second_call(self):
        b = CompetitionBackend("unused")
        prepared = {"requestSha256": "abc"}
        b.prepared = prepared
        with patch(
            "competition_web_backend.generate_combined_strategy",
            side_effect=StrategyLLMError("Failure"),
        ) as call:
            with self.assertRaises(StrategyLLMError):
                b.generate()
            with self.assertRaises(ValueError):
                b.generate()
            call.assert_called_once_with(prepared, consent=True)

    def test_offline_success_reuses_verifier_and_competition_output(self):
        from test_combined_strategy import combined_fixture
        from test_combined_llm_payload import package_fixture
        from combined_evidence_verifier import verify_strategy_evidence
        from current_event_strategy import canonical_json, source_hash
        from ai_workflow import write_outputs

        payload = package_fixture()["payload"]
        strategy = combined_fixture()
        request = {"input": [{}, {"content": canonical_json(payload)}]}
        prepared = {
            "package": {"payload": payload},
            "request": request,
            "requestSha256": source_hash(request),
        }
        with TemporaryDirectory() as d:
            b = CompetitionBackend(d)
            b.folder = Path(d)
            b.prepared = prepared
            write_outputs(Path(d), {"combined_preflight.json": prepared})
            with (
                patch(
                    "socket.socket.connect", side_effect=AssertionError("No network")
                ),
                patch(
                    "competition_web_backend.generate_combined_strategy",
                    return_value=(strategy, {}),
                ),
            ):
                b.generate()
            self.assertIsNotNone(b.result)
            self.assertTrue((Path(d) / "competition_strategy.json").exists())
            self.assertIn("verificationWarnings", b.details)
            self.assertIsNone(b.prepared)


class PreflightSafetyTests(unittest.TestCase):
    def prepared(self):
        from test_combined_llm_payload import package_fixture

        return {
            "package": package_fixture(),
            "blockers": [],
            "request": {"max_output_tokens": 8000, "model": "gpt-5.6-terra"},
            "measurements": {"estimatedInput": {"tokens": 130000, "bytes": 400000}},
        }

    def test_review_contains_teams_coverage_cost_and_warnings(self):
        review = preflight_summary(self.prepared())
        self.assertEqual(len(review["red"]) + len(review["blue"]), 6)
        self.assertGreater(review["costAllowanceUSD"], 0.3)
        self.assertIn("7447", review["coverage"])
        self.assertTrue(any("partial" in w for w in review["warnings"]))

    def test_missing_tokens_or_blockers_fail_closed(self):
        for change in ("tokens", "blockers"):
            p = self.prepared()
            if change == "tokens":
                p["measurements"]["estimatedInput"]["tokens"] = None
            else:
                p["blockers"] = ["Too large"]
            with self.assertRaises(CompetitionError):
                preflight_summary(p)

    def test_tokenizer_failure_precedes_all_lovat_calls(self):
        factory = Mock()
        b = CompetitionBackend("unused", client_factory=factory)
        b.event = "2026caoec"
        b.matches = match_choices(schedule())
        b.select("0")
        with patch(
            "competition_web_backend.load_tokenizer", return_value=(None, "unavailable")
        ):
            with self.assertRaisesRegex(CompetitionError, "Tokenizer unavailable"):
                b.prepare("red", 200000)
        factory.assert_not_called()
        self.assertIsNone(b.prepared)

    def test_invalid_team_slot_does_not_crash_match_list(self):
        s = schedule()
        s[0]["team1"] = None
        self.assertEqual(match_choices(s), [])

    def test_preflight_error_is_clear_in_browser(self):
        b = CompetitionBackend("unused")
        app = CompetitionApp(b)
        body = urlencode(
            {
                "action": "prepare",
                "alliance": "red",
                "budget": "200000",
                "csrf": app.csrf,
            }
        ).encode()
        env = {
            "HTTP_HOST": "127.0.0.1:8765",
            "PATH_INFO": "/",
            "REQUEST_METHOD": "POST",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        with patch.object(
            b, "prepare", side_effect=CompetitionError("Tokenizer unavailable.")
        ):
            list(app(env, lambda s, h: None))
        self.assertIn("Tokenizer unavailable", app.message)

    def test_other_model_cannot_receive_a_misleading_cost(self):
        p = self.prepared()
        p["request"]["model"] = "other-model"
        with self.assertRaisesRegex(CompetitionError, "Terra only"):
            preflight_summary(p)

    def test_expired_lovat_token_message_is_visible_without_raw_headers(self):
        from lovat_client import LovatAPIError

        b = CompetitionBackend("unused")
        app = CompetitionApp(b)
        body = urlencode(
            {"action": "load", "event": "2026caoec", "csrf": app.csrf}
        ).encode()
        env = {
            "HTTP_HOST": "127.0.0.1:8765",
            "PATH_INFO": "/",
            "REQUEST_METHOD": "POST",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
        }
        with patch.object(
            b,
            "load",
            side_effect=LovatAPIError(
                "Lovat HTTP 401: Check your local LOVAT_TOKEN and its API permissions."
            ),
        ):
            list(app(env, lambda s, h: None))
        self.assertIn("401", app.message)
        self.assertNotIn("Authorization:", app.message)


class PresentationTests(unittest.TestCase):
    def test_results_lead_and_setup_is_collapsed(self):
        import json
        from competition_web_view import render_page

        folder = Path("output/phase6g/qm70-rematch/combined")
        if not folder.exists():
            self.skipTest("Local QM70 fixture unavailable")
        b = CompetitionBackend("unused")
        b.result = json.loads((folder / "competition_strategy.json").read_text())
        b.details = {
            "report": "AUDIT_ONLY_CONTENT",
            "coverage": {},
            "verificationWarnings": [],
        }
        page = CompetitionApp(b).render().decode()
        self.assertLess(
            page.index('id="plan-title"'), page.index("Change event or match")
        )
        self.assertIn('<details class="setup">', page)
        self.assertIn('<dl class="phases">', page)
        self.assertIn("OUR ALLIANCE", page)
        self.assertIn('<details class="audit">', page)

    def test_event_value_match_label_and_busy_nonce(self):
        b = CompetitionBackend("unused")
        b.event = "2026caoec"
        b.matches = match_choices(schedule())
        b.select("0")
        app = CompetitionApp(b)
        page = app.render().decode()
        self.assertIn('value="2026caoec"', page)
        self.assertIn('label for="match"', page)
        self.assertIn('role="status" aria-live="polite" hidden', page)
        self.assertIn("No paid call has started", page)
        self.assertIn('<script nonce="' + app.csrf + '">', page)
        headers = []
        list(
            app(
                {
                    "HTTP_HOST": "127.0.0.1:8765",
                    "PATH_INFO": "/",
                    "REQUEST_METHOD": "GET",
                },
                lambda s, h: headers.extend(h),
            )
        )
        self.assertIn(
            "script-src 'nonce-" + app.csrf + "'",
            dict(headers)["Content-Security-Policy"],
        )


class TournamentNameTests(unittest.TestCase):
    def test_known_keys_display_confirmed_event_names(self):
        from competition_web_view import tournament_heading

        cases = {
            "2026caoec": "2026 CA District Orange County Event",
            "2026casgv": "2026 CA District San Gabriel Valley Event",
            "2026cabl": "2026 Beach Blitz",
        }
        for key, name in cases.items():
            self.assertEqual(tournament_heading(key + " · QM70", key), name + " · QM70")
            self.assertEqual(
                tournament_heading(key + " QM70 hypothetical rematch", key),
                name + " QM70 hypothetical rematch",
            )

    def test_unknown_keys_and_existing_human_names_are_preserved(self):
        from competition_web_view import tournament_heading

        self.assertEqual(
            tournament_heading("unknown · QM1", "unknown"), "unknown · QM1"
        )
        self.assertEqual(
            tournament_heading("Orange County rematch", "2026caoec"),
            "Orange County rematch",
        )
        self.assertEqual(
            tournament_heading("2026caoec-other · QM1", "2026caoec"),
            "2026caoec-other · QM1",
        )

    def test_render_changes_display_but_keeps_api_key_and_selection(self):
        b = CompetitionBackend("unused")
        b.event = "2026caoec"
        b.matches = match_choices(schedule())
        b.select("0")
        page = CompetitionApp(b).render().decode()
        self.assertIn("2026 Orange County · QM70", page)
        self.assertIn('value="2026caoec"', page)
        self.assertEqual(b.event, "2026caoec")
        self.assertEqual(b.selected["number"], 70)
