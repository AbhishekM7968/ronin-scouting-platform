"""Exact offline request preparation and separately guarded, one-call execution."""

from collections import Counter
from copy import deepcopy
import os

from openai import OpenAI, OpenAIError
from pydantic import ValidationError

from combined_llm_payload import (
    build_combined_package,
    validate_alliances,
    SCHEMA_VERSION,
)
from combined_strategy_prompt import COMBINED_INSTRUCTIONS, PROMPT_VERSION
from combined_strategy_schema import CombinedMatchStrategy, structured_format
from current_event_llm_payload import (
    reconstruct_comparisons,
    VIEW_VERSION,
    COMPARISON_RULES,
)
from current_event_strategy import canonical_json, source_hash, FIELDS, field_state
from data_safety import ensure_no_credentials
from strategy_llm import DEFAULT_MODEL, StrategyLLMError, extract_usage
from strategy_schema import validate_team_assignments
from hardware_strategy import validate_hardware_for_payload
from measure_strategy_payload import enforce_budget


def preflight_issues(payload):
    """Reject ambiguous citations before spending; retain unresolved empty matches."""
    validate_alliances(payload)
    if payload.get("schemaVersion") != SCHEMA_VERSION:
        raise ValueError("Unsupported combined payload version.")
    issues = []
    if "hardwareSnapshot" in payload:
        try:
            validate_hardware_for_payload(payload["hardwareSnapshot"], payload)
        except (ValueError, TypeError, KeyError, AttributeError):
            issues.append(
                "Hardware snapshot identity, applicability or integrity is invalid."
            )
    for alliance in ("red", "blue"):
        for team, entry in payload[alliance].items():
            event = entry["currentEvent"]
            if event["state"] not in ("available", "partial"):
                continue
            view = event["data"]
            if (
                view["teamNumber"] != entry["teamNumber"]
                or view["tournamentKey"] != payload["matchContext"]["tournamentKey"]
                or view.get("schemaVersion") != VIEW_VERSION
                or view.get("comparisonRepresentation") != COMPARISON_RULES
            ):
                issues.append(f"Team {team}: inconsistent event identity or version.")
                continue
            matches = view["matches"]
            match_ids = Counter(
                m.get("matchIdentity") for m in matches if m.get("matchIdentity")
            )
            report_ids = Counter(
                o.get("reportUuid") for m in matches for o in m["observations"]
            )
            if any(n > 1 for n in match_ids.values()) or any(
                n > 1 for n in report_ids.values()
            ):
                issues.append(
                    f"Team {team}: ambiguous duplicate match/report identifiers."
                )
            for match in matches:
                reconstruct_comparisons(view, match)
                for observation in match["observations"]:
                    identity, uuid = (
                        match.get("matchIdentity"),
                        observation.get("reportUuid"),
                    )
                    eligible = (
                        isinstance(identity, str)
                        and bool(identity)
                        and isinstance(uuid, str)
                        and bool(uuid)
                        and match_ids[identity] == 1
                        and report_ids[uuid] == 1
                        and not any(
                            "UUID" in e
                            for e in observation.get("errors", [])
                            if isinstance(e, str)
                        )
                    )
                    if not eligible or observation.get("referenceEligible") is not True:
                        issues.append(
                            f"Team {team}: an observation is not eligible for unambiguous citation."
                        )
                    metrics = observation["source"]["metrics"]
                    expected = {
                        state: [
                            f for f in FIELDS if field_state(metrics, f)[0] == state
                        ]
                        for state in ("missing", "null", "invalid")
                    }
                    expected = {k: v for k, v in expected.items() if v}
                    if observation.get("fieldStatus") != expected:
                        issues.append(
                            f"Team {team}: field-status metadata does not match retained source values."
                        )
    return list(dict.fromkeys(issues))


def request_measurements(request, tokenizer=None):
    """Measure supplied text, separately from escaped HTTP JSON serialization."""

    def text_size(text):
        return {
            "bytes": len(text.encode("utf-8")),
            "tokens": len(tokenizer.encode(text, disallowed_special=()))
            if tokenizer
            else None,
        }

    parts = {
        "instructions": text_size(request["input"][0]["content"][0]["text"]),
        "payload": text_size(request["input"][1]["content"]),
        "structuredFormat": text_size(canonical_json(request["text"]["format"])),
    }
    parts["estimatedInput"] = {
        key: sum(p[key] for p in parts.values())
        if key == "bytes" or tokenizer
        else None
        for key in ("bytes", "tokens")
    }
    parts["serializedRequest"] = text_size(canonical_json(request))
    parts.update(
        encoding=tokenizer.name if tokenizer else None,
        tokenStatus="APPROXIMATE" if tokenizer else "unavailable",
        contextFit="unverified",
        outputTokenCeiling=request["max_output_tokens"],
    )
    return parts


def prepare_combined_request(
    historical,
    current_events,
    tournament_key,
    *,
    tokenizer=None,
    max_input_tokens=None,
    max_request_bytes=None,
    hardware_snapshot=None,
):
    package = build_combined_package(
        historical, current_events, tournament_key, tokenizer=tokenizer
    )
    payload = package["payload"]
    if hardware_snapshot is not None:
        validate_hardware_for_payload(hardware_snapshot, payload)
        payload["hardwareSnapshot"] = deepcopy(hardware_snapshot)
        package["auditManifest"]["hardwareSnapshotSha256"] = hardware_snapshot[
            "snapshotSha256"
        ]
        package["auditManifest"]["payloadSha256"] = source_hash(payload)
        package["size"] = enforce_budget(payload, tokenizer=tokenizer)
    issues = preflight_issues(payload)
    effort = os.getenv("OPENAI_REASONING_EFFORT", "medium").strip()
    verbosity = os.getenv("OPENAI_VERBOSITY", "low").strip()
    if effort not in {
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    } or verbosity not in {"low", "medium", "high"}:
        raise ValueError("Invalid reasoning effort or verbosity configuration.")
    request = {
        "model": os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        "reasoning": {"effort": effort},
        "text": {"verbosity": verbosity, "format": structured_format()},
        "service_tier": "default",
        "store": False,
        "tools": [],
        "tool_choice": "none",
        "max_output_tokens": 8000,
        "prompt_cache_options": {"mode": "explicit"},
        "input": [
            {
                "role": "developer",
                "content": [
                    {
                        "type": "input_text",
                        "text": COMBINED_INSTRUCTIONS,
                        "prompt_cache_breakpoint": {"mode": "explicit"},
                    }
                ],
            },
            {"role": "user", "content": canonical_json(payload)},
        ],
    }
    ensure_no_credentials(request)
    measured = request_measurements(request, tokenizer)
    for limit, value, label in (
        (max_input_tokens, measured["estimatedInput"]["tokens"], "input tokens"),
        (max_request_bytes, measured["serializedRequest"]["bytes"], "request bytes"),
    ):
        if limit is not None:
            if type(limit) is not int or limit <= 0:
                raise ValueError("Request budgets must be positive integers.")
            if value is None:
                issues.append(
                    f"Cannot enforce {label} budget: measurement unavailable."
                )
            elif value > limit:
                issues.append(
                    f"Oversized request: {value} {label} exceeds {limit}; nothing truncated."
                )
    return {
        "preflightVersion": "6E.1",
        "promptVersion": PROMPT_VERSION,
        "package": package,
        "request": request,
        "requestSha256": source_hash(request),
        "measurements": measured,
        "blockers": issues,
        "maxInputTokens": max_input_tokens,
        "maxRequestBytes": max_request_bytes,
        "limitations": [
            "Token estimates exclude server-specific framing; exact model tokenizer and context capacity are unverified.",
            "Historical and event data may overlap. Missing event data is not a capability deficit.",
        ],
    }


def generate_combined_strategy(preflight, *, consent=False):
    """Send the reviewed in-memory request once; never rebuild it after consent."""
    if consent is not True:
        raise StrategyLLMError("Explicit consent is required for the combined request.")
    request = preflight["request"]
    payload = preflight["package"]["payload"]
    if (
        source_hash(request) != preflight["requestSha256"]
        or canonical_json(payload) != request["input"][1]["content"]
        or source_hash(payload)
        != preflight["package"]["auditManifest"]["payloadSha256"]
    ):
        raise StrategyLLMError(
            "Prepared request changed; run preflight again before consent."
        )
    if preflight["blockers"] or preflight_issues(payload):
        raise StrategyLLMError("Preflight has blockers; no request made.")
    # A future live run needs a deliberately chosen budget, never a guessed context limit.
    if (
        preflight["maxInputTokens"] is None
        or preflight["measurements"]["estimatedInput"]["tokens"] is None
    ):
        raise StrategyLLMError(
            "A measured, explicit input-token budget is required before a paid combined run."
        )
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key or key == "your_openai_api_key_here":
        raise StrategyLLMError("OPENAI_API_KEY is missing; no request made.")
    ensure_no_credentials(request)
    try:
        with OpenAI(
            api_key=key,
            base_url="https://api.openai.com/v1",
            max_retries=0,
            timeout=120.0,
        ) as client:
            response = client.responses.create(**request)
        if response.status != "completed" or any(
            getattr(part, "type", None) == "refusal"
            for item in response.output
            for part in getattr(item, "content", [])
        ):
            raise StrategyLLMError(
                "Combined strategy was incomplete or refused. No retry was made."
            )
        strategy = CombinedMatchStrategy.model_validate_json(response.output_text)
        validate_team_assignments(strategy, payload)
    except OpenAIError:
        raise StrategyLLMError(
            "Combined OpenAI request failed. No retry was made."
        ) from None
    except (ValidationError, ValueError):
        raise StrategyLLMError(
            "Combined output failed strict schema or alliance validation. No retry was made."
        ) from None
    data = strategy.model_dump(mode="json")
    usage = extract_usage(response, request["model"], request["input"][1]["content"])
    usage["requestSha256"] = preflight["requestSha256"]
    ensure_no_credentials(data)
    ensure_no_credentials(usage)
    return data, usage
