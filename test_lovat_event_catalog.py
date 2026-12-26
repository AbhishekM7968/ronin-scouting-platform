"""Offline discovery, cache and picker tests; service calls are mocked."""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from competition_web import CompetitionApp
from competition_web_backend import CompetitionBackend
from current_event_client import CurrentEventClient
from event_catalog import catalog_events, event_status
from lovat_client import LovatAPIError
from lovat_event_catalog import (
    LovatEventCatalog,
    normalize_response,
    calendar_date,
    SOURCE,
)

NOW = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)


def response():
    return {
        "count": 2,
        "tournaments": [
            {
                "key": "2026casan1",
                "name": "Stay Classy Classic",
                "seasonYear": 2026,
                "date": "2026-10-24",
                "startDate": "2026-10-24T00:00:00.000Z",
                "endDate": "2026-10-25T00:00:00.000Z",
                "isParticipant": True,
            },
            {
                "key": "2025example",
                "name": "Example Invitational",
                "seasonYear": 2025,
                "date": "2025-10-31",
                "startDate": None,
                "endDate": None,
                "privateExtra": "DO_NOT_CACHE",
            },
        ],
    }


class CatalogDiscoveryTests(unittest.TestCase):
    def test_exact_verified_route_and_query_reuses_transport(self):
        client = object.__new__(CurrentEventClient)
        client._get_json = Mock(return_value=response())
        client.get_event_catalog()
        client._get_json.assert_called_once_with("/v1/manager/tournaments?filter=")

    def test_names_dates_and_identifiers_are_preserved_without_participation_claim(
        self,
    ):
        raw = response()
        before = deepcopy(raw)
        rows, counts = normalize_response(raw)
        self.assertEqual(rows[0]["name"], "Stay Classy Classic")
        self.assertEqual(rows[0]["heading"], "2026 Stay Classy Classic")
        self.assertEqual(
            (rows[0]["start"], rows[0]["end"]), ("2026-10-24", "2026-10-25")
        )
        self.assertEqual(rows[0]["dates"], "Oct 24 – Oct 25")
        self.assertEqual(raw, before)
        self.assertEqual(counts["returnedCount"], 2)
        self.assertNotIn("isParticipant", rows[0])
        self.assertNotIn("DO_NOT_CACHE", json.dumps(rows))

    def test_single_legacy_date_is_not_an_event_range(self):
        rows, _ = normalize_response(response())
        row = rows[1]
        self.assertNotIn("end", row)
        self.assertNotIn("start", row)
        self.assertEqual(row["dates"], "Listed date: Oct 31")
        self.assertEqual(event_status(row, date(2025, 10, 31)), "Listed by Lovat")

    def test_calendar_days_do_not_shift_with_timezone(self):
        self.assertEqual(calendar_date("2026-10-24T00:00:00.000Z"), "2026-10-24")
        self.assertEqual(calendar_date("2026-10-24T00:00:00-07:00"), "2026-10-24")
        for invalid in ("2026-02-30", "not a date", "2026-10-24T99:00:00Z", None):
            self.assertIsNone(calendar_date(invalid))

    def test_unknown_year_and_dates_are_not_decoded_from_key(self):
        rows, _ = normalize_response(
            {
                "count": 1,
                "tournaments": [{"key": "2026unknown", "name": "Unknown date"}],
            }
        )
        self.assertIsNone(rows[0]["year"])
        self.assertEqual(rows[0]["dates"], "Dates not supplied")

    def test_invalid_ranges_are_not_displayed_as_valid(self):
        raw = response()
        raw["tournaments"][0]["endDate"] = "2026-10-20"
        row = normalize_response(raw)[0][0]
        self.assertNotIn("end", row)
        self.assertEqual(row["dates"], "Starts Oct 24")

    def test_bad_rows_are_counted_and_duplicate_keys_rejected(self):
        raw = response()
        raw["tournaments"].append({"key": "../private", "name": "Bad"})
        raw["count"] = 3
        rows, counts = normalize_response(raw)
        self.assertEqual(len(rows), 2)
        self.assertEqual(counts["omittedCount"], 1)
        raw = response()
        raw["tournaments"].append(raw["tournaments"][0])
        raw["count"] = 3
        with self.assertRaises(ValueError):
            normalize_response(raw)
        for invalid in (
            {},
            [],
            {"count": 0, "tournaments": []},
            {"count": True, "tournaments": [{}]},
        ):
            with self.assertRaises(ValueError):
                normalize_response(invalid)

    def test_cache_roundtrip_is_offline_and_allowlisted(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            client = Mock()
            client.get_event_catalog.return_value = response()
            catalog = LovatEventCatalog(path, lambda: client)
            self.assertTrue(catalog.refresh(NOW))
            self.assertEqual(
                client.mock_calls, [unittest.mock.call.get_event_catalog()]
            )
            stored = path.read_text()
            self.assertNotIn("DO_NOT_CACHE", stored)
            self.assertNotIn("isParticipant", stored)
            with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
                loaded = LovatEventCatalog(path)
            self.assertEqual(loaded.events, catalog.events)
            self.assertEqual(loaded.fetched_at, NOW)
            self.assertEqual(loaded.name("2026casan1"), "2026 Stay Classy Classic")

    def test_refresh_failure_keeps_previous_rows_and_cache_bytes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            client = Mock()
            client.get_event_catalog.return_value = response()
            catalog = LovatEventCatalog(path, lambda: client)
            catalog.refresh(NOW)
            before = path.read_bytes()
            rows = deepcopy(catalog.events)
            for invalid in (
                LovatAPIError("Authorization: PRIVATE_CANARY"),
                {"count": 0, "tournaments": []},
            ):
                if isinstance(invalid, Exception):
                    client.get_event_catalog.side_effect = invalid
                else:
                    client.get_event_catalog.side_effect = None
                    client.get_event_catalog.return_value = invalid
                self.assertFalse(catalog.refresh(NOW + timedelta(days=1)))
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(catalog.events, rows)
                self.assertNotIn("PRIVATE_CANARY", catalog.error)

    def test_cache_ttl_skips_network_then_refreshes_when_due(self):
        client = Mock()
        client.get_event_catalog.return_value = response()
        catalog = LovatEventCatalog(client_factory=lambda: client)
        catalog.refresh(NOW)
        client.reset_mock()
        self.assertFalse(catalog.refresh_if_due(NOW + timedelta(hours=23)))
        client.assert_not_called()
        client.get_event_catalog.assert_not_called()
        self.assertTrue(catalog.refresh_if_due(NOW + timedelta(hours=25)))
        client.get_event_catalog.assert_called_once()

    def test_corrupt_or_unknown_cache_falls_back_without_network(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            path.write_text("{bad")
            client = Mock()
            catalog = LovatEventCatalog(path, lambda: client)
            self.assertEqual(catalog.events, [])
            self.assertTrue(catalog.error)
            client.assert_not_called()
            self.assertTrue(catalog_events(discovered=catalog.events))

    def test_recent_keys_get_real_names_and_project_current_event_stays_first(self):
        rows, _ = normalize_response(response())
        events = catalog_events(["2026casan1"], date(2026, 10, 30), rows)
        self.assertEqual(events[0]["key"], "2026cabl")
        named = next(e for e in events if e["key"] == "2026casan1")
        self.assertEqual(named["name"], "Stay Classy Classic")
        self.assertEqual(named["status"], "Past event")

    def test_incomplete_list_is_explicit_in_picker(self):
        client = Mock()
        raw = response()
        raw["count"] = 20
        client.get_event_catalog.return_value = raw
        catalog = LovatEventCatalog(client_factory=lambda: client)
        catalog.refresh(NOW)
        with TemporaryDirectory() as tmp:
            app = CompetitionApp(
                CompetitionBackend(tmp),
                recent_path=Path(tmp) / "recent.json",
                catalog=catalog,
            )
            with patch("socket.socket.connect", side_effect=AssertionError("No calls")):
                page = app.render().decode()
            for item in (
                "Stay Classy Classic",
                "Oct 24 – Oct 25",
                "Refresh events",
                "catalog is incomplete",
                "20 reported by Lovat",
            ):
                self.assertIn(item, page)
            self.assertNotIn("DO_NOT_CACHE", page)

    def test_picker_escapes_api_names(self):
        raw = response()
        raw["tournaments"][0]["name"] = "<script>bad()</script>"
        client = Mock()
        client.get_event_catalog.return_value = raw
        catalog = LovatEventCatalog(client_factory=lambda: client)
        catalog.refresh(NOW)
        with TemporaryDirectory() as tmp:
            app = CompetitionApp(
                CompetitionBackend(tmp),
                recent_path=Path(tmp) / "recent.json",
                catalog=catalog,
            )
            self.assertNotIn("<script>bad()</script>", app.render().decode())

    def test_discovered_match_heading_uses_name_while_schedule_uses_exact_key(self):
        from test_competition_web import schedule

        client = Mock()
        client.get_event_catalog.return_value = response()
        client.get_event_schedule.return_value = schedule()
        catalog = LovatEventCatalog(client_factory=lambda: client)
        catalog.refresh(NOW)
        with TemporaryDirectory() as tmp:
            backend = CompetitionBackend(tmp, client_factory=lambda: client)
            app = CompetitionApp(
                backend, recent_path=Path(tmp) / "recent.json", catalog=catalog
            )
            backend.load("2026casan1")
            backend.select("0")
            page = app.render().decode()
            self.assertIn("2026 Stay Classy Classic · QM70", page)
            client.get_event_schedule.assert_called_once_with("2026casan1")
            self.assertIsNone(backend.prepared)

    def test_failed_cache_write_preserves_last_good_file(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            client = Mock()
            client.get_event_catalog.return_value = response()
            catalog = LovatEventCatalog(path, lambda: client)
            self.assertTrue(catalog.refresh(NOW))
            before = path.read_bytes()
            with patch(
                "lovat_event_catalog.tempfile.NamedTemporaryFile",
                side_effect=OSError("write failed"),
            ):
                self.assertFalse(catalog.refresh(NOW + timedelta(days=1)))
            self.assertEqual(path.read_bytes(), before)

    def test_refresh_route_is_get_only_catalog_call_and_preserves_paid_request(self):
        client = Mock()
        client.get_event_catalog.return_value = response()
        catalog = LovatEventCatalog(client_factory=lambda: client)
        with TemporaryDirectory() as tmp:
            backend = CompetitionBackend(tmp)
            backend.prepared = {"requestSha256": "preserve"}
            app = CompetitionApp(
                backend, recent_path=Path(tmp) / "recent.json", catalog=catalog
            )
            body = urlencode({"action": "refresh-events", "csrf": app.csrf}).encode()
            status = []
            env = {
                "HTTP_HOST": app.host,
                "PATH_INFO": "/",
                "REQUEST_METHOD": "POST",
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
            }
            with (
                patch.object(backend, "generate") as paid,
                patch.object(backend, "load") as schedule,
            ):
                list(app(env, lambda s, h: status.append(s)))
                paid.assert_not_called()
                schedule.assert_not_called()
            self.assertEqual(status, ["303 See Other"])
            self.assertEqual(backend.prepared, {"requestSha256": "preserve"})
            self.assertEqual(
                client.mock_calls, [unittest.mock.call.get_event_catalog()]
            )

    def test_get_render_never_refreshes_and_bad_csrf_cannot_refresh(self):
        with TemporaryDirectory() as tmp:
            client = Mock()
            catalog = LovatEventCatalog(client_factory=lambda: client)
            app = CompetitionApp(
                CompetitionBackend(tmp),
                recent_path=Path(tmp) / "recent.json",
                catalog=catalog,
            )
            app.render()
            client.get_event_catalog.assert_not_called()
            body = urlencode({"action": "refresh-events"}).encode()
            status = []
            env = {
                "HTTP_HOST": app.host,
                "PATH_INFO": "/",
                "REQUEST_METHOD": "POST",
                "CONTENT_LENGTH": str(len(body)),
                "wsgi.input": io.BytesIO(body),
            }
            list(app(env, lambda s, h: status.append(s)))
            self.assertEqual(status, ["403 Forbidden"])
            client.get_event_catalog.assert_not_called()
