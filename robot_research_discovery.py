"""Discover public technical evidence from a team's actual TBA robot-profile links.

No speculative routes or model calls. The 4414 binder adapter follows the source
chain verified on 2026-10-30: TBA -> Chief Delphi topic 519602 -> 2026.team4414.com.
Published JavaScript is parsed for string literals only, never executed.
"""

import ast
from datetime import datetime, timezone, date
import hashlib
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, urljoin
import uuid
import requests
from hardware_store import identity, validate_claim
from hardware_research import VisibleText, extract_findings, source_url


class Links(HTMLParser):
    def __init__(self, section=None):
        super().__init__()
        self.section = section
        self.active = section is None
        self.links = []
        self.scripts = []
        self.ld = []
        self.in_ld = False
        self.ld_text = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.section and tag == "h2":
            self.active = attrs.get("id") == self.section
        if tag == "a" and self.active and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag == "script":
            if attrs.get("src"):
                self.scripts.append(attrs["src"])
            self.in_ld = attrs.get("type") == "application/ld+json"
            self.ld_text = ""

    def handle_data(self, data):
        if self.in_ld:
            self.ld_text += data

    def handle_endtag(self, tag):
        if tag == "script" and self.in_ld:
            try:
                self.ld.append(json.loads(self.ld_text))
            except ValueError:
                pass
            self.in_ld = False


def get_public(url, limit=2_000_000, _redirected=False):
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or p.username
        or p.password
        or p.query
        or p.fragment
        or p.port
    ):
        raise ValueError("Invalid public source.")
    if p.hostname not in (
        "www.thebluealliance.com",
        "www.chiefdelphi.com",
        "2026.team4414.com",
    ):
        raise ValueError("Unsupported source host.")
    with requests.get(
        url, timeout=(5, 20), allow_redirects=False, stream=True
    ) as response:
        if (
            response.status_code in (301, 302)
            and p.hostname == "www.chiefdelphi.com"
            and not _redirected
        ):
            target = urljoin(url, response.headers.get("Location", ""))
            source_url(target)
            if (
                urlsplit(target).hostname != p.hostname
                or urlsplit(target).path.rstrip("/").split("/")[-1]
                != p.path.rstrip("/").split("/")[-1]
            ):
                raise ValueError("Unexpected source redirect.")
            return get_public(target, limit, True)
        if response.status_code != 200:
            raise ValueError("Public source unavailable.")
        kind = response.headers.get("Content-Type", "")
        if not any(
            value in kind for value in ("text/html", "javascript", "text/plain")
        ):
            raise ValueError("Unsupported public source format.")
        chunks = []
        size = 0
        for chunk in response.iter_content(65536):
            size += len(chunk)
            if size > limit:
                raise ValueError("Public source too large.")
            chunks.append(chunk)
    return b"".join(chunks).decode("utf-8")


def literal_text(javascript):
    rows = []
    for match in re.finditer(
        r"""children:("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')""", javascript
    ):
        try:
            value = (
                json.loads(match[1])
                if match[1].startswith('"')
                else ast.literal_eval(match[1])
            )
        except (ValueError, SyntaxError):
            continue
        if isinstance(value, str):
            rows.append(value)
    return rows


def binder_findings(rows):
    """Small proven adapter: no hopper/climb/intake capability is inferred."""
    result = []
    if "Shooter." in rows:
        result.append({"field": "mechanism", "value": "shooter", "excerpt": "Shooter."})
    if "Turret." in rows:
        result.append({"field": "aiming", "value": "turreted", "excerpt": "Turret."})
    quote = next(
        (row for row in rows if re.search(r"\bswerve gearing\b", row, re.I)), None
    )
    if quote:
        result.append(
            {"field": "drivetrain", "value": "Swerve", "excerpt": quote[:500]}
        )
    return result


class RobotResearch:
    def __init__(self, store, root, reader=None):
        self.store = store
        self.root = Path(root)
        self.reader = reader or get_public

    def cached(self, team, year):
        identity(team, year, None)
        path = self.root / f"{team}-{year}.json"
        try:
            if path.is_symlink() or path.stat().st_size > 100000:
                return None
            data = json.loads(path.read_text())
            return (
                data if data.get("team") == team and data.get("year") == year else None
            )
        except (OSError, ValueError, AttributeError):
            return None

    def discover(self, team, year):
        identity(team, year, None)
        tba = f"https://www.thebluealliance.com/team/{team}/{year}"
        tba_html = self.reader(tba)
        parser = Links("robot-profile")
        parser.feed(tba_html)
        result = {
            "team": team,
            "year": year,
            "source": tba,
            "checkedAt": datetime.now(timezone.utc).isoformat(),
            "sources": [],
            "added": 0,
            "errors": [],
        }
        topics = []
        for link in parser.links:
            try:
                valid = source_url(urljoin(tba, link))
                if (
                    urlsplit(valid).hostname == "www.chiefdelphi.com"
                    and valid not in topics
                ):
                    topics.append(valid)
            except ValueError:
                continue
        for topic in topics[:3]:
            try:
                html = self.reader(topic)
                post = Links()
                post.feed(html)
                entity = next(
                    (
                        obj.get("mainEntity", {})
                        for obj in post.ld
                        if isinstance(obj, dict)
                        and isinstance(obj.get("mainEntity"), dict)
                    ),
                    {},
                )
                title = entity.get("name", "")
                if not re.search(r"\b" + str(team) + r"\b", title) or not re.search(
                    r"\b" + str(year) + r"\b", title
                ):
                    continue
                published = str(entity.get("datePublished", ""))[:10]
                try:
                    date.fromisoformat(published)
                except ValueError:
                    published = None
                raw = entity.get("text", "")
                visible = VisibleText()
                visible.feed(raw)
                findings = extract_findings("".join(visible.parts))
                source = topic
                links = Links()
                links.feed(raw)
                # This domain was explicitly linked by the team's own tech post.
                if (team, year) == (
                    4414,
                    2026,
                ) and "https://2026.team4414.com" in links.links:
                    source = "https://2026.team4414.com"
                    binder = self.reader(source)
                    assets = Links()
                    assets.feed(binder)
                    asset = next(
                        (
                            src
                            for src in assets.scripts
                            if re.fullmatch(r"/assets/main-[A-Za-z0-9_-]+\.js", src)
                        ),
                        None,
                    )
                    if asset:
                        rows = literal_text(self.reader(source + asset))
                        findings = binder_findings(rows)
                record = {
                    "title": title,
                    "url": source,
                    "via": topic,
                    "published": published,
                    "findings": findings,
                }
                result["sources"].append(record)
                if published:
                    result["added"] += self._apply(team, year, tba, record)
            except (ValueError, OSError, requests.RequestException, UnicodeError):
                result["errors"].append("A linked technical source could not be read.")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.root / f"{team}-{year}.json"
        temp = path.with_suffix(".tmp")
        if path.is_symlink() or temp.is_symlink():
            raise ValueError("Invalid research cache.")
        temp.write_text(json.dumps(result, indent=2))
        temp.chmod(0o600)
        temp.replace(path)
        return result

    def _apply(self, team, year, tba, record):
        self.store._initialize()
        added = 0
        with self.store._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS hardware_source_imports (fingerprint TEXT PRIMARY KEY,claim_id TEXT NOT NULL REFERENCES claims(claim_id))"
            )
            db.execute("BEGIN IMMEDIATE")
            for fact in record["findings"]:
                source = (
                    "Published source: "
                    + record["url"]
                    + "\nSupporting text: "
                    + fact["excerpt"]
                    + "\nSource post: "
                    + record["via"]
                    + "\nPost publication date: "
                    + record["published"]
                    + "\nListed by: "
                    + tba
                )
                validate_claim(
                    team,
                    year,
                    None,
                    fact["field"],
                    fact["value"],
                    "unverified",
                    source,
                    record["published"],
                    "Published technical source",
                )
                digest = hashlib.sha256(
                    json.dumps(
                        {
                            "team": team,
                            "year": year,
                            "source": record["url"],
                            "fact": fact,
                        },
                        sort_keys=True,
                    ).encode()
                ).hexdigest()
                if db.execute(
                    "SELECT 1 FROM hardware_source_imports WHERE fingerprint=?",
                    (digest,),
                ).fetchone():
                    continue
                claim = uuid.uuid4().hex
                now = datetime.now(timezone.utc).isoformat()
                db.execute(
                    "INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        claim,
                        team,
                        year,
                        None,
                        fact["field"],
                        json.dumps(fact["value"]),
                        "unverified",
                        source,
                        record["published"],
                        now,
                        "Published technical source",
                        None,
                    ),
                )
                db.execute(
                    "INSERT INTO hardware_source_imports VALUES (?,?)", (digest, claim)
                )
                added += 1
        return added
