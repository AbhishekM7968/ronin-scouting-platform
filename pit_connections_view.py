"""Lead-only navigation surface for private Sheet sync and source review setup."""

from html import escape
import json
from hardware_store import FIELDS
from scout_review import MAPPING_FIELDS


def e(value):
    return escape(str(value), quote=True)


def render_connections(app):
    sync = app.pit_sync
    config = sync.config() or {}
    draft = getattr(app, "sheet_draft", None)
    pending = {}
    try:
        path = sync.root / "sheet_pending.json"
        if not path.is_symlink() and path.stat().st_size < 10000:
            pending = json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    status = sync.status()
    out = '<section class="scout-admin"><h1>Pit data connection</h1><p>Google Form answers arrive as unverified observations. A lead checks the source before confirming hardware facts.</p>'
    if status.get("state") == "error":
        out += '<p role="alert">' + e(status.get("message", "Sync failed.")) + "</p>"
    if status.get("state") in ("ok", "partial"):
        out += (
            '<p role="status">Last check: '
            + e(status.get("checkedAt", "")[:19].replace("T", " "))
            + " UTC · "
            + str(status.get("added", 0))
            + " added · "
            + str(status.get("invalid", 0))
            + " need correction</p>"
        )
    if config:
        out += (
            "<p><strong>"
            + (
                "Automatic checks every minute while the app is running."
                if config["enabled"]
                else "Automatic checks paused."
            )
            + "</strong></p>"
        )
        out += app.form(
            "sheet-sync-now", '<button type="submit">Check for new responses</button>'
        )
    url = (draft or config or pending).get("sheetUrl", "")
    tab = (draft or config or pending).get("tab", "")
    from pathlib import Path
    import os

    configured = os.getenv("RONIN_SHEETS_CREDENTIAL_FILE", "").strip()
    credential_path = (
        Path(configured)
        if configured
        else Path(__file__).resolve().parent
        / "local_data/hardware/google_sheets_token.json"
    )
    from pit_sheet_sync import safe_credential_path

    signed_in = (
        credential_path.is_absolute()
        and safe_credential_path(credential_path)
        and credential_path.is_file()
    )
    if not signed_in:
        out += '<p class="connection-next-step"><strong>Google Sheets is not connected.</strong> Configure the response sheet and authorize read-only access before importing answers.</p>'
    response_status = sync.response_status()
    if sync.response_config():
        out += "<p>Automatic checks run every five minutes while the website is running.</p>"
    else:
        out += "<p>Sync once to enable automatic checks for this event every five minutes while the website is running.</p>"
    out += "<section><h2>Import pit reports into profiles</h2><p>Each response remains separate and is labeled as team-reported. Existing records are not overwritten.</p>"
    if response_status:
        out += (
            '<p role="status">Last check: '
            + e(response_status.get("checkedAt", ""))
            + " · "
            + e(response_status.get("state", "unknown"))
        )
        if "received" in response_status:
            out += (
                " · "
                + e(response_status["received"])
                + " responses · "
                + e(response_status.get("added", 0))
                + " new · "
                + e(response_status.get("duplicates", 0))
                + " already imported · "
                + e(len(response_status.get("invalidRows", [])))
                + " need correction"
            )
        out += "</p>"
    sync_form = (
        '<label>Response Google Sheet URL<input type="url" name="sheet_url" required value="'
        + e(url)
        + '"></label><label>Response tab name<input name="sheet_tab" required value="'
        + e(tab)
        + '"></label><label>Season<input type="number" name="season" min="1990" max="2200" required></label><label>Event key<input name="event" required maxlength="100" placeholder="For example, 2026cabl"></label><button type="submit">Sync pit responses</button>'
    )
    out += app.form("sheet-sync-responses", sync_form) + "</section>"
    out += app.form(
        "sheet-preview",
        '<label>Response Google Sheet URL<input type="url" name="sheet_url" required value="'
        + e(url)
        + '"></label><label>Response tab name<input name="sheet_tab" required value="'
        + e(tab)
        + '"></label><button type="submit">Read response columns</button>',
    )
    out += '<details class="scout-steps"><summary>Set up private Google access</summary><p>Use a Google Cloud project with Sheets API enabled and a Desktop OAuth client. For an IUSD account, the school may need to approve the app. Keep that client JSON under ignored local_data/, set GOOGLE_OAUTH_CLIENT_FILE in .env to its path, then run .venv/bin/python connect_google_sheets.py. Sign in with the Gmail or IUSD account that can read this Sheet. Do not make the Sheet public or bypass school policy.</p><p>This app requests read-only Sheets access. Your Google login in Chrome does not automatically authorize the local Python app. No service account is used. Sharing remains restricted to the accounts you selected.</p></details>'
    mapping_draft = draft or (
        pending if pending.get("headers") and not config else None
    )
    if mapping_draft:
        headers = mapping_draft["headers"]
        current = config.get("mapping", pending.get("mapping", {}))
        form = (
            '<input type="hidden" name="sheet_url" value="'
            + e(mapping_draft["sheetUrl"])
            + '"><input type="hidden" name="sheet_tab" value="'
            + e(mapping_draft["tab"])
            + '"><h2>Map response columns</h2><div class="mapping-grid">'
        )
        for key, label in [
            ("team", "Team number"),
            ("season", "Year"),
            ("event", "Event key"),
            ("observed_at", "Observation date"),
            ("source", "Source description"),
            ("scout", "Scout"),
        ] + [(key, spec["label"]) for key, spec in FIELDS.items()]:
            selected = current.get(key, "")
            form += (
                "<label>"
                + e(label)
                + '<select name="map_'
                + key
                + '"><option value="">Not mapped / use default</option>'
            )
            form += (
                "".join(
                    '<option value="'
                    + e(h)
                    + '"'
                    + (" selected" if selected == h else "")
                    + ">"
                    + e(h)
                    + "</option>"
                    for h in headers
                )
                + "</select></label>"
            )
        defaults = config.get("defaults", pending.get("defaults", {}))
        form += (
            '</div><h2>Defaults</h2><div class="mapping-grid"><label>Year<input type="number" name="default_season" value="'
            + e(defaults.get("season", "2026"))
            + '"></label><label>Event key (optional)<input name="default_event" value="'
            + e(defaults.get("event", ""))
            + '"></label><label>Confirmed observation date (only if not mapped)<input type="date" name="default_observed_at" value="'
            + e(defaults.get("observed_at", ""))
            + '"></label></div><p>Automatic checks require an observation-date column. A fixed date default is only for a manually checked batch. Do not treat submission time as observation time. Unsupported answers are flagged, never guessed.</p><label class="review-confirm"><input type="checkbox" name="sheet_enabled" value="yes"'
            + (" checked" if config.get("enabled") else "")
            + '> Check for new responses automatically every minute while the app runs.</label><button type="submit"'
            + (" disabled" if not draft else "")
            + ">Save connection and mappings</button>"
        )
        if not draft:
            form += "<p>These columns were verified from the shared Sheet. After Google sign-in, select Read response columns to refresh them before saving.</p>"
        out += app.form("sheet-save", form)
    out += '<a class="history-button" href="/?view=review">View imported reports</a></section>'
    return out


def profile_pending(app, team, year):
    queue = getattr(app, "review_queue", None)
    if queue is None:
        return ""
    items = [
        r
        for r in queue.list_items()
        if r["teamNumber"] == int(team)
        and r["season"] == int(year)
        and r["state"] in ("unverified", "clarification")
    ]
    if not items:
        return ""
    out = '<section class="hardware-pending"><h2>Findings awaiting review</h2><p>Source-backed suggestions and pit answers; not confirmed hardware.</p>'
    for item in items[:50]:
        out += (
            "<article><h3>"
            + e(FIELDS[item["field"]]["label"])
            + ": "
            + e(item["value"] if item["value"] is not None else "Unknown")
            + "</h3><p>"
            + e(item["source"])
            + "</p></article>"
        )
    return (
        out
        + '<a class="history-button" href="/?view=review">Review findings</a></section>'
    )


def research_controls(app, team, year):
    form = (
        '<input type="hidden" name="team" value="'
        + e(team)
        + '"><input type="hidden" name="season" value="'
        + e(year)
        + '"><label>Published technical source URL<input type="url" name="research_url" required placeholder="Chief Delphi topic or raw GitHub .md/.txt document"></label><label>Source observation / publication date<input type="date" name="research_date" required></label><label>Researcher<input name="researcher" maxlength="160" required></label><label class="research-confirm"><input type="checkbox" name="research_confirm" value="yes" required> I checked that this source describes Team '
        + e(team)
        + "’s "
        + e(year)
        + ' robot.</label><button type="submit">Read source and propose findings</button>'
    )
    return (
        '<details class="hardware-research-connect"><summary>Read hardware details from a source</summary><p>Finds explicit labelled specifications such as “Drivetrain: Swerve” or “Scoring mechanism: Shooter.” Suggestions require review. It does not analyze images, transcribe videos or interpret narrative claims.</p>'
        + app.form("hardware-research-load", form)
        + "</details>"
    )
