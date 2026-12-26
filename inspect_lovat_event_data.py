"""Inspect known or manually observed Lovat GET requests, outside the strategy pipeline."""

import argparse
from datetime import datetime, timezone
from getpass import getpass
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qsl, unquote, urlsplit

from dotenv import load_dotenv
import requests

from lovat_client import BASE_URL

ROOT = Path(__file__).resolve().parent
REDACTED = "[REDACTED]"
SENSITIVE = re.compile(
    r"authorization|cookie|token|secret|password|credential|apikey|signature", re.I
)


class DiscoveryError(Exception):
    """A safe error message without request headers or response bodies."""


def sensitive_name(name):
    return bool(SENSITIVE.search(re.sub(r"[^a-zA-Z]", "", name)))


def sanitize(data):
    """Redact credential fields and known secrets; preserve other JSON values."""
    secrets = [
        value
        for key, value in os.environ.items()
        if sensitive_name(key) and value and not value.startswith("your_")
    ]

    def clean_text(text):
        for secret in sorted(secrets, key=len, reverse=True):
            text = text.replace(secret, REDACTED)
        text = re.sub(r"(?i)Bearer\s+[^\s\"<>]+", REDACTED, text)
        text = re.sub(
            r"\b(?:sk-[\w-]{16,}|gh[pousr]_[\w]{20,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)\b",
            REDACTED,
            text,
        )
        # Also cover credentials echoed inside free-text notes or URLs.
        text = re.sub(
            r"(?i)((?:api[_-]?key|token|password|secret|authorization)\s*[=:]\s*)[^\s&\"<>]+",
            r"\1[REDACTED]",
            text,
        )
        return text

    def walk(value):
        if isinstance(value, dict):
            return {
                clean_text(key): REDACTED if sensitive_name(key) else walk(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [walk(item) for item in value]
        return clean_text(value) if isinstance(value, str) else value

    return walk(data)


def verified_url(request):
    """Validate origin only. The user must establish that a custom request was observed."""
    if not request or any(char.isspace() or ord(char) < 32 for char in request):
        raise DiscoveryError("Supply an exact URL or path without whitespace.")
    url = (
        BASE_URL + request
        if request.startswith("/") and not request.startswith("//")
        else request
    )
    try:
        parts = urlsplit(url)
        valid = (
            parts.scheme == "https"
            and parts.netloc == "api.lovat.app"
            and parts.path.startswith("/v1/")
            and not parts.fragment
        )
        decoded = unquote(url)
        if not valid or "\\" in decoded or sanitize(decoded) != decoded:
            raise ValueError
        if any(sensitive_name(key) for key, _ in parse_qsl(parts.query)):
            raise ValueError
    except ValueError:
        raise DiscoveryError(
            "Only credential-free HTTPS api.lovat.app /v1/ requests are accepted."
        ) from None
    return url


def inspect_request(request):
    url = verified_url(request)
    token = os.environ.get("LOVAT_TOKEN", "").strip()
    if not token or token.startswith("your_"):
        raise DiscoveryError(
            "Set LOVAT_TOKEN in your local .env before inspecting a request."
        )
    try:
        # Disable netrc overrides and redirects so credentials stay on the validated origin.
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                timeout=(5, 30),
                allow_redirects=False,
            )
    except requests.Timeout:
        raise DiscoveryError("Lovat request timed out; no sample was saved.") from None
    except requests.RequestException:
        raise DiscoveryError("Unable to contact Lovat; no sample was saved.") from None
    if not 200 <= response.status_code < 300:
        raise DiscoveryError(
            f"HTTP {response.status_code}; response body and headers suppressed."
        )
    try:
        data = response.json()
    except ValueError:
        raise DiscoveryError(
            f"HTTP {response.status_code}; response was not valid JSON."
        ) from None
    return sanitize(
        {
            "request": {"method": "GET", "url": url},
            "httpStatus": response.status_code,
            "capturedAtUtc": datetime.now(timezone.utc).isoformat(),
            "response": data,
        }
    )


def structure(data, path="$"):
    """Describe every observed path/type, including heterogeneous array items."""
    result = {f"{path}: {type(data).__name__}"}
    if isinstance(data, dict):
        for key, value in data.items():
            result.update(structure(value, f"{path}[{json.dumps(key)}]"))
    elif isinstance(data, list):
        for value in data:
            result.update(structure(value, path + "[]"))
    return result


def main(argv=None):
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--team", type=int, help="Use a known category or breakdown route"
    )
    mode.add_argument(
        "--request",
        action="store_true",
        help="Paste an observed GET URL at a hidden prompt",
    )
    mode.add_argument(
        "--tournament-source",
        action="store_true",
        help="Read the observed tournament-source setting (GET only)",
    )
    mode.add_argument(
        "--compare",
        nargs=2,
        metavar=("FIRST", "SECOND"),
        help="Compare two saved sample structures offline",
    )
    parser.add_argument("--kind", choices=("category", "breakdown"), default="category")
    parser.add_argument(
        "--label",
        default="sample",
        help="Local sample label: letters, digits, hyphens, underscores",
    )
    args = parser.parse_args(argv)
    try:
        if args.compare:
            samples = [
                sanitize(json.loads(Path(path).read_text()))["response"]
                for path in args.compare
            ]
            first, second = (structure(sample) for sample in samples)
            print(
                json.dumps(
                    {
                        "onlyInFirst": sorted(first - second),
                        "onlyInSecond": sorted(second - first),
                    },
                    indent=2,
                )
            )
            return 0
        if (
            not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", args.label)
            or sanitize(args.label) != args.label
        ):
            raise DiscoveryError(
                "Use a non-secret sample label with letters, digits, hyphens or underscores."
            )
        if args.team is not None:
            if args.team <= 0:
                raise DiscoveryError("Team number must be a positive integer.")
            request = f"/v1/analysis/{args.kind}/team/{args.team}"
        elif args.tournament_source:
            request = "/v1/manager/settings/tournamentsource"
        else:
            request = getpass(
                "Paste the exact observed GET Request URL (hidden; no headers): "
            )
        sample = inspect_request(request)
        folder = ROOT / "discovery" / "samples"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        destination = folder / f"{args.label}-{stamp}.json"
        destination.write_text(json.dumps(sample, indent=2, ensure_ascii=False) + "\n")
        data = sample["response"]
        print(f"HTTP {sample['httpStatus']}")
        print(
            "Top-level keys: "
            + json.dumps(list(data) if isinstance(data, dict) else [])
        )
        print(json.dumps(data, indent=2, ensure_ascii=False))
        print(f"Saved sanitized sample to discovery/samples/{destination.name}")
        return 0
    except DiscoveryError as error:
        print(str(error))
        return 1
    except (OSError, ValueError, KeyError, TypeError, EOFError):
        # Never print arbitrary exception text: it can contain a URL, secret, or response.
        print("Unable to read, compare, or save the sample.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
