"""Local-only lead setup and CSV review screens; navigation is not authorization."""

import csv
from html import escape
import io
import json
from hardware_store import FIELDS


def e(value):
    return escape(str(value), quote=True)


def lead_notice(app=None):
    if app is not None and getattr(app, "lead_access", False):
        return ""
    return '<p class="scout-local-boundary">Local development only. Anyone using this local app can open these tools. Lead navigation is not authentication; real permissions are required before sharing.</p>'


def render_settings(app):
    links = app.scout_links.get()
    out = (
        '<section class="scout-admin"><h1>Scouting links</h1>'
        + lead_notice(app)
        + "<p>Add the actual Google Form responder link. No form is created or submitted here.</p>"
    )
    if app.scout_links.error:
        out += '<p role="status">' + e(app.scout_links.error) + "</p>"
    out += app.form(
        "scout-links-save",
        '<label for="pit-url">Pit scouting Google Form</label><input type="url" id="pit-url" name="pit_url" value="'
        + e(links["pitFormUrl"] or "")
        + '" placeholder="Published Google Forms responder link"><p class="help">Leave blank until the real form is ready. Edit links, credentials and unverified prefill parameters are not accepted.</p><label for="lovat-url">Lovat scouting destination</label><select name="lovat_url" id="lovat-url"><option value="https://lovat.app/collection/download"'
        + (" selected" if links["lovatUrl"] else "")
        + '>Official Lovat Collection install/start page</option><option value=""'
        + (" selected" if not links["lovatUrl"] else "")
        + '>Not configured</option></select><p class="help">Match reports are entered in the installed Lovat Collection app. This is not a browser submission link.</p><button type="submit">Save scouting links</button>',
    )
    out += '<details><summary>Suggested Google Form questions</summary><p>Team number; season; event key; observed date (YYYY-MM-DD); scout; observation source (directly observed or team-reported); scoring mechanism; shooter/aiming; intake; drivetrain; hopper capacity; climbing; limitations, changes and notes.</p><p>Allow Unknown answers. Get permission before collecting photos. Form answers stay unverified until reviewed. Export responses as CSV from Google Sheets and map the columns in Hardware review.</p><p>No team or event prefill is added until the actual form question identifiers and responder link are verified. Keep Scout Hub open in its original tab to return after submitting.</p></details><a href="/?view=review">Open hardware review</a></section>'
    return out


def csv_headers(text):
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text.encode("utf-8")) > 128000
    ):
        raise ValueError("Paste a CSV export up to 128 KB.")
    from data_safety import ensure_no_credentials

    ensure_no_credentials(text)
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    headers = reader.fieldnames
    if (
        not headers
        or len(headers) > 100
        or len(set(headers)) != len(headers)
        or any(not h for h in headers)
    ):
        raise ValueError("CSV requires unique nonempty column headers.")
    return headers


def render_review(app, state=None):
    out = (
        '<section class="scout-admin"><h1>Pit reports &amp; research</h1>'
        + lead_notice(app)
        + "<p>Review pit answers and research sources before confirming hardware facts.</p>"
    )
    out += '<a class="history-button" href="/?view=connections">Connect Google Form responses</a>'
    draft = app.import_draft
    out += (
        '<details class="review-import"'
        + (" open" if draft else "")
        + "><summary>Import a Google Sheets CSV export</summary>"
    )
    if not draft:
        out += app.form(
            "review-preview",
            '<label for="csv-text">Paste CSV</label><textarea id="csv-text" name="csv_text" rows="7" required placeholder="Paste the CSV including its header row"></textarea><p class="help">Use an exported response file, not a Google Sheets URL. This is a manual import, not live synchronization. Maximum 128 KB.</p><button type="submit">Preview columns</button>',
        )
    else:
        headers = draft["headers"]
        out += (
            "<p>"
            + str(len(headers))
            + " columns found. Map the columns explicitly; no observations are imported until you confirm.</p><details><summary>Preview submitted columns</summary><p>"
            + e(", ".join(headers))
            + "</p></details>"
        )

        def selector(key, label, aliases=()):
            chosen = next(
                (
                    h
                    for h in headers
                    if h.casefold()
                    in (key.replace("_", " "), label.casefold(), *aliases)
                ),
                None,
            )
            value = (
                "<label>"
                + e(label)
                + '<select name="map_'
                + e(key)
                + '"><option value="">Not mapped / use default</option>'
            )
            return (
                value
                + "".join(
                    '<option value="'
                    + e(h)
                    + '"'
                    + (" selected" if h == chosen else "")
                    + ">"
                    + e(h)
                    + "</option>"
                    for h in headers
                )
                + "</select></label>"
            )

        form = '<div class="mapping-grid">'
        for key, label, aliases in (
            ("team", "Team number", ("team", "team number")),
            ("season", "Season", ()),
            ("event", "Event key", ("event",)),
            ("observed_at", "Observed date", ("observed date (yyyy-mm-dd)",)),
            ("source", "Observation source", ("source",)),
            ("scout", "Scout", ("scout name",)),
        ):
            form += selector(key, label, aliases)
        form += '</div><h2>Hardware columns</h2><p>For a normal form export, map each hardware column below. Blank cells are skipped; explicit Unknown stays unknown.</p><div class="mapping-grid">'
        for field, spec in FIELDS.items():
            form += selector(field, spec["label"])
        form += (
            '</div><details><summary>Alternative: one characteristic per CSV row</summary><p>Use these two mappings instead of the hardware columns above.</p><div class="mapping-grid">'
            + selector("field", "Characteristic")
            + selector("value", "Value")
            + '</div></details><h2>Defaults for unmapped context</h2><div class="mapping-grid"><label>Season<input type="number" name="default_season" value="2026" min="1990" max="2200"></label><label>Event key<input name="default_event" value="'
            + e(app.backend.event or "")
            + '" maxlength="100"></label><label>Observation date<input type="date" name="default_observed_at"></label><label>Source description<input name="default_source" value="Google Form CSV response" maxlength="1000"></label></div><p class="help">Use an observation date supplied by the scouts. A submission timestamp is not automatically an observation date. Field names and enum values must match the hardware options; unsupported answers are flagged for correction.</p><button type="submit">Save pit reports</button>'
        )
        out += app.form("review-import", form) + app.form(
            "review-discard",
            '<button type="submit" class="secondary">Discard import preview</button>',
        )
    out += '</details><nav class="review-filters" aria-label="Review status">'
    for key, label in (
        (None, "All"),
        ("unverified", "Needs review"),
        ("clarification", "Needs clarification"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("accepted", "Earlier pit reports"),
    ):
        out += (
            '<a href="/?view=review'
            + ("&state=" + key if key else "")
            + '"'
            + (' aria-current="page"' if state == key else "")
            + ">"
            + label
            + "</a>"
        )
    out += "</nav>"
    items = app.review_queue.list_items(state)
    if not items:
        out += '<p class="scout-empty">No submissions in this view. Import a CSV export to start review.</p>'
    if len(items) > 100:
        out += (
            "<p>Showing the first 100 of "
            + str(len(items))
            + " submissions. Filter by review status.</p>"
        )
    for item in items[:100]:
        out += (
            '<article class="review-item"><header><h2>Team '
            + e(item["teamNumber"])
            + " · "
            + e(FIELDS[item["field"]]["label"])
            + "</h2><span>"
            + e(item["state"])
            + '</span></header><p class="review-value">'
            + e("Unknown" if item["value"] is None else item["value"])
            + "</p><p>"
            + e(item["season"])
            + " · "
            + e(item["eventKey"] or "Season scope")
            + " · Observed "
            + e(item["observedAt"])
            + "</p><p><strong>Source:</strong> "
            + e(item["source"])
            + "</p><p><strong>Scout:</strong> "
            + e(item["scout"] or "Not recorded")
            + "</p><details><summary>Original response</summary><pre>"
            + e(json.dumps(item["originalRow"], indent=2, ensure_ascii=False))
            + "</pre></details>"
        )
        if item["state"] in ("unverified", "clarification"):
            form = (
                '<input type="hidden" name="item" value="'
                + e(item["itemId"])
                + '"><label>Reviewer<input name="reviewer" required maxlength="160"></label><label>Review note<textarea name="note" rows="2" maxlength="2000"></textarea></label><label class="review-confirm"><input type="checkbox" name="review_confirmed" value="yes"> I checked the source and confirm this hardware observation.</label><div class="review-decisions"><button type="submit" name="decision" value="approve">Approve hardware claim</button><button type="submit" name="decision" value="clarify" class="secondary">Request clarification</button><button type="submit" name="decision" value="reject" class="secondary">Reject</button></div>'
            )
            out += app.form("review-decision", form)
        elif item["state"] == "accepted":
            out += "<p>Pit report saved to Robot Profiles.</p>"
        else:
            out += (
                "<p>Reviewed by "
                + e(item["reviewer"])
                + ". "
                + e(item["reviewNote"])
                + "</p>"
            )
        out += "</article>"
    return out + "</section>"
