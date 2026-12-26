"""Build only the normalized scouting context required by the strategy model."""

from copy import deepcopy
import os

from data_safety import ensure_no_credentials


def build_llm_payload(strategy_match_data, match_context=None):
    # Event is optional configuration, never a filter in the Lovat API client.
    context = {
        "event": os.getenv("MATCH_EVENT", "").strip() or None,
        "eventHasOccurred": os.getenv("MATCH_EVENT_HAS_OCCURRED", "false").lower()
        == "true",
        "dataType": "historical Lovat scouting aggregates",
        "sourceCoverageKnown": False,
        "sampleCountsKnown": False,
        "ourAlliance": "red",
    }
    if match_context is not None:
        context.update(match_context)
    if context["ourAlliance"] not in ("red", "blue"):
        raise ValueError("ourAlliance must be red or blue.")
    payload = {"matchContext": context, "red": {}, "blue": {}}
    for alliance in ("red", "blue"):
        for team, data in strategy_match_data[alliance].items():
            tendencies = {}
            for field, distribution in data["tendencies"].items():
                tendencies[field + "Percent"] = (
                    None
                    if distribution is None
                    else {
                        selection: entry["percent"]
                        for selection, entry in distribution.items()
                    }
                )
            entry = {
                "teamNumber": data["teamNumber"],
                "performance": deepcopy(data["performance"]),
                "tendencies": tendencies,
                "dataWarnings": list(data.get("dataWarnings", [])),
            }
            if "error" in data:
                entry["error"] = data["error"]
            payload[alliance][team] = entry
    # Shared interpretation rules live once in strategy_prompt, not six times here.
    ensure_no_credentials(payload)
    return payload
