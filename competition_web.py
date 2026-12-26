"""Loopback-only competition interface using Python's standard-library WSGI server."""

import argparse
from html import escape
from app_navigation import app_navigation
import json
import os
from pathlib import Path
import secrets
import sqlite3
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode
from socketserver import ThreadingMixIn
from wsgiref.simple_server import make_server, WSGIServer

from dotenv import load_dotenv
from competition_web_backend import (
    CompetitionBackend,
    coverage,
    preflight_summary,
    CompetitionError,
)
from competition_strategy_report import format_competition_report
from lovat_client import LovatAPIError
from strategy_llm import StrategyLLMError

from competition_web_view import render_page
from recent_tournaments import RecentTournaments
from lovat_event_catalog import LovatEventCatalog


class CompetitionApp:
    def __init__(
        self,
        backend,
        port=8765,
        recent_path=None,
        catalog=None,
        hardware_path=None,
        scout_links_path=None,
    ):
        from hardware_store import HardwareStore

        self.hardware = HardwareStore(
            hardware_path
            or Path(__file__).parent / "local_data/hardware/profiles.sqlite3"
        )
        from scout_link_config import ScoutLinks
        from scout_review import ReviewQueue

        collection_url = "https://lovat.app/collection/download"
        self.scout_links = ScoutLinks(
            scout_links_path or self.hardware.path.parent / "scout_links.json",
            default_lovat_url=collection_url,
            allowed_lovat_urls=(collection_url,),
        )
        self.review_queue = ReviewQueue(self.hardware)
        from pit_sheet_sync import PitSheetSync

        self.pit_sync = PitSheetSync(self.hardware.path.parent, self.review_queue)
        self.sheet_draft = None
        self.import_draft = None
        self.scout_message = ""
        self.backend = backend
        self.recent = RecentTournaments(recent_path)
        self.catalog = (
            catalog
            if catalog is not None
            else LovatEventCatalog(
                Path(backend.output) / "event_catalog.json", backend.client_factory
            )
        )
        self.host = f"127.0.0.1:{port}"
        self.csrf = secrets.token_urlsafe(32)
        self.hardware_message = ""
        self.message = ""

    def form(self, action, contents):
        return f'<form method="post"><input type="hidden" name="csrf" value="{self.csrf}"><input type="hidden" name="action" value="{action}">{contents}</form>'

    def render(self):
        return render_page(self)

    def scout_post(self, action, get):
        """Local configuration/review only; never invokes Lovat or generation."""
        from scout_admin_view import csv_headers
        from data_safety import DataSafetyError

        destination = (
            "connections"
            if action.startswith("sheet-")
            else ("scout-settings" if action == "scout-links-save" else "review")
        )
        try:
            if action == "sheet-preview":
                draft = self.pit_sync.preview(get("sheet_url"), get("sheet_tab"))
                self.sheet_draft = {
                    **draft,
                    "sheetUrl": get("sheet_url"),
                    "tab": get("sheet_tab"),
                }
                self.scout_message = ""
            elif action == "sheet-save":
                if (
                    not self.sheet_draft
                    or self.sheet_draft["sheetUrl"] != get("sheet_url")
                    or self.sheet_draft["tab"] != get("sheet_tab")
                ):
                    raise ValueError("Read response columns first.")
                from scout_review import MAPPING_FIELDS
                from hardware_store import FIELDS

                mapping = {
                    key: get("map_" + key)
                    for key in set(MAPPING_FIELDS) | set(FIELDS)
                    if get("map_" + key)
                }
                if any(
                    value not in self.sheet_draft["headers"]
                    for value in mapping.values()
                ):
                    raise ValueError("Invalid mapped column.")
                defaults = {
                    key: get("default_" + key)
                    for key in MAPPING_FIELDS
                    if get("default_" + key)
                }
                self.pit_sync.save(
                    get("sheet_url"),
                    get("sheet_tab"),
                    mapping,
                    defaults,
                    get("sheet_enabled") == "yes",
                )
                self.sheet_draft = None
                self.scout_message = "Connection saved."
            elif action == "sheet-sync-now":
                result = self.pit_sync.sync()
                self.scout_message = (
                    "Responses checked; new observations wait in hardware review."
                    if result["state"] in ("ok", "partial")
                    else "Could not sync responses. Check Google access and mappings."
                )
            elif action == "sheet-sync-responses":
                result = self.pit_sync.sync_responses(
                    get("sheet_url"), get("sheet_tab"), int(get("season")), get("event")
                )
                if result["state"] in ("ok", "partial"):
                    self.pit_sync.save_response_config(
                        get("sheet_url"),
                        get("sheet_tab"),
                        int(get("season")),
                        get("event"),
                    )
                self.scout_message = (
                    "Responses imported. "
                    + str(result["added"])
                    + " new; "
                    + str(result["duplicates"])
                    + " already present; "
                    + str(len(result["invalidRows"]))
                    + " need team-number correction."
                    if result["state"] in ("ok", "partial")
                    else "Could not import responses. Check Google access and event details."
                )
            elif action == "scout-links-save":
                self.scout_links.save(get("pit_url"), get("lovat_url"))
                self.scout_message = "Scouting links saved."
            elif action == "review-preview":
                text = get("csv_text")
                self.import_draft = {"text": text, "headers": csv_headers(text)}
                self.scout_message = "Review the column mappings before importing."
            elif action == "review-discard":
                self.import_draft = None
                self.scout_message = "Import preview discarded."
            elif action == "review-import":
                if not self.import_draft:
                    raise ValueError("Paste and preview a CSV export first.")
                from scout_review import MAPPING_FIELDS
                from hardware_store import FIELDS

                names = set(MAPPING_FIELDS) | set(FIELDS)
                mapping = {key: get("map_" + key) for key in names if get("map_" + key)}
                defaults = {
                    key: get("default_" + key)
                    for key in MAPPING_FIELDS
                    if get("default_" + key)
                }
                result = self.review_queue.stage_csv(
                    self.import_draft["text"], mapping, defaults
                )
                self.scout_message = (
                    str(result["added"])
                    + " unverified observations queued for review; "
                    + str(result["duplicates"])
                    + " duplicates skipped; "
                    + str(result["invalid"])
                    + " invalid rows/cells flagged."
                )
                if result["errors"]:
                    self.scout_message += " " + "; ".join(
                        "Row "
                        + str(item["row"])
                        + (": " + item.get("field", "") if item.get("field") else "")
                        + ": "
                        + item["message"]
                        for item in result["errors"][:8]
                    )
                if not result["invalid"]:
                    self.import_draft = None
            elif action == "review-decision":
                decision = get("decision")
                if decision == "approve" and get("review_confirmed") != "yes":
                    raise ValueError(
                        "Check the source-confirmation box before approving a hardware claim."
                    )
                self.review_queue.review(
                    get("item"), decision, get("reviewer"), get("note")
                )
                self.scout_message = {
                    "approve": "Observation approved.",
                    "reject": "Submission rejected. Its original response is preserved.",
                    "clarify": "Marked as needing clarification. Contact the scout separately; no message was sent.",
                }[decision]
        except (
            ValueError,
            TypeError,
            KeyError,
            OSError,
            sqlite3.Error,
            DataSafetyError,
        ):
            if action.startswith("sheet-"):
                self.scout_message = "Could not connect responses. Check private Google access, Sheet URL, tab, column mappings and observation dates."
                return "/?view=connections"
            self.scout_message = "Nothing was approved. Check the link, CSV mappings, values, source, date, reviewer and confirmation, then try again."
        return "/?view=" + destination

    def scout_page(self, view, query):
        from scout_hub_view import render_scout_hub, render_lead_tools
        from scout_admin_view import render_settings, render_review
        from competition_web_view import STYLE
        from current_event_client import path_identifier

        if view == "hub":
            event = query.get("event", [self.backend.event or ""])[0]
            if event:
                path_identifier(event)
            match = query.get(
                "match",
                [
                    self.backend.selected.get(
                        "label", "QM" + str(self.backend.selected["number"])
                    )
                    if self.backend.selected
                    else ""
                ],
            )[0]
            if len(match) > 80:
                raise ValueError("Invalid match label.")
            robot = query.get("robot", [""])[0]
            if robot and (not robot.isdigit() or not 0 < int(robot) <= 1_000_000):
                raise ValueError("Invalid robot number.")
            content = render_scout_hub(
                self,
                {
                    "event": event,
                    "eventName": self.catalog.title(event) if event else "",
                    "match": match,
                    "robot": robot,
                },
            )
            title = "Scout Hub"
        elif view == "lead":
            content = render_lead_tools(self)
            title = "Lead tools"
        elif view == "scout-settings":
            content = render_settings(self)
            title = "Scouting links"
        elif view == "connections":
            from pit_connections_view import render_connections

            content = render_connections(self)
            title = "Pit data connection"
        elif view == "review":
            content = render_review(self, query.get("state", [None])[0])
            title = "Hardware review"
        elif view == "admin":
            from platform_admin_view import render_administration

            content = render_administration(self)
            title = "Administration"
        else:
            from scout_admin_view import lead_notice, e

            rows = (
                coverage(self.backend.prepared)
                if self.backend.prepared
                else (self.backend.details or {}).get("coverage", {})
            )
            content = (
                '<section class="scout-admin"><h1>Scouting coverage</h1>'
                + lead_notice(self)
            )
            if not rows:
                content += "<p>No match coverage is loaded. Prepare a match in Strategy Center to inspect all six robots. No paid generation is needed.</p>"
            else:
                for team, row in rows.items():
                    counts = row["counts"]
                    content += (
                        '<article class="review-item"><h2>Team '
                        + e(team)
                        + "</h2><p>"
                        + e(row["state"])
                        + " · "
                        + e(counts.get("matchesWithReports", "Unknown"))
                        + " matches with reports · "
                        + e(counts.get("retainedReportObjects", "Unknown"))
                        + " reports · "
                        + e(counts.get("reportsWithUsableMetrics", "Unknown"))
                        + " with usable metrics</p></article>"
                    )
            content += '<a href="/?view=strategy">Open Strategy Center</a></section>'
            title = "Scouting coverage"
        css = Path(__file__).with_name("scout_hub.css").read_text()
        message = (
            (
                '<p class="scout-message" role="status">'
                + escape(self.scout_message)
                + "</p>"
            )
            if view != "hub" and self.scout_message
            else ""
        )
        return (
            '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'
            + title
            + " · Ronin</title><style>"
            + STYLE
            + css
            + '</style></head><body class="scout-app"><a class="skip" href="#scout-main">Skip to scouting</a><header class="brand"><a href="/?view=hub">RONIN <span>7447</span></a></header><main id="scout-main">'
            + app_navigation(
                "hub"
                if view == "hub"
                else (
                    "admin"
                    if view in ("admin", "connections", "scout-settings")
                    else "lead"
                ),
                getattr(self, "access_role", None),
            )
            + message
            + content
            + "</main></body></html>"
        ).encode()

    def __call__(self, env, start):
        headers = [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Cache-Control", "no-store"),
            (
                "Content-Security-Policy",
                f"default-src 'none'; style-src 'unsafe-inline'; font-src data:; script-src 'nonce-{self.csrf}'; form-action 'self'; frame-ancestors 'none'",
            ),
        ]
        if env.get("HTTP_HOST") != self.host or env.get("PATH_INFO") != "/":
            start("403 Forbidden", headers)
            return [b"Local access only."]
        if env["REQUEST_METHOD"] == "POST":
            if env.get("HTTP_ORIGIN") not in (
                None,
                getattr(self, "origin", "http://" + self.host),
            ):
                start("403 Forbidden", headers)
                return [b"Invalid origin."]
            try:
                length = int(env.get("CONTENT_LENGTH") or 0)
                # Only the local CSV review page accepts larger text; all other
                # existing forms retain their original bound and CSRF checks.
                query_view = parse_qs(env.get("QUERY_STRING", "")).get("view", [""])[0]
                limit = 800_000 if query_view == "review" else 8192
                if not 0 < length < limit:
                    raise ValueError()
                values = parse_qs(env["wsgi.input"].read(length).decode())
                get = lambda k: values.get(k, [""])[0]
                if not secrets.compare_digest(get("csrf"), self.csrf):
                    start("403 Forbidden", headers)
                    return [b"Invalid form."]
                action = get("action")
                if action in (
                    "scout-links-save",
                    "review-preview",
                    "review-import",
                    "review-discard",
                    "review-decision",
                    "sheet-preview",
                    "sheet-save",
                    "sheet-sync-now",
                    "sheet-sync-responses",
                ):
                    location = self.scout_post(action, get)
                    start("303 See Other", headers + [("Location", location)])
                    return [b""]
                elif action == "hardware-discover":
                    from robot_research_discovery import RobotResearch
                    import requests

                    try:
                        research = RobotResearch(
                            self.hardware,
                            self.hardware.path.parent / "discovered_sources",
                        )
                        result = research.discover(int(get("team")), int(get("season")))
                        self.hardware_message = (
                            ""
                            if result["sources"]
                            else "No supported technical sources found in the TBA robot profile."
                        )
                    except (
                        ValueError,
                        TypeError,
                        OSError,
                        sqlite3.Error,
                        requests.RequestException,
                        UnicodeError,
                    ):
                        self.hardware_message = (
                            "Could not load robot research. Saved information was kept."
                        )
                    start(
                        "303 See Other",
                        headers
                        + [
                            (
                                "Location",
                                "/?"
                                + urlencode(
                                    {
                                        "view": "hardware",
                                        "team": get("team"),
                                        "season": get("season"),
                                    }
                                ),
                            )
                        ],
                    )
                    return [b""]
                elif action == "hardware-research-load":
                    from hardware_research import stage_research
                    import requests

                    try:
                        if get("research_confirm") != "yes":
                            raise ValueError("Confirm the source team and year.")
                        result = stage_research(
                            self.review_queue,
                            self.hardware.path.parent / "research_sources",
                            int(get("team")),
                            int(get("season")),
                            get("research_url"),
                            get("research_date"),
                            get("researcher"),
                        )
                        self.hardware_message = (
                            str(result["added"]) + " source findings added for review."
                            if result["findings"]
                            else "No explicit supported hardware specifications found. Add a sourced observation manually."
                        )
                    except (
                        ValueError,
                        TypeError,
                        OSError,
                        sqlite3.Error,
                        requests.RequestException,
                        UnicodeError,
                    ):
                        self.hardware_message = "Could not read hardware details. Check the source URL, team/year confirmation and source date."
                    location = "/?" + urlencode(
                        {
                            "view": "hardware",
                            "team": get("team"),
                            "season": get("season"),
                        }
                    )
                    start("303 See Other", headers + [("Location", location)])
                    return [b""]
                elif action == "hardware-media-load":
                    from robot_media import RobotMedia
                    import requests

                    try:
                        media = RobotMedia(self.hardware.path.parent / "research_media")
                        media.load(int(get("team")), int(get("season")))
                        self.hardware_message = ""
                    except (
                        ValueError,
                        TypeError,
                        OSError,
                        requests.RequestException,
                        UnicodeError,
                    ):
                        self.hardware_message = "Could not load robot media. Your saved photos and videos are still available. Try again later."
                    location = "/?" + urlencode(
                        {
                            "view": "hardware",
                            "team": get("team"),
                            "season": get("season"),
                        }
                    )
                    start("303 See Other", headers + [("Location", location)])
                    return [b""]
                elif action == "hardware-save":
                    # Independent pit observations never enter a strategy request here.
                    try:
                        value = get("value")
                        if get("field") == "hopper":
                            value = int(value) if value.strip() else None
                        self.hardware.add_claim(
                            int(get("team")),
                            int(get("season")),
                            get("event") or None,
                            get("field"),
                            value,
                            get("status"),
                            get("source"),
                            get("observed_at"),
                            scout=get("scout"),
                            supersedes=get("supersedes") or None,
                        )
                        self.message = "Observation saved."
                    except (ValueError, TypeError, sqlite3.Error, OSError):
                        self.message = "Observation was not saved. Check team, season, field, value, source and observation date."
                    self.hardware_message = self.message
                    location = "/?" + urlencode(
                        {
                            "view": "hardware",
                            "team": get("team"),
                            "season": get("season"),
                            "event": get("event"),
                        }
                    )
                    start("303 See Other", headers + [("Location", location)])
                    return [b""]
                elif action == "refresh-events":
                    refreshed = self.catalog.refresh()
                    self.message = (
                        "Event list refreshed." if refreshed else self.catalog.error
                    )
                elif action == "new":
                    # Clear only the active local workflow; saved outputs remain intact.
                    # Discarding preflight also discards its paid-approval eligibility.
                    for field, value in (
                        ("event", None),
                        ("matches", []),
                        ("selected", None),
                        ("prepared", None),
                        ("folder", None),
                        ("result", None),
                        ("details", None),
                        ("schedule_state", "idle"),
                    ):
                        setattr(self.backend, field, value)
                    self.message = ""
                elif action == "load":
                    self.backend.load(get("event"))
                    self.message = ""
                    try:
                        self.recent.remember(self.backend.event)
                    except OSError:
                        self.message += (
                            " Recent tournaments could not be saved to disk."
                        )
                elif action == "select":
                    self.backend.select(get("match"))
                    self.message = ""
                elif action == "prepare":
                    self.backend.prepare(get("alliance"), int(get("budget")))
                    self.message = (
                        "Preflight ready. Review coverage before approving payment."
                    )
                elif (
                    action == "generate"
                    and get("consent") == "yes"
                    and self.backend.prepared
                    and get("request") == self.backend.prepared["requestSha256"]
                ):
                    self.backend.generate()
                    self.message = (
                        "Evidence verification requires review; affected instructions are withheld."
                        if self.backend.details["verificationWarnings"]
                        else "Strategy generated. Review warnings and manual checks."
                    )
                else:
                    raise ValueError()
            except CompetitionError as error:
                self.message = str(error)
            except LovatAPIError as error:
                self.message = "Lovat unavailable: " + str(error)
            except StrategyLLMError as error:
                self.message = (
                    "Generation stopped: " + str(error) + " No automatic retry."
                )
            except (ValueError, KeyError, TypeError, OSError, StopIteration):
                self.message = "Unable to complete this step. Check selections, saved data, tokenizer and output permissions. Review before preparing another request."
            start("303 See Other", headers + [("Location", "/?view=strategy")])
            return [b""]
        if env["REQUEST_METHOD"] != "GET":
            start("405 Method Not Allowed", headers)
            return [b"Method not allowed."]
        query = parse_qs(env.get("QUERY_STRING", ""))
        requested_view = query.get("view", [""])[0]
        if (
            not getattr(self, "preview_only", False)
            and "run" not in query
            and requested_view
            in (
                "",
                "hub",
                "lead",
                "admin",
                "scout-settings",
                "review",
                "coverage",
                "connections",
            )
        ):
            try:
                page = self.scout_page(requested_view or "hub", query)
            except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
                start("400 Bad Request", headers)
                return [
                    b"Unable to open this scouting page. Check the context or local files. Return to /?view=hub."
                ]
            start("200 OK", headers)
            return [page]
        if query.get("view") == ["hardware"]:
            headers = [
                (
                    key,
                    value
                    + "; img-src https://i.imgur.com; frame-src https://www.youtube-nocookie.com"
                    if key == "Content-Security-Policy"
                    else value,
                )
                for key, value in headers
            ]
            from hardware_web_view import render_hardware
            from competition_web_view import STYLE

            try:
                team = int(query["team"][0]) if query.get("team", [""])[0] else None
                season = int(query.get("season", ["2026"])[0])
                event = query.get("event", [""])[0]
                content = (
                    '<p role="status">' + escape(self.hardware_message) + "</p>"
                    if self.hardware_message
                    else ""
                ) + render_hardware(self, team=team, season=season, event_key=event)
                css = Path(__file__).with_name("hardware_ui.css").read_text()
                page = (
                    '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Robot Profiles · Ronin</title><style>'
                    + STYLE
                    + css
                    + '</style></head><body class="hardware-app"><header class="brand"><a href="/">RONIN <span>7447</span></a></header><main>'
                    + app_navigation("hardware", getattr(self, "access_role", None))
                    + content
                    + "</main></body></html>"
                ).encode()
            except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
                start("400 Bad Request", headers)
                return [
                    b"Unable to open profile. Use a positive team number and valid season/event."
                ]
            start("200 OK", headers)
            return [page]
        if query.get("view") == ["runs"]:
            from competition_run_history import render_history
            from competition_web_view import STYLE

            start("200 OK", headers)
            return [render_history(self.backend.output, STYLE, self.csrf)]
        if "run" in query:
            from competition_run_history import load_run

            try:
                saved = load_run(self.backend.output, query["run"][0])
                view = SimpleNamespace(
                    backend=saved,
                    recent=self.recent,
                    catalog=self.catalog,
                    hardware=self.hardware,
                    csrf=self.csrf,
                    form=self.form,
                    message="Saved strategy — reopened locally. No API call made.",
                    access_role=getattr(self, "access_role", "scout"),
                )
                page = render_page(view)
            except (OSError, ValueError, KeyError, TypeError):
                start("400 Bad Request", headers)
                return [
                    b"Saved run could not be opened or verified. No API call made. Return to /?view=runs."
                ]
            start("200 OK", headers)
            return [page]
        start("200 OK", headers)
        return [self.render()]


class SavedPreviewApp(CompetitionApp):
    """Development mode cannot reach any mutation or generation route."""

    preview_only = True

    def __init__(self, backend, port):
        super().__init__(backend, port)
        self.message = "DEVELOPMENT PREVIEW — saved Phase 6G QM70 result. No live data or paid generation. Read-only."

    def __call__(self, env, start):
        if env["REQUEST_METHOD"] != "GET":
            start(
                "405 Method Not Allowed",
                [("Content-Type", "text/plain"), ("Allow", "GET")],
            )
            return [
                b"Saved preview is read-only. Retrieval and generation are disabled."
            ]
        return super().__call__(env, start)


class SavedPreviewServer(ThreadingMixIn, WSGIServer):
    """Local HTTP connections cannot block each other on idle preconnections.

    LeadGate serializes the normal single-operator backend, including consent
    consumption; threading is only for accepting separate browser connections.
    """

    daemon_threads = True

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(10)
        return connection, address


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-event-refresh",
        action="store_true",
        help="Use cached event names without a startup API request; useful for offline pit scouting",
    )
    parser.add_argument(
        "--no-sheet-sync",
        action="store_true",
        help="Do not start background Google Sheet polling during local testing",
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--encoding",
        default="o200k_base",
        help="Locally installed and cached tiktoken encoding, e.g. o200k_base",
    )
    parser.add_argument(
        "--preview-qm70",
        action="store_true",
        help="Development-only read-only saved Phase 6G QM70 results; no API calls",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    load_dotenv(root / ".env")
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(root / ".venv/tokenizer-cache"))
    if args.preview_qm70:
        from competition_saved_preview import load_qm70_preview

        try:
            app = SavedPreviewApp(load_qm70_preview(root), args.port)
        except (OSError, ValueError, KeyError, TypeError):
            parser.exit(
                1,
                "Saved Phase 6G QM70 fixture is missing or inconsistent. No API calls made.\n",
            )
    else:
        app = CompetitionApp(
            CompetitionBackend(root / "output/web", args.encoding),
            args.port,
            root / "output/web/recent_tournaments.json",
        )
        if not args.no_event_refresh:
            app.catalog.refresh_if_due()  # GET-only metadata; cached for 24 hours.
    print(f"Open http://127.0.0.1:{args.port} (local computer only).")
    server_class = SavedPreviewServer
    if not args.preview_qm70 and not args.no_sheet_sync:
        app.pit_sync.start()
    from lead_auth import LeadGate

    if args.preview_qm70:
        web_app = LeadGate(app, root / "local_data/lead_auth.json")
    else:
        from platform_store import PlatformStore
        from workspace_web import WorkspaceRouter

        web_app = LeadGate(
            WorkspaceRouter(app, PlatformStore(root / "local_data/platform.sqlite3")),
            root / "local_data/lead_auth.json",
        )
    from pwa import PWA

    web_app = PWA(web_app, host=app.host)
    try:
        with make_server(
            "127.0.0.1", args.port, web_app, server_class=server_class
        ) as server:
            server.serve_forever()
    finally:
        if not args.preview_qm70 and not args.no_sheet_sync:
            app.pit_sync.stop()


if __name__ == "__main__":
    main()
