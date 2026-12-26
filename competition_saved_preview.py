"""Explicit development-only saved QM70 preview. No retrieval, writes or generation."""

import json
from pathlib import Path

from combined_evidence_verifier import verify_strategy_evidence
from combined_strategy_report import format_report
from competition_analysis import build_analysis
from team_strength_summaries import build_team_strength_summaries
from competition_strategy_report import build_competition_strategy
from competition_web_backend import CompetitionBackend, coverage
from current_event_strategy import source_hash, canonical_json


def load_qm70_preview(root):
    folder = Path(root) / "output/phase6g/qm70-rematch/combined"
    prepared = json.loads((folder / "combined_preflight.json").read_text())
    saved = json.loads((folder / "combined_strategy.json").read_text())
    payload = prepared["package"]["payload"]
    if (
        prepared["requestSha256"] != source_hash(prepared["request"])
        or saved["requestSha256"] != prepared["requestSha256"]
        or prepared["request"]["input"][1]["content"] != canonical_json(payload)
    ):
        raise ValueError("Saved request identity does not match.")
    annotated, warnings = verify_strategy_evidence(saved["strategy"], payload)
    if (
        annotated != saved["evidenceVerification"]
        or warnings != saved["verificationWarnings"]
    ):
        raise ValueError("Saved verification is inconsistent.")
    backend = CompetitionBackend(Path(root) / "output/web")
    backend.event = payload["matchContext"]["tournamentKey"]
    backend.result = build_competition_strategy(annotated, payload)
    backend.details = {
        "report": format_report(annotated, payload, warnings),
        "summaries": build_team_strength_summaries(annotated, payload),
        "verificationWarnings": warnings,
        "analysis": build_analysis(annotated, payload),
        "coverage": coverage(prepared),
    }
    return backend
