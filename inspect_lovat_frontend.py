"""Search supplied local frontend text. Never execute code or make requests."""

import argparse
import json
from pathlib import Path
import re

from dotenv import load_dotenv
from inspect_lovat_event_data import ROOT, sanitize

TERMS = (
    "tournamentsource",
    "tournamentSource",
    "/v1/manager/settings/tournamentsource",
    "settings/tournamentsource",
    "tournamentKey",
    "tournaments",
    "teamSource",
    "teamsource",
)
# Suppress the whole window if it may include authentication material. This is
# intentionally conservative; nearby auth code can hide an otherwise useful hit.
CREDENTIAL = re.compile(
    r"authorization|cookie|token|secret|password|credential|api[_-]?key|signature", re.I
)
METHOD = re.compile(
    r"""(?:["']?method["']?\s*:\s*["'](GET|POST|PUT|PATCH|DELETE)["']|\.(get|post|put|patch|delete)\s*\()""",
    re.I,
)
FIELD = re.compile(r"""(?:["']([A-Za-z_$][\w$]*)["']|\b([A-Za-z_$][\w$]*))\s*:""")


def search_source(text, radius=220, limit=20):
    """Literal matches with bounded context; nearby literals are hints, not proof."""
    pattern = re.compile(
        "|".join(re.escape(term) for term in sorted(TERMS, key=len, reverse=True))
    )
    hits = []
    for match in pattern.finditer(text):
        if len(hits) == limit:
            return {"matches": hits, "truncated": True}
        context = text[max(0, match.start() - radius) : match.end() + radius]
        clean = sanitize(context)
        suppressed = clean != context or bool(CREDENTIAL.search(context))
        hits.append(
            {
                "line": text.count("\n", 0, match.start()) + 1,
                "column": match.start() - text.rfind("\n", 0, match.start()),
                "term": match.group(),
                "context": "[SUPPRESSED: possible credentials nearby]"
                if suppressed
                else clean,
                "nearbyMethodLiterals": []
                if suppressed
                else sorted(
                    {
                        next(value for value in groups if value).upper()
                        for groups in METHOD.findall(context)
                    }
                ),
                "nearbyPropertyNames": []
                if suppressed
                else sorted({a or b for a, b in FIELD.findall(context)}),
            }
        )
    return {"matches": hits, "truncated": False}


def main(argv=None):
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "files", nargs="+", help="Credential-free saved JS/text files; no URLs"
    )
    args = parser.parse_args(argv)
    result = 0
    for index, filename in enumerate(args.files, 1):
        path = Path(filename)
        # Do not read .env, browser profiles, arbitrary binaries, or directories.
        if path.suffix.lower() not in (
            ".js",
            ".mjs",
            ".cjs",
            ".txt",
            ".json",
            ".html",
            ".map",
        ) or path.name.startswith(".env"):
            print(f"Input {index}: unsupported file type.")
            result = 1
            continue
        try:
            source = path.read_text(encoding="utf-8")
            print(
                json.dumps(
                    {"input": index, "status": "NOT VERIFIED", **search_source(source)},
                    indent=2,
                )
            )
        except (OSError, UnicodeError):
            print(f"Input {index}: unable to read local text file.")
            result = 1
    return result


if __name__ == "__main__":
    raise SystemExit(main())
