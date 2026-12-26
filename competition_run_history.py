"""Read completed local runs without retrieval, generation, or file changes."""

from datetime import datetime
from html import escape
from app_navigation import app_navigation
import json
from pathlib import Path
import re

from combined_evidence_verifier import verify_strategy_evidence
from combined_strategy_report import format_report
from competition_analysis import build_analysis
from competition_strategy_report import build_competition_strategy
from competition_web_backend import CompetitionBackend, coverage
from current_event_strategy import canonical_json, source_hash
from team_strength_summaries import build_team_strength_summaries
from data_safety import ensure_no_credentials


def run_folder(root, run_id):
    """Only direct, nonsymlink run folders may be opened; never arbitrary paths."""
    root = Path(root).resolve()
    if not re.fullmatch(r"[a-f0-9]{24}", run_id):
        raise ValueError("Invalid saved run.")
    folder = root / run_id
    if folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != root:
        raise ValueError("Saved run is unavailable.")
    return folder


def read_json(folder, name):
    path = folder / name
    if path.is_symlink() or path.stat().st_size > 20_000_000:
        raise ValueError("Saved file is unavailable or too large.")
    value = json.loads(path.read_text(encoding="utf-8"))
    ensure_no_credentials(value)
    return value


def list_runs(root):
    runs, skipped = [], 0
    root = Path(root)
    if not root.exists():
        return runs, skipped
    for child in root.iterdir():
        if not re.fullmatch(r"[a-f0-9]{24}", child.name):
            continue
        try:
            folder = run_folder(root, child.name)
            if not (folder / "combined_strategy.json").is_file():
                continue  # Preparations and failed generations are not completed runs.
            prepared = read_json(folder, "combined_preflight.json")
            context = prepared["package"]["payload"]["matchContext"]
            stamp = (folder / "combined_strategy.json").stat().st_mtime
            runs.append(
                {
                    "id": child.name,
                    "match": context.get("event") or context["tournamentKey"],
                    "alliance": context["ourAlliance"],
                    "saved": datetime.fromtimestamp(stamp).strftime(
                        "%b %d, %Y · %H:%M"
                    ),
                    "order": stamp,
                }
            )
        except (OSError, ValueError, KeyError, TypeError):
            skipped += 1
    return sorted(
        runs, key=lambda run: (run["order"], run["id"]), reverse=True
    ), skipped


def load_run(root, run_id):
    folder = run_folder(root, run_id)
    prepared = read_json(folder, "combined_preflight.json")
    saved = read_json(folder, "combined_strategy.json")
    payload = prepared["package"]["payload"]
    if (
        source_hash(prepared["request"]) != prepared["requestSha256"]
        or saved["requestSha256"] != prepared["requestSha256"]
        or prepared["request"]["input"][1]["content"] != canonical_json(payload)
        or prepared["package"]["auditManifest"]["payloadSha256"] != source_hash(payload)
    ):
        raise ValueError("Saved request identity does not match.")
    annotated, warnings = verify_strategy_evidence(saved["strategy"], payload)
    if (
        annotated != saved["evidenceVerification"]
        or warnings != saved["verificationWarnings"]
    ):
        raise ValueError("Saved verification differs from the current verifier.")
    backend = CompetitionBackend(root)
    backend.event = payload["matchContext"]["tournamentKey"]
    backend.result = build_competition_strategy(annotated, payload)
    backend.details = {
        "report": format_report(annotated, payload, warnings),
        "verificationWarnings": warnings,
        "coverage": coverage(prepared),
        "summaries": build_team_strength_summaries(annotated, payload),
        "analysis": build_analysis(annotated, payload),
    }
    return backend  # No prepared request: opening a run cannot authorize another call.


def render_history(root, style, nonce):
    runs, skipped = list_runs(root)
    e = lambda value: escape(str(value))
    out = (
        '<header class="brand"><a href="/">RONIN <span>7447</span></a><a class="history-button" href="/?view=strategy">Back to current session</a></header><main>'
        + app_navigation("runs")
        + '<h1>Past runs</h1><p class="notice">Open a saved strategy. No scouting fetch or paid generation.</p>'
    )
    if skipped:
        out += '<p class="coverage-limitation">Some saved runs could not be read. Their files have not been changed.</p>'
    if not runs:
        out += '<section class="schedule-empty"><h2>No completed runs yet</h2><p>Completed web-app strategies will appear here. Preparing a request alone does not create a completed run.</p><a href="/?view=strategy">Return to Strategy Center</a></section>'
    else:
        out += '<ul class="run-list">'
        for run in runs:
            out += (
                "<li><div><h2>"
                + e(run["match"])
                + "</h2><p>"
                + e(run["alliance"].upper())
                + " alliance · Saved "
                + e(run["saved"])
                + '</p></div><a class="history-button" href="/?run='
                + run["id"]
                + '">Open strategy</a></li>'
            )
        out += "</ul>"
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Past runs · Ronin</title><style>'
        + style
        + "</style></head><body>"
        + out
        + "</main></body></html>"
    ).encode()
