"""Saved-file combined workflow; dry-run is the default and never asks for a key."""

import json
from pathlib import Path

from ai_workflow import write_outputs
from combined_strategy_llm import prepare_combined_request, generate_combined_strategy
from combined_evidence_verifier import verify_strategy_evidence
from combined_strategy_report import format_report
from current_event_strategy import canonical_json
from measure_strategy_payload import load_tokenizer
from strategy_llm import StrategyLLMError
from strategy_report import format_usage


def run_combined_phase(
    historical,
    current_events,
    tournament_key,
    output_dir,
    *,
    dry_run=True,
    encoding=None,
    max_input_tokens=None,
    max_request_bytes=None,
    hardware_snapshot=None,
):
    tokenizer, limitation = load_tokenizer(encoding)
    prepared = prepare_combined_request(
        historical,
        current_events,
        tournament_key,
        tokenizer=tokenizer,
        max_input_tokens=max_input_tokens,
        max_request_bytes=max_request_bytes,
        hardware_snapshot=hardware_snapshot,
    )
    prepared["tokenizerLimitation"] = limitation
    output_dir = Path(output_dir)
    write_outputs(
        output_dir,
        {
            "combined_payload.json": prepared["package"]["payload"],
            "combined_audit_manifest.json": prepared["package"]["auditManifest"],
            "combined_instructions.txt": prepared["request"]["input"][0]["content"][0][
                "text"
            ],
            "combined_schema.json": prepared["request"]["text"]["format"],
            "combined_request.json": canonical_json(prepared["request"]),
            "combined_preflight.json": prepared,
        },
    )
    size = prepared["measurements"]["estimatedInput"]
    print(f"Saved combined preflight to {output_dir / 'combined_preflight.json'}")
    print(
        f"Input components: {size['bytes']} bytes; approximate tokens: "
        f"{size['tokens'] if size['tokens'] is not None else 'unavailable'}. Context fit is unverified."
    )
    print("Request SHA-256: " + prepared["requestSha256"])
    if prepared["blockers"]:
        for issue in prepared["blockers"]:
            print("Preflight blocked: " + issue)
        return 2
    if dry_run:
        print(
            "Dry-run complete. No OpenAI or Lovat request made; any previous strategy files may be stale."
        )
        return 0
    if max_input_tokens is None or size["tokens"] is None:
        print(
            "Paid run blocked: supply an explicit input-token budget and a locally cached tokenizer after reviewing context capacity."
        )
        return 2
    print(
        "Generate combined AI strategy for this exact request? [y/N] ",
        end="",
        flush=True,
    )
    try:
        consent = input().strip().lower() == "y"
    except (EOFError, KeyboardInterrupt):
        consent = False
    if not consent:
        print(
            "Combined AI strategy skipped. No OpenAI request made; previous strategy files are unchanged."
        )
        return 0
    try:
        strategy, usage = generate_combined_strategy(prepared, consent=True)
        annotated, warnings = verify_strategy_evidence(
            strategy, prepared["package"]["payload"]
        )
        report = format_report(annotated, prepared["package"]["payload"], warnings)
        write_outputs(
            output_dir,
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
    except StrategyLLMError as error:
        print(f"Error: {error} Previous strategy files are unchanged and may be stale.")
        return 1
    print(report)
    print(format_usage(usage))
    return 0


def load_event_files(specifications):
    """Explicit TEAM=FILE inputs; duplicate keys cannot silently overwrite a team."""
    events = {}
    for specification in specifications:
        team, separator, filename = specification.partition("=")
        if (
            not separator
            or not team.isascii()
            or not team.isdigit()
            or int(team) <= 0
            or str(int(team)) != team
        ):
            raise ValueError(
                "Use --current-event TEAM=PATH with a positive canonical team number."
            )
        if team in events:
            raise ValueError("Duplicate current-event input team.")
        events[team] = (
            None
            if filename == "unavailable"
            else json.loads(Path(filename).read_text())
        )
    return events
