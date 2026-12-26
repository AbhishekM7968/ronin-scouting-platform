"""Optional Phase 5 orchestration; only an explicit y authorizes one API call."""

import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from data_safety import DataSafetyError, ensure_no_credentials
from llm_payload import build_llm_payload


def has_observations(value):
    if isinstance(value, dict):
        return any(has_observations(item) for item in value.values())
    return value is not None


def write_outputs(output_dir, files):
    """Prepare all content before replacing files; each replacement is atomic."""
    output_dir.mkdir(parents=True, exist_ok=True)
    prepared = []
    try:
        for name, data in files.items():
            ensure_no_credentials(data)
            text = (
                data
                if isinstance(data, str)
                else json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
                + "\n"
            )
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=output_dir,
                prefix=".pending-",
                delete=False,
            ) as file:
                prepared.append((Path(file.name), output_dir / name))
                file.write(text)
        for temporary, destination in prepared:
            temporary.replace(destination)
    finally:
        for temporary, _ in prepared:
            temporary.unlink(missing_ok=True)


def run_ai_phase(strategy_match_data, output_dir):
    payload = build_llm_payload(strategy_match_data)
    write_outputs(output_dir, {"llm_payload.json": payload})
    for alliance in ("red", "blue"):
        for team, data in payload[alliance].items():
            if "error" in data:
                print(
                    f"Warning: {alliance.title()} team {team} could not be retrieved; missing data is not zero.",
                    file=sys.stderr,
                )
            elif not has_observations(data["performance"]) and not has_observations(
                data["tendencies"]
            ):
                print(
                    f"Warning: {alliance.title()} team {team} has no available scouting metrics; missing data is not zero.",
                    file=sys.stderr,
                )
            elif data.get("dataWarnings"):
                print(
                    f"Note: {alliance.title()} team {team} has data limitations; see llm_payload.json.",
                    file=sys.stderr,
                )
    print("Data ready for AI strategy.")
    print("Generate AI strategy? [y/N] ", end="", flush=True)
    try:
        consent = input().strip().lower()
    except (EOFError, KeyboardInterrupt):
        consent = ""
    if consent != "y":
        print(
            "AI strategy skipped. No OpenAI request made. Any previous AI outputs are unchanged and may be stale."
        )
        return 0

    # Import the SDK-dependent code only after consent; Lovat works without an API key.
    from strategy_llm import generate_strategy, StrategyLLMError
    from evidence_verifier import verify_strategy_evidence
    from strategy_report import format_report, format_usage

    try:
        strategy, usage = generate_strategy(payload)
        annotated, warnings = verify_strategy_evidence(strategy, payload)
        report = format_report(annotated, payload, warnings)
        saved = {
            "strategy": strategy,
            "evidenceVerification": annotated,
            "verificationWarnings": warnings,
            "payloadSha256": usage["payloadSha256"],
        }
        write_outputs(
            output_dir,
            {
                "llm_strategy.json": saved,
                "strategy_report.txt": report,
                "usage.json": usage,
            },
        )
    except (StrategyLLMError, DataSafetyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        print(
            "Any previous AI files are unchanged and may describe a different match.",
            file=sys.stderr,
        )
        return 1
    for warning in warnings:
        print("Evidence warning: " + warning, file=sys.stderr)
    print(report)
    print(format_usage(usage))
    return 0
