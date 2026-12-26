"""Private, read-only Google Sheets polling into the existing unverified review queue.

No public CSV publishing, browser credentials, Forms writes, or automatic approval.
"""

import csv
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import quote, urlsplit
import requests
from scout_review import MAPPING_FIELDS, safe_content
from hardware_store import FIELDS

SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"


def safe_credential_path(path, secret_root=Path("/etc/secrets")):
    """Allow Render's secret mount links only when they stay inside that mount."""
    if not path.is_symlink():
        return True
    try:
        root = secret_root.resolve(strict=True)
        return path.parent.resolve(strict=True) == root and path.resolve(
            strict=True
        ).is_relative_to(root)
    except (OSError, RuntimeError):
        return False


def sheet_id(url):
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or p.hostname != "docs.google.com"
        or p.username
        or p.password
        or p.port
    ):
        raise ValueError("Use the response Google Sheet URL.")
    match = re.fullmatch(r"/spreadsheets/d/([A-Za-z0-9_-]{10,200})(?:/edit)?/?", p.path)
    if not match:
        raise ValueError("Use the response Sheet URL, not the Google Form URL.")
    return match[1]


def read_sheet(identifier, tab):
    """One bounded GET using the user-authorized IUSD account; read-only scope."""
    configured = os.getenv("RONIN_SHEETS_CREDENTIAL_FILE", "").strip()
    credentials_path = (
        Path(configured)
        if configured
        else Path(__file__).resolve().parent
        / "local_data/hardware/google_sheets_token.json"
    )
    if not credentials_path.is_absolute():
        raise ValueError("Google Sheets credential path must be absolute.")
    if not credentials_path.is_file():
        raise ValueError(
            "Sign in with the account that can read the Sheet using connect_google_sheets.py first."
        )
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request

        if (
            not safe_credential_path(credentials_path)
            or credentials_path.stat().st_size > 20000
        ):
            raise ValueError()
        info = json.loads(credentials_path.read_text())
        if info.get("token_uri") != "https://oauth2.googleapis.com/token" or set(
            info.get("scopes", [])
        ) != {SCOPE}:
            raise ValueError()
        credentials = Credentials.from_authorized_user_info(info, scopes=[SCOPE])
        if not credentials.valid:
            credentials.refresh(Request())
        # Header is never returned, logged or included in exceptions.
        a1 = "'" + tab.replace("'", "''") + "'!A1:CV502"
        url = (
            "https://sheets.googleapis.com/v4/spreadsheets/"
            + identifier
            + "/values/"
            + quote(a1, safe="")
        )
        response = requests.get(
            url,
            headers={"Authorization": "Bearer " + credentials.token},
            params={"majorDimension": "ROWS", "valueRenderOption": "FORMATTED_VALUE"},
            timeout=(5, 20),
            allow_redirects=False,
        )
        if response.status_code in (401, 403):
            raise ValueError(
                "Google Sheet access denied. Check read-only sharing and local credentials."
            )
        if response.status_code != 200:
            raise ValueError(
                "Could not read the response Sheet. Check its URL and tab name."
            )
        if len(response.content) > 512_000:
            raise ValueError("Response Sheet is too large for this import.")
        values = response.json().get("values", [])
        return values
    except ImportError:
        raise ValueError(
            "Install the updated requirements to enable Google Sheets sync."
        ) from None
    except ValueError as error:
        # Only deliberately authored errors escape; remote/credential parser details do not.
        if str(error).startswith(
            (
                "Google Sheet access denied.",
                "Could not read the response Sheet.",
                "Response Sheet is too large",
            )
        ):
            raise
        raise ValueError(
            "Google Sheets access could not be initialized. Check the private local credential file."
        ) from None
    except Exception:
        raise ValueError(
            "Google Sheets could not be reached. Existing observations were kept."
        ) from None


def values_csv(values):
    if not isinstance(values, list) or not values:
        raise ValueError("The response Sheet has no header row.")
    if len(values) > 501:
        raise ValueError(
            "More than 500 responses: split the import before syncing. No rows were silently dropped."
        )
    if any(
        not isinstance(row, list)
        or len(row) > 100
        or any(not isinstance(cell, (str, int, float, bool)) for cell in row)
        for row in values
    ):
        raise ValueError("Unexpected response Sheet format.")
    headers = [str(cell) for cell in values[0]]
    if not headers or len(set(headers)) != len(headers) or any(not h for h in headers):
        raise ValueError("The response Sheet needs unique nonempty headers.")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(headers)
    for row in values[1:]:
        if len(row) > len(headers):
            raise ValueError("A response has more columns than the header.")
        if not any(str(cell).strip() for cell in row):
            continue
        writer.writerow([str(cell) for cell in row] + [""] * (len(headers) - len(row)))
    text = out.getvalue()
    safe_content(text)
    if len(text.encode()) > 128000:
        raise ValueError("Response import exceeds 128 KB. Split the import.")
    return text, headers


class PitSheetSync:
    def __init__(self, root, queue, reader=None):
        self.root = Path(root)
        self.queue = queue
        self.reader = reader or read_sheet
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None

    def _write(self, name, data):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.root / name
        temp = path.with_suffix(".tmp")
        if path.is_symlink() or temp.is_symlink():
            raise ValueError("Invalid sync configuration path.")
        temp.write_text(json.dumps(data, indent=2))
        temp.chmod(0o600)
        temp.replace(path)

    def config(self):
        try:
            path = self.root / "sheet_sync.json"
            if path.is_symlink() or path.stat().st_size > 20000:
                return None
            data = json.loads(path.read_text())
            self.validate(data)
            return data
        except (ValueError, TypeError, OSError, KeyError):
            return None

    def validate(self, data):
        if not isinstance(data, dict):
            raise ValueError("Invalid sync settings.")
        sheet_id(data["sheetUrl"])
        if (
            not isinstance(data["tab"], str)
            or not data["tab"].strip()
            or len(data["tab"]) > 100
        ):
            raise ValueError("Enter the response tab name.")
        mapping = data["mapping"]
        defaults = data["defaults"]
        if (
            not isinstance(mapping, dict)
            or not set(mapping) <= set(MAPPING_FIELDS) | set(FIELDS)
            or not mapping.get("team")
            or not any(f in mapping for f in FIELDS)
        ):
            raise ValueError("Map the team number and at least one hardware column.")
        if any(
            not isinstance(v, str) or not v.strip() or len(v) > 200
            for v in mapping.values()
        ):
            raise ValueError("Invalid column mapping.")
        if not isinstance(defaults, dict) or not set(defaults) <= set(MAPPING_FIELDS):
            raise ValueError("Invalid defaults.")
        if not mapping.get("season") and not defaults.get("season"):
            raise ValueError("Map the year or supply a year default.")
        if not mapping.get("observed_at") and not defaults.get("observed_at"):
            raise ValueError(
                "Map an observation date or supply a date you have confirmed. Submission time is not an observation date."
            )
        if type(data.get("enabled")) is not bool:
            raise ValueError("Invalid automatic sync setting.")
        if data["enabled"] and not mapping.get("observed_at"):
            raise ValueError(
                "Automatic sync requires an observation-date column; a fixed date default would misdate future submissions."
            )
        safe_content(data)

    def save(self, url, tab, mapping, defaults, enabled):
        data = {
            "sheetUrl": url,
            "tab": tab.strip(),
            "mapping": mapping,
            "defaults": defaults,
            "enabled": enabled,
        }
        self.validate(data)
        self._write("sheet_sync.json", data)

    def status(self):
        try:
            path = self.root / "sheet_sync_status.json"
            if path.is_symlink() or path.stat().st_size > 20000:
                return {}
            result = json.loads(path.read_text())
            return result if isinstance(result, dict) else {}
        except (OSError, ValueError):
            return {}

    def preview(self, url, tab):
        text, headers = values_csv(self.reader(sheet_id(url), tab))
        return {"text": text, "headers": headers}

    def sync_responses(self, url, tab, season, event_key):
        """Import complete source rows; never turn team statements into verified facts."""
        if not self.lock.acquire(blocking=False):
            return {"state": "busy"}
        try:
            from pit_response_store import PitResponseStore

            identifier = sheet_id(url)
            if not isinstance(tab, str) or not tab.strip() or len(tab) > 100:
                raise ValueError("Invalid sheet tab.")
            values = self.reader(identifier, tab.strip())
            values_csv(
                values
            )  # Apply the same size and shape limits as the review importer.
            result = PitResponseStore(self.queue.hardware).import_rows(
                values, identifier, season, event_key
            )
            status = {
                "state": "partial" if result["invalidRows"] else "ok",
                "checkedAt": datetime.now(timezone.utc).isoformat(),
                **result,
            }
        except Exception:
            status = {
                "state": "error",
                "message": "Could not import responses. Check Google access, event, and team numbers. Existing data was preserved.",
                "checkedAt": datetime.now(timezone.utc).isoformat(),
            }
        try:
            self._write("pit_response_sync_status.json", status)
            return status
        finally:
            self.lock.release()

    def response_status(self):
        try:
            path = self.root / "pit_response_sync_status.json"
            if path.is_symlink() or path.stat().st_size > 20000:
                return {}
            data = json.loads(path.read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def response_config(self):
        try:
            path = self.root / "pit_response_sync.json"
            if path.is_symlink() or path.stat().st_size > 20000:
                return None
            data = json.loads(path.read_text())
            sheet_id(data["url"])
            from hardware_store import identity

            identity(1, data["season"], data["event"])
            if (
                not data["event"]
                or not isinstance(data["tab"], str)
                or not data["tab"].strip()
                or len(data["tab"]) > 100
            ):
                return None
            return data
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def save_response_config(self, url, tab, season, event):
        from hardware_store import identity

        sheet_id(url)
        identity(1, season, event)
        if not event or not isinstance(tab, str) or not tab.strip() or len(tab) > 100:
            raise ValueError("Invalid sync settings.")
        self._write(
            "pit_response_sync.json",
            {"url": url, "tab": tab.strip(), "season": season, "event": event},
        )

    def sync(self):
        if not self.lock.acquire(blocking=False):
            return {"state": "busy"}
        try:
            config = self.config()
            if not config:
                raise ValueError("Connect a response Sheet first.")
            draft = self.preview(config["sheetUrl"], config["tab"])
            defaults = dict(config["defaults"])
            defaults.setdefault(
                "source",
                "Ronin pit form response: https://docs.google.com/spreadsheets/d/"
                + sheet_id(config["sheetUrl"])
                + "/edit",
            )
            if draft["text"].count("\n") <= 1:
                result = {"added": 0, "duplicates": 0, "invalid": 0}
            else:
                result = self.queue.stage_csv(
                    draft["text"], config["mapping"], defaults
                )
            status = {
                "state": "partial" if result["invalid"] else "ok",
                "checkedAt": datetime.now(timezone.utc).isoformat(),
                "added": result["added"],
                "duplicates": result["duplicates"],
                "invalid": result["invalid"],
            }
        except Exception:
            # Do not persist responses, credential contents, or raw network errors here.
            status = {
                "state": "error",
                "message": "Sync failed. Check Sheet access, column mappings and observation dates. Existing records are preserved.",
                "checkedAt": datetime.now(timezone.utc).isoformat(),
            }
        try:
            self._write("sheet_sync_status.json", status)
            return status
        finally:
            self.lock.release()

    def start(self):
        if self.thread:
            return

        def loop():
            next_response_check = 0
            while not self.stop_event.is_set():
                config = self.config()
                if config and config["enabled"]:
                    try:
                        self.sync()
                    except Exception:
                        pass  # A local disk failure must not crash strategy generation.
                response_config = self.response_config()
                if response_config and time.monotonic() >= next_response_check:
                    next_response_check = time.monotonic() + 300
                    try:
                        self.sync_responses(
                            response_config["url"],
                            response_config["tab"],
                            response_config["season"],
                            response_config["event"],
                        )
                    except Exception:
                        pass
                self.stop_event.wait(60)

        self.thread = threading.Thread(
            target=loop, daemon=True, name="pit-sheet-readonly"
        )
        self.thread.start()

    def stop(self):
        self.stop_event.set()
