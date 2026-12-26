"""One optional Responses API request; no Lovat networking or automatic retries."""

import hashlib
import json
import os
from datetime import datetime, timezone

from openai import OpenAI, OpenAIError
from pydantic import ValidationError

from data_safety import ensure_no_credentials
from strategy_prompt import STRATEGY_INSTRUCTIONS
from strategy_schema import MatchStrategy, validate_team_assignments


DEFAULT_MODEL = "gpt-5.6-terra"


class StrategyLLMError(Exception):
    """Safe user-facing error; never includes API bodies, headers, or keys."""


def extract_usage(response, model, payload_text):
    raw_usage = response.usage.model_dump(mode="json") if response.usage else {}
    details = raw_usage.get("input_tokens_details") or {}
    return {
        "model": response.model or model,
        "requestedModel": model,
        "responseId": response.id,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "payloadSha256": hashlib.sha256(payload_text.encode("utf-8")).hexdigest(),
        "serviceTier": response.service_tier,
        "inputTokens": raw_usage.get("input_tokens"),
        "cachedInputTokens": details.get("cached_tokens"),
        "outputTokens": raw_usage.get("output_tokens"),
        "reasoningTokens": (raw_usage.get("output_tokens_details") or {}).get(
            "reasoning_tokens"
        ),
        "totalTokens": raw_usage.get("total_tokens"),
        # Preserve extra usage fields, including cache writes when exposed.
        "apiUsage": raw_usage,
    }


def generate_strategy(payload):
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key or key == "your_openai_api_key_here":
        raise StrategyLLMError(
            "OPENAI_API_KEY is missing. Add it to the local .env beside main.py or the deployment environment."
        )
    model = os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    effort = os.getenv("OPENAI_REASONING_EFFORT", "medium").strip()
    verbosity = os.getenv("OPENAI_VERBOSITY", "low").strip()
    if effort not in {"none", "low", "medium", "high", "xhigh", "max"}:
        raise StrategyLLMError(
            "Invalid OPENAI_REASONING_EFFORT; use medium to start. Pro mode is not enabled."
        )
    if verbosity not in {"low", "medium", "high"}:
        raise StrategyLLMError("OPENAI_VERBOSITY must be low, medium, or high.")
    ensure_no_credentials(payload)
    ensure_no_credentials(STRATEGY_INSTRUCTIONS)
    payload_text = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    try:
        # Explicit Standard processing overrides project-level Fast/Priority defaults.
        # No SDK retries: even a timeout does not authorize a second paid request.
        with OpenAI(
            api_key=key,
            base_url="https://api.openai.com/v1",
            max_retries=0,
            timeout=120.0,
        ) as client:
            response = client.responses.parse(
                model=model,
                reasoning={"effort": effort},
                text={"verbosity": verbosity},
                service_tier="default",
                store=False,
                tools=[],
                tool_choice="none",
                max_output_tokens=8000,
                prompt_cache_options={"mode": "explicit"},
                input=[
                    {
                        "role": "developer",
                        "content": [
                            {
                                "type": "input_text",
                                "text": STRATEGY_INSTRUCTIONS,
                                "prompt_cache_breakpoint": {"mode": "explicit"},
                            }
                        ],
                    },
                    {"role": "user", "content": payload_text},
                ],
                text_format=MatchStrategy,
            )
    except (ValidationError, ValueError):
        raise StrategyLLMError(
            "OpenAI output could not be parsed as the strict strategy schema. No retry was made."
        ) from None
    except OpenAIError:
        raise StrategyLLMError(
            "OpenAI request failed or timed out. Check your API key, billing, model access, "
            "configuration, and network. Local scouting files are retained. No retry was made."
        ) from None

    if any(
        getattr(part, "type", None) == "refusal"
        for item in response.output
        for part in getattr(item, "content", [])
    ):
        raise StrategyLLMError(
            "OpenAI declined to generate a strategy. No retry was made."
        )
    if response.status != "completed":
        raise StrategyLLMError(
            "OpenAI returned an incomplete or unsuccessful response. No retry was made."
        )
    if response.output_parsed is None:
        raise StrategyLLMError("OpenAI returned no parsed strategy. No retry was made.")
    try:
        strategy = MatchStrategy.model_validate(response.output_parsed)
        validate_team_assignments(strategy, payload)
    except (ValidationError, ValueError):
        raise StrategyLLMError(
            "Strategy failed schema or alliance-assignment validation. No retry was made."
        ) from None
    data = strategy.model_dump(mode="json")
    usage = extract_usage(response, model, payload_text)
    ensure_no_credentials(data)
    ensure_no_credentials(usage)
    return data, usage
