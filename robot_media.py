"""Read-only public TBA media discovery. Never creates hardware claims or uses keys.

The public year-specific team page and its Photos & Videos section were inspected.
Only that section is parsed; match videos, sponsor logos and social avatars are excluded.
"""

from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import requests
from hardware_store import identity


def photo_url(value):
    if not isinstance(value, str):
        return None
    p = urlsplit(value)
    if (
        p.scheme == "https"
        and p.hostname == "i.imgur.com"
        and not p.username
        and not p.password
        and not p.query
        and not p.fragment
        and re.fullmatch(r"/[A-Za-z0-9]+\.(?:jpg|jpeg|png|webp)", p.path)
    ):
        return value
    return None


def youtube_id(value):
    if not isinstance(value, str):
        return None
    p = urlsplit(value)
    if (
        p.scheme == "https"
        and p.hostname in ("www.youtube.com", "www.youtube-nocookie.com")
        and not p.username
        and not p.password
    ):
        match = re.fullmatch(r"/embed/([A-Za-z0-9_-]{11})", p.path)
        if match:
            return match[1]
    return None


class MediaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.found = False
        self.items = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "h2":
            self.inside = attrs.get("id") == "media"
            self.found = self.found or self.inside
        if not self.inside:
            return
        if tag == "a" and "gallery" in attrs.get("class", "").split():
            url = photo_url(attrs.get("href"))
            if url:
                self.items.append({"kind": "image", "url": url})
        if tag == "iframe":
            video = youtube_id(attrs.get("src"))
            if video:
                self.items.append({"kind": "youtube", "videoId": video})


def parse_media(html):
    parser = MediaParser()
    parser.feed(html)
    if not parser.found:
        raise ValueError("Public media section unavailable.")
    unique = []
    for item in parser.items:
        if item not in unique:
            unique.append(item)
    return unique[:24]


class RobotMedia:
    def __init__(self, root):
        self.root = Path(root)

    def path(self, team, year):
        identity(team, year, None)
        return self.root / f"{team}-{year}.json"

    def read(self, team, year):
        path = self.path(team, year)
        try:
            if path.is_symlink() or path.stat().st_size > 100_000:
                return None
            data = json.loads(path.read_text())
            if (
                data.get("team") != team
                or data.get("year") != year
                or not isinstance(data.get("items"), list)
            ):
                return None
            clean = []
            for item in data["items"][:24]:
                if not isinstance(item, dict):
                    continue
                if item.get("kind") == "image" and photo_url(item.get("url")):
                    clean.append({"kind": "image", "url": item["url"]})
                elif item.get("kind") == "youtube" and re.fullmatch(
                    r"[A-Za-z0-9_-]{11}", str(item.get("videoId", ""))
                ):
                    clean.append({"kind": "youtube", "videoId": item["videoId"]})
            return {
                "team": team,
                "year": year,
                "items": clean,
                "retrievedAt": str(data.get("retrievedAt", ""))[:60],
            }
        except (OSError, ValueError, TypeError, AttributeError):
            return None

    def load(self, team, year):
        path = self.path(team, year)
        # A fixed public source, not an arbitrary URL fetch/proxy. No session or auth.
        url = f"https://www.thebluealliance.com/team/{team}/{year}"
        with requests.get(
            url, timeout=(5, 20), allow_redirects=False, stream=True
        ) as response:
            if response.status_code != 200:
                raise ValueError("Public team page unavailable.")
            if "text/html" not in response.headers.get("Content-Type", ""):
                raise ValueError("Unexpected public page format.")
            chunks = []
            size = 0
            for chunk in response.iter_content(65536):
                size += len(chunk)
                if size > 2_000_000:
                    raise ValueError("Public page is too large.")
                chunks.append(chunk)
        items = parse_media(b"".join(chunks).decode("utf-8"))
        data = {
            "team": team,
            "year": year,
            "items": items,
            "retrievedAt": datetime.now(timezone.utc).isoformat(),
        }
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_symlink():
            raise ValueError("Invalid media cache.")
        temporary = path.with_suffix(".tmp")
        if temporary.is_symlink():
            raise ValueError("Invalid media cache.")
        temporary.write_text(json.dumps(data, indent=2))
        temporary.chmod(0o600)
        temporary.replace(path)
        return data
