"""Conservative public-source extraction into the existing review queue.

Only explicit labelled fields are proposed. This does not inspect images, interpret
video, infer capabilities from match statistics, or automatically confirm a claim.
"""

import csv
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import requests
from hardware_store import identity
from scout_review import safe_content


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif tag in ("p", "div", "li", "br", "tr", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("p", "div", "li", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def source_url(value):
    safe_content(value)
    p = urlsplit(value)
    if (
        p.scheme != "https"
        or p.username
        or p.password
        or p.port
        or p.query
        or p.fragment
    ):
        raise ValueError(
            "Use a public source link without credentials or query parameters."
        )
    if p.hostname == "www.chiefdelphi.com" and re.fullmatch(
        r"/t/(?:[A-Za-z0-9_-]+/)?\d+/?", p.path
    ):
        return value
    if (
        p.hostname == "raw.githubusercontent.com"
        and re.fullmatch(
            r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+\.(?:md|txt)", p.path
        )
        and ".." not in p.path
    ):
        return value
    raise ValueError(
        "Use a Chief Delphi topic or a raw GitHub .md/.txt document. Other sources can be entered as manual observations."
    )


def fetch_text(url):
    source_url(url)
    with requests.get(
        url, timeout=(5, 20), allow_redirects=False, stream=True
    ) as response:
        if response.status_code != 200:
            raise ValueError("Could not read that public source.")
        content_type = response.headers.get("Content-Type", "")
        if not any(
            t in content_type for t in ("text/html", "text/plain", "text/markdown")
        ):
            raise ValueError("Unsupported source format.")
        chunks = []
        size = 0
        for chunk in response.iter_content(65536):
            size += len(chunk)
            if size > 512000:
                raise ValueError(
                    "Source is too large. Use a shorter technical document."
                )
            chunks.append(chunk)
    text = b"".join(chunks).decode("utf-8")
    if "html" in content_type:
        parser = VisibleText()
        parser.feed(text)
        text = "".join(parser.parts)
    safe_content(text)
    return text[:128000]


LABELS = {
    "scoring mechanism": "mechanism",
    "intake": "intake",
    "shooter configuration": "aiming",
    "shooter / aiming": "aiming",
    "drivetrain": "drivetrain",
    "hopper capacity": "hopper",
    "climbing": "climb",
}
OPTIONS = {
    "mechanism": {"shooter": "shooter", "dumper": "dumper", "hybrid": "hybrid"},
    "intake": {"ground": "ground", "human-player": "human-player", "both": "both"},
    "aiming": {
        "turret": "turreted",
        "turreted": "turreted",
        "fixed": "fixed",
        "fixed shooter": "fixed",
        "adjustable": "adjustable",
    },
}


def extract_findings(text):
    """Exact field labels only; ambiguous or narrative prose stays unclassified."""
    found = []
    for line in text.splitlines():
        clean = re.sub(r"[*`#]", "", line).strip().strip("|").strip()
        match = re.fullmatch(r"([^:|]{2,60})\s*[:|]\s*(.{1,250})", clean)
        if not match:
            continue
        field = LABELS.get(match[1].strip().casefold())
        if not field:
            continue
        value = match[2].strip().strip("|").strip()
        if field in OPTIONS:
            value = OPTIONS[field].get(value.casefold())
            if value is None:
                continue
        elif field == "hopper":
            number = re.fullmatch(
                r"(\d{1,5})(?:\s+(?:fuel|balls|game pieces))?", value, re.I
            )
            if not number:
                continue
            value = int(number[1])
        elif field == "drivetrain":
            if not re.fullmatch(
                r"(?:swerve|tank|mecanum)(?: with [A-Za-z0-9 -]{1,100})?", value, re.I
            ):
                continue
        else:
            # No free-text climb inference: only a labelled, explicit level.
            if not re.fullmatch(
                r"(?:L[123]|Level [123]|No climb|Unknown)", value, re.I
            ):
                continue
        item = {"field": field, "value": value, "excerpt": line.strip()[:500]}
        if item not in found:
            found.append(item)
    return found[:40]


def stage_research(queue, root, team, year, url, observed_at, scout, reader=None):
    identity(team, year, None)
    source_url(url)
    text = (reader or fetch_text)(url)
    findings = extract_findings(text)
    snapshot = {
        "team": team,
        "year": year,
        "url": url,
        "retrievedAt": datetime.now(timezone.utc).isoformat(),
        "text": text,
        "findings": findings,
    }
    safe_content(snapshot)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    fingerprint = hashlib.sha256(
        json.dumps(
            {"team": team, "year": year, "url": url, "text": text}, sort_keys=True
        ).encode()
    ).hexdigest()
    path = root / (fingerprint + ".json")
    if path.is_symlink():
        raise ValueError("Invalid research snapshot path.")
    path.write_text(json.dumps(snapshot, indent=2))
    path.chmod(0o600)
    if not findings:
        return {"added": 0, "duplicates": 0, "invalid": 0, "findings": 0}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["team", "season", "field", "value", "source", "observed_at", "scout"]
    )
    for item in findings:
        writer.writerow(
            [
                team,
                year,
                item["field"],
                item["value"],
                "Published source: " + url + "\nSupporting text: " + item["excerpt"],
                observed_at,
                scout,
            ]
        )
    result = queue.stage_csv(
        out.getvalue(),
        {
            key: key
            for key in (
                "team",
                "season",
                "field",
                "value",
                "source",
                "observed_at",
                "scout",
            )
        },
    )
    return {key: result[key] for key in ("added", "duplicates", "invalid")} | {
        "findings": len(findings)
    }
