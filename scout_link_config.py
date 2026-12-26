"""Validated local Scout Hub destinations; no discovery, credentials or requests.

A Lovat destination is usable only when the caller supplies an explicitly verified
allowlist. Google prefill identifiers are deliberately unsupported until verified.
This configuration is not authentication or permission enforcement.
"""

import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from data_safety import ensure_no_credentials, DataSafetyError


class ScoutLinkError(ValueError):
    """Safe error with no supplied URL or credential text."""


def _parts(value):
    if (
        not isinstance(value, str)
        or len(value) > 2048
        or any(ord(c) < 33 for c in value)
    ):
        raise ScoutLinkError("Use a published HTTPS responder link.")
    try:
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.port
        ):
            raise ValueError()
        ensure_no_credentials(value)
        return parts
    except (ValueError, DataSafetyError):
        raise ScoutLinkError(
            "Use a published HTTPS link without credentials."
        ) from None


def google_form_url(value):
    """Allow responder links only; never invent or retain prefill query fields."""
    if value in (None, ""):
        return None
    value = value.strip() if isinstance(value, str) else value
    parts = _parts(value)
    if parts.fragment:
        raise ScoutLinkError(
            "Use the published form link without a fragment or prefill fields."
        )
    if parts.hostname == "docs.google.com":
        valid = re.fullmatch(
            r"/forms/d/(?:e/)?[A-Za-z0-9_-]{1,200}/viewform", parts.path
        )
    elif parts.hostname == "forms.gle":
        valid = re.fullmatch(r"/[A-Za-z0-9_-]{1,200}/?", parts.path)
    else:
        valid = False
    if not valid:
        raise ScoutLinkError(
            "Use a Google Forms responder link, not an edit or management link."
        )
    try:
        query = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise ScoutLinkError(
            "Remove unverified query or prefill fields from the form link."
        ) from None
    if query and query not in ([("usp", "sf_link")], [("usp", "header")]):
        raise ScoutLinkError(
            "Remove unverified query or prefill fields from the form link."
        )
    return urlunsplit(("https", parts.hostname, parts.path, "", ""))


def _verified_lovat_url(value, allowed):
    if value in (None, ""):
        return None
    value = value.strip() if isinstance(value, str) else value
    parts = _parts(value)
    if parts.query:
        raise ScoutLinkError(
            "Lovat links must not contain authentication or unverified query fields."
        )
    canonical = urlunsplit(
        ("https", parts.hostname, parts.path or "/", parts.query, parts.fragment)
    )
    if canonical not in allowed:
        raise ScoutLinkError(
            "Use a Lovat destination already verified for this project."
        )
    return canonical


class ScoutLinks:
    """Read/save local URLs atomically; an absent file makes no network request."""

    def __init__(self, path, default_lovat_url=None, allowed_lovat_urls=()):
        self.path = Path(path) if path else None
        self.allowed = tuple(allowed_lovat_urls)
        self.default_lovat_url = _verified_lovat_url(default_lovat_url, self.allowed)
        self.error = None

    def _default(self):
        return {
            "pitFormUrl": None,
            "lovatUrl": self.default_lovat_url,
            "lovatVerified": self.default_lovat_url is not None,
        }

    def get(self):
        result = self._default()
        self.error = None
        if self.path is None or not self.path.exists():
            return result
        try:
            if self.path.is_symlink() or self.path.stat().st_size > 16384:
                raise ValueError()
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != 1:
                raise ValueError()
            pit = google_form_url(raw.get("pitFormUrl"))
            lovat = _verified_lovat_url(raw.get("lovatUrl"), self.allowed)
            return {
                "pitFormUrl": pit,
                "lovatUrl": lovat,
                "lovatVerified": lovat is not None,
            }
        except (OSError, ValueError, TypeError):
            self.error = "Saved scouting links could not be read. Configure the published links again."
            return result

    def save(self, pit_form_url, lovat_url):
        # Validate everything before touching the previous good configuration.
        pit = google_form_url(pit_form_url)
        lovat = _verified_lovat_url(lovat_url, self.allowed)
        data = {"version": 1, "pitFormUrl": pit, "lovatUrl": lovat}
        if self.path is None:
            raise ScoutLinkError("Local link storage is not configured.")
        if self.path.is_symlink():
            raise ScoutLinkError("Local link storage is unavailable.")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=".scout-links-",
                delete=False,
            ) as handle:
                temporary = Path(handle.name)
                json.dump(data, handle, indent=2)
            temporary.replace(self.path)
            os.chmod(self.path, 0o600)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
        self.error = None
        return {
            "pitFormUrl": pit,
            "lovatUrl": lovat,
            "lovatVerified": lovat is not None,
        }
