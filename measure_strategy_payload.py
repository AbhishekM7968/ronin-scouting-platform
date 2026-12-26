"""File-only size reporting. Optional tokenization never downloads vocabulary."""

import argparse
import importlib
import json
from pathlib import Path
from unittest.mock import patch

from current_event_strategy import canonical_json


def load_tokenizer(encoding_name=None):
    """Return (encoding, limitation). Install/cache resources separately, never here."""
    if not encoding_name:
        return None, "No encoding supplied; tokens unavailable."
    try:
        tiktoken = importlib.import_module("tiktoken")
        # tiktoken calls read_file only on a vocabulary cache miss. Block that route.
        with patch(
            "tiktoken.load.read_file",
            side_effect=RuntimeError("Vocabulary is not cached locally."),
        ):
            return tiktoken.get_encoding(encoding_name), None
    except (ImportError, ValueError, RuntimeError, OSError):
        return (
            None,
            "Tokenizer or cached vocabulary unavailable; no download attempted.",
        )


def measure_payload(value, tokenizer=None):
    text = canonical_json(value)
    return {
        "bytes": len(text.encode("utf-8")),
        "tokens": len(tokenizer.encode(text, disallowed_special=()))
        if tokenizer
        else None,
        "encoding": tokenizer.name if tokenizer else None,
        "tokenStatus": "APPROXIMATE" if tokenizer else "unavailable",
    }


class PayloadBudgetError(ValueError):
    def __init__(self, message, measured):
        super().__init__(message)
        self.measured = measured


def enforce_budget(payload, *, max_bytes=None, max_tokens=None, tokenizer=None):
    measured = measure_payload(payload, tokenizer)
    for name, limit in (("bytes", max_bytes), ("tokens", max_tokens)):
        if limit is None:
            continue
        if type(limit) is not int or limit <= 0:
            raise ValueError("Budgets must be positive integers.")
        if measured[name] is None:
            raise PayloadBudgetError(
                "Cannot enforce token budget: tokenizer unavailable.", measured
            )
        if measured[name] > limit:
            raise PayloadBudgetError(
                f"Oversized payload: {measured[name]} {name} exceeds {limit}; nothing truncated.",
                measured,
            )
    return measured


def measure_sections(payload, tokenizer=None):
    """Top-level sections are measured independently; boundaries affect token totals."""
    return {key: measure_payload(value, tokenizer) for key, value in payload.items()}


def measure_current_event_sections(view, tokenizer=None):
    """Overlapping diagnostic subsets, not an additive attribution of all tokens."""
    matches = view.get("matches", [])
    observations = [o for m in matches for o in m.get("observations", [])]
    sections = {
        "metrics": [o["source"].get("metrics") for o in observations],
        "comparisons": [m.get("derived", {}).get("metricComparisons") for m in matches],
        "timelines": [
            o.get("derived", {}).get("timelineSummary") for o in observations
        ],
        "coverage": view.get("coverage"),
        "timestamps": [o.get("timestamps") for o in observations],
    }
    return measure_sections(sections, tokenizer)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "--encoding", help="Optional locally cached tiktoken encoding, e.g. o200k_base"
    )
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.input.read_text())
        payload = data.get("payload", data)
        tokenizer, limitation = load_tokenizer(args.encoding)
        event_sections = {}
        if "matches" in payload:
            event_sections["currentEvent"] = measure_current_event_sections(
                payload, tokenizer
            )
        for alliance in ("red", "blue"):
            for team, entry in payload.get(alliance, {}).items():
                view = entry.get("currentEvent", {}).get("data")
                if view is not None:
                    event_sections[team] = measure_current_event_sections(
                        view, tokenizer
                    )
        print(
            json.dumps(
                {
                    "total": measure_payload(payload, tokenizer),
                    "sections": measure_sections(payload, tokenizer),
                    "limitation": limitation,
                    "currentEventSections": event_sections,
                    "contextFit": "unverified; excludes future prompt/schema and server framing",
                },
                indent=2,
            )
        )
    except (OSError, ValueError, TypeError, AttributeError):
        parser.exit(1, "Could not measure the supplied JSON file.\n")


if __name__ == "__main__":
    main()
