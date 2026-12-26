"""Local UI orchestration; all scouting, strategy and verification use existing code."""

import json
import secrets
from pathlib import Path

from ai_workflow import write_outputs
from combined_ai_workflow import run_combined_phase
from combined_strategy_llm import generate_combined_strategy
from combined_evidence_verifier import verify_strategy_evidence
from combined_strategy_report import format_report
from competition_strategy_report import generate_competition_files
from competition_analysis import build_analysis
from team_strength_summaries import build_team_strength_summaries
from current_event_client import CurrentEventClient, path_identifier
from current_event_data import fetch_current_event, MATCH_TYPE_PREFIXES
from current_event_strategy import build_current_event_strategy
from prepare_current_event import save_prepared
from measure_strategy_payload import load_tokenizer
from main import get_match_analysis
from strategy_data import build_strategy_match_data
from llm_payload import build_llm_payload
from lovat_client import LovatAPIError
from scouting_readiness import source_selection, usable_report_counts


class CompetitionError(ValueError):
    """Only intentional, credential-free operator messages use this type."""


def preflight_summary(prepared):
    if prepared["request"].get("model") != "gpt-5.6-terra":
        raise CompetitionError(
            "This interface estimates GPT-5.6 Terra only. Set OPENAI_MODEL=gpt-5.6-terra before preparing."
        )
    payload = prepared["package"]["payload"]
    size = prepared["measurements"]["estimatedInput"]
    tokens = size["tokens"]
    if tokens is None or prepared["blockers"]:
        raise CompetitionError(
            "Preflight failed or token measurement unavailable. No paid request is allowed."
        )
    warnings = [
        "Token counts and costs are approximate; actual usage determines billing.",
        "Historical and event scouting may overlap.",
    ]
    rows = coverage(prepared)
    snapshot = prepared.get("sourceSnapshot")
    if snapshot:
        keys = snapshot["before"]["tournamentKeys"]
        warnings.append(
            "Historical tournament selection: "
            + (", ".join(keys) if keys else "empty selection (meaning not inferred)")
            + ". This is not proof of complete historical coverage."
        )
        if payload["matchContext"]["tournamentKey"] not in keys:
            warnings.append(
                "The selected event is outside the historical source selection; event report details may be empty. Review usable coverage."
            )
    else:
        warnings.append(
            "Historical source selection was not recorded for this saved request; prepare again to capture it."
        )
    for team, entry in rows.items():
        historical = next(
            payload[a][team]["historical"]
            for a in ("red", "blue")
            if team in payload[a]
        )
        if "error" in historical:
            warnings.append(
                f"Team {team}: historical scouting unavailable; check Lovat access."
            )
        if entry["state"] != "available":
            warnings.append(f"Team {team}: current-event scouting {entry['state']}.")
        if entry["counts"].get("retainedReportObjects") == 0:
            warnings.append(
                f"Team {team}: no current-event reports returned; missing evidence is not zero."
            )
        elif entry["counts"].get("reportsWithUsableMetrics", 0) == 0:
            warnings.append(
                f"Team {team}: returned reports have no usable known metrics; report listings alone do not establish capability."
            )
        elif entry["counts"]["reportsWithUsableMetrics"] < entry["counts"].get(
            "retainedReportObjects", 0
        ):
            warnings.append(
                f"Team {team}: some returned reports have empty, missing, or invalid known metrics."
            )
        if (
            entry["counts"].get("retainedReportObjects", 0)
            and not entry["counts"]["reportsWithPopulatedTimelines"]
        ):
            warnings.append(
                f"Team {team}: no populated event timelines; detailed timeline evidence is unavailable."
            )
    # Published standard Terra rates, USD per million tokens. Conservative allowance
    # prices all input as cache writes and includes the configured output ceiling.
    multiplier = 2 if tokens > 272000 else 1
    output_rate = 18 if multiplier == 2 else 12
    cost = (
        tokens * 2.5 * multiplier
        + prepared["request"]["max_output_tokens"] * output_rate
    ) / 1000000
    return {
        "match": payload["matchContext"].get("event")
        or payload["matchContext"]["tournamentKey"],
        "alliance": payload["matchContext"]["ourAlliance"],
        "red": list(payload["red"]),
        "blue": list(payload["blue"]),
        "tokens": tokens,
        "bytes": size["bytes"],
        "costAllowanceUSD": cost,
        "warnings": warnings,
        "coverage": rows,
        "sourceSnapshot": snapshot,
    }


def match_choices(schedule):
    """Expose matches whose qualification/elimination identities are verified."""
    choices = []
    if not isinstance(schedule, list):
        raise ValueError("Unexpected schedule response.")
    for index, match in enumerate(schedule):
        if (
            not isinstance(match, dict)
            or type(match.get("matchType")) is not int
            or match["matchType"] not in MATCH_TYPE_PREFIXES
        ):
            continue
        teams = [
            slot.get("number") if isinstance(slot, dict) else None
            for slot in (match.get(f"team{i}") for i in range(1, 7))
        ]
        if (
            type(match.get("matchNumber")) is int
            and match["matchNumber"] > 0
            and all(type(t) is int and t > 0 for t in teams)
            and len(set(teams)) == 6
        ):
            choices.append(
                {
                    "id": str(index),
                    "number": match["matchNumber"],
                    "prefix": MATCH_TYPE_PREFIXES[match["matchType"]].upper(),
                    "label": MATCH_TYPE_PREFIXES[match["matchType"]].upper()
                    + str(match["matchNumber"]),
                    "red": teams[:3],
                    "blue": teams[3:],
                    "finished": match.get("finished") is True,
                    "scheduleStatus": "completed"
                    if match.get("finished") is True
                    else "pending"
                    if match.get("finished") is False
                    else "unknown",
                }
            )
    return choices


class CompetitionBackend:
    def __init__(self, output, encoding=None, client_factory=CurrentEventClient):
        self.output = Path(output)
        self.encoding = encoding
        self.client_factory = client_factory
        self.event = None
        self.matches = []
        self.selected = None
        self.prepared = None
        self.folder = None
        self.result = None
        self.details = None
        self.schedule_state = "idle"

    def load(self, event):
        self.matches = []
        self.selected = None
        self.prepared = None
        self.result = None
        self.details = None
        self.schedule_state = "error"
        self.event = path_identifier(event.strip())
        self.matches = match_choices(
            self.client_factory().get_event_schedule(self.event)
        )
        self.schedule_state = "available" if self.matches else "empty"
        if not self.matches:
            raise CompetitionError(
                "No selectable match schedule is available. Try refreshing the event."
            )

    def select(self, identifier):
        self.prepared = None
        self.result = None
        self.details = None
        self.selected = None
        self.selected = next(m for m in self.matches if m["id"] == identifier)

    def prepare(self, alliance, budget):
        if self.selected is None or alliance not in ("red", "blue") or budget <= 0:
            raise ValueError(
                "Select a match, alliance and positive input-token budget."
            )
        self.prepared = None
        self.result = None
        self.details = None
        tokenizer, _ = load_tokenizer(self.encoding)
        if tokenizer is None:
            raise CompetitionError(
                "Tokenizer unavailable. Run setup_competition_tokenizer.py first. No paid call made."
            )
        client = self.client_factory()
        match = self.selected
        self.folder = self.output / secrets.token_hex(12)
        try:
            sources_before = source_selection(client)
        except (LovatAPIError, ValueError):
            raise CompetitionError(
                "Cannot verify tournament sources. No paid request is ready; check Lovat access and prepare again."
            ) from None
        historical = get_match_analysis(client, match["red"], match["blue"])
        normalized = build_strategy_match_data(historical)
        context = {
            "event": self.event
            + " "
            + match.get("label", f"QM{match['number']}")
            + (" hypothetical rematch" if match["finished"] else ""),
            "eventHasOccurred": match["finished"],
            "ourAlliance": alliance,
            "temporalScope": "Available at retrieval time; no historical as-of simulation or leakage guarantee.",
        }
        payload = build_llm_payload(normalized, context)
        events = {}
        for team in match["red"] + match["blue"]:
            raw = fetch_current_event(client, self.event, team, include_notes=True)
            compact = build_current_event_strategy(raw)
            save_prepared(raw, compact, self.folder / "current_event")
            events[str(team)] = compact
        write_outputs(
            self.folder,
            {
                "raw_match_data.json": historical,
                "strategy_match_data.json": normalized,
                "llm_payload.json": payload,
            },
        )
        try:
            sources_after = source_selection(client)
        except (LovatAPIError, ValueError):
            write_outputs(
                self.folder,
                {"scouting_sources.json": {"before": sources_before, "after": None}},
            )
            raise CompetitionError(
                "Cannot recheck tournament sources after retrieval. No paid request is ready; prepare again."
            ) from None
        snapshot = {
            "before": sources_before,
            "after": sources_after,
            "unchangedAtBoundaries": sources_before["tournamentKeys"]
            == sources_after["tournamentKeys"],
            "limitations": "Boundary checks do not prove settings stayed unchanged throughout retrieval, aggregate source completeness, or ingestion freshness.",
        }
        write_outputs(self.folder, {"scouting_sources.json": snapshot})
        if not snapshot["unchangedAtBoundaries"]:
            raise CompetitionError(
                "Tournament sources changed during preparation. No paid request is ready; prepare again with a stable selection."
            )
        hardware_snapshot = None
        if getattr(self, "hardware_store", None) is not None:
            from hardware_strategy import build_hardware_snapshot

            hardware_snapshot = build_hardware_snapshot(
                self.hardware_store,
                match["red"] + match["blue"],
                int(self.event[:4]),
                self.event,
            )
        code = run_combined_phase(
            payload,
            events,
            self.event,
            self.folder,
            dry_run=True,
            encoding=self.encoding,
            max_input_tokens=budget,
            max_request_bytes=2000000,
            hardware_snapshot=hardware_snapshot,
        )
        prepared = json.loads((self.folder / "combined_preflight.json").read_text())
        # Audit metadata only: do not alter the exact LLM request or its hash.
        snapshot["requestSha256"] = prepared["requestSha256"]
        prepared["sourceSnapshot"] = snapshot
        prepared["collectionReadiness"] = coverage(prepared)
        prepared["collectedAtUtc"] = sources_after.get("capturedAtUtc")
        write_outputs(
            self.folder,
            {"combined_preflight.json": prepared, "scouting_sources.json": snapshot},
        )
        if code or prepared["measurements"]["estimatedInput"]["tokens"] is None:
            raise CompetitionError(
                "Preflight blocked: "
                + "; ".join(prepared["blockers"])
                + ". No paid call made."
            )
        preflight_summary(prepared)
        self.prepared = prepared

    def generate(self):
        if self.prepared is None:
            raise ValueError("Prepare and review a new request first.")
        # Consume approval before calling: reload/double-click cannot spend twice.
        prepared = self.prepared
        self.prepared = None
        strategy, usage = generate_combined_strategy(prepared, consent=True)
        annotated, warnings = verify_strategy_evidence(
            strategy, prepared["package"]["payload"]
        )
        report = format_report(annotated, prepared["package"]["payload"], warnings)
        write_outputs(
            self.folder,
            {
                "combined_strategy.json": {
                    "strategy": strategy,
                    "evidenceVerification": annotated,
                    "verificationWarnings": warnings,
                    "requestSha256": prepared["requestSha256"],
                },
                "combined_strategy_report.txt": report,
                "combined_usage.json": usage,
            },
        )
        self.result = generate_competition_files(self.folder)
        self.details = {
            "report": report,
            "verificationWarnings": warnings,
            "summaries": build_team_strength_summaries(
                annotated, prepared["package"]["payload"]
            ),
            "coverage": coverage(prepared),
            "analysis": build_analysis(annotated, prepared["package"]["payload"]),
        }


def coverage(prepared):
    rows = {}
    for alliance in ("red", "blue"):
        for team, entry in prepared["package"]["payload"][alliance].items():
            event = entry["currentEvent"]
            data = event.get("data", {})
            counts = dict(data.get("coverage", {}).get("derivedCounts", {}))
            counts.update(usable_report_counts(data))
            state = event["state"]
            if (
                state in ("available", "partial")
                and not counts["reportsWithUsableMetrics"]
                and not counts["reportsWithPopulatedTimelines"]
            ):
                errors = data.get("coverage", {}).get("errors") or any(
                    m.get("errors")
                    or any(o.get("errors") for o in m.get("observations", []))
                    for m in data.get("matches", [])
                )
                state = "unavailable" if errors else "missing"
            elif state == "available" and counts[
                "reportsWithUsableMetrics"
            ] < counts.get("retainedReportObjects", 0):
                state = "partial"
            rows[team] = {"state": state, "counts": counts}
    return rows
