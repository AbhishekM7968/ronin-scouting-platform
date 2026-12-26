"""Event-first setup presentation. Forms reuse existing local workflow actions."""

from html import escape
from datetime import date, timedelta
from event_catalog import EVENTS, catalog_events, event_name
from competition_review_view import disclosure_button


def e(value):
    return escape(str(value))


def arrow():
    return '<svg viewBox="0 0 24 24" aria-hidden="true" class="action-arrow"><path d="M4 12h15m-6-6 6 6-6 6"/></svg>'


def schedule_label(app, key):
    """Display only the currently loaded UI state; do not infer availability."""
    b = app.backend
    if b.event != key:
        return "Schedule not checked"
    if b.matches:
        return (
            str(len(b.matches))
            + " "
            + ("match" if len(b.matches) == 1 else "matches")
            + " loaded"
        )
    state = getattr(b, "schedule_state", "idle")
    return {
        "empty": "No selectable match schedule",
        "error": "Schedule check failed",
    }.get(state, "Schedule not checked")


def calendar_icon():
    return '<svg viewBox="0 0 48 48" aria-hidden="true" class="calendar-mark"><rect x="7" y="11" width="34" height="30" rx="4"/><path d="M7 21h34M16 7v9m16-9v9M16 29h7m-7 5h13"/></svg>'


def event_week(event):
    """Visualize verified dates only; these are not match assignments or start times."""
    if not event.get("start") or not event.get("end"):
        return calendar_icon()
    start, end = date.fromisoformat(event["start"]), date.fromisoformat(event["end"])
    if (end - start).days > 6:
        return calendar_icon()
    monday = start - timedelta(days=start.weekday())
    # The featured event's verified dates fit one week; do not imply omitted dates.
    if end > monday + timedelta(days=6):
        return calendar_icon()
    out = (
        '<div class="event-week"><p>Event week · '
        + e(start.strftime("%b %Y"))
        + '</p><div class="week-days" role="list" aria-label="Verified event dates">'
    )
    for i in range(7):
        day = monday + timedelta(days=i)
        active = start <= day <= end
        out += (
            '<div role="listitem" class="week-day'
            + (" event-day" if active else "")
            + '" aria-label="'
            + day.isoformat()
            + (" event date" if active else "")
            + '"><span>'
            + day.strftime("%a")
            + "</span><strong>"
            + str(day.day)
            + "</strong></div>"
        )
    return (
        out
        + '</div><p class="week-caption">Highlighted event dates—not match times.</p></div>'
    )


def event_picker(app):
    catalog = app.catalog
    rows = catalog_events(app.recent.keys, discovered=catalog.events)
    featured = rows[0]
    years = sorted({r["year"] for r in rows if r["year"] is not None}, reverse=True)
    out = (
        '<div class="event-opening atlas-opening"><section class="featured-event" aria-label="Featured event"><div class="feature-identity"><h2>'
        + e(featured["name"])
        + "<span>"
        + e(featured["year"] or "Saved event")
        + '</span></h2><p class="event-state">'
        + e(featured["status"])
        + '</p><p class="event-date">'
        + calendar_icon()
        + e(featured.get("dates", "Dates not cataloged"))
        + '</p><div class="event-footer"><span>'
        + e(featured["key"])
        + "</span>"
    )
    out += (
        app.form(
            "load",
            '<input type="hidden" name="event" value="'
            + e(featured["key"])
            + '"><button type="submit">Open event '
            + arrow()
            + "</button>",
        )
        + "</div></div>"
    )
    out += (
        '<aside class="schedule-window">'
        + event_week(featured)
        + "<h3>Match schedule</h3><p>"
        + e(schedule_label(app, featured["key"]))
        + "</p><span>Open the event to check its assignments. Scouting and payment review come after match selection.</span></aside></section>"
    )
    out += (
        '<aside class="season-index"><h2>Filter by year</h2><div role="group" aria-label="Catalog season"><button type="button" data-season="all" aria-pressed="true"><strong>All years</strong><span>'
        + str(len(rows))
        + " events</span></button>"
    )
    for year in years:
        count = sum(r["year"] == year for r in rows)
        out += (
            '<button type="button" data-season="'
            + str(year)
            + '" aria-pressed="false"><strong>'
            + str(year)
            + "</strong><span>"
            + str(count)
            + " catalog "
            + ("event" if count == 1 else "events")
            + "</span></button>"
        )
    out += '</div><p class="season-limit">Year groups, not a complete participation timeline. Dates are shown only where verified.</p></aside></div>'
    out += '<div class="catalog-refresh"><div>'
    if catalog.events:
        out += (
            "<p>"
            + str(len(catalog.events))
            + " events from Lovat · Updated "
            + e(catalog.fetched_at.strftime("%b %d, %Y"))
            + '</p><p class="help">Names and dates come from Lovat. Event listing does not confirm scouting or schedule availability.</p>'
        )
        counts = catalog.counts
        if counts.get("declaredCount", 0) > counts.get(
            "returnedCount", 0
        ) or counts.get("omittedCount", 0):
            out += (
                '<p class="help">This catalog is incomplete: '
                + str(counts.get("returnedCount", 0))
                + " rows returned; "
                + str(counts.get("declaredCount", 0))
                + " reported by Lovat; "
                + str(counts.get("omittedCount", 0))
                + " unusable rows omitted.</p>"
            )
    else:
        out += "<p>Using the project event list. Refresh events to discover Lovat’s catalog.</p>"
    if catalog.error:
        out += '<p class="catalog-error" role="status">' + e(catalog.error) + "</p>"
    out += (
        "</div>"
        + app.form(
            "refresh-events",
            '<button type="submit" class="secondary">Refresh events</button>',
        )
        + "</div>"
    )
    out += '<section class="event-library" aria-labelledby="event-library-title"><div class="library-heading"><h2 id="event-library-title">Events</h2><label for="event-search">Find an event</label><input type="search" id="event-search" placeholder="Search name, year or key" autocomplete="off" aria-describedby="catalog-note"></div><p class="help" id="catalog-note">Project events and recently opened keys appear first. This is not a complete Ronin participation history.</p><div class="event-list atlas-library discovered-library" role="region" aria-label="Event catalog" tabindex="0">'
    for row in rows:
        selected = app.backend.event == row["key"]
        label = row["name"] + " " + str(row["year"] or "")
        content = (
            '<input type="hidden" name="event" value="'
            + e(row["key"])
            + '"><button type="submit" class="event-tile'
            + (" selected-event" if selected else "")
            + '" aria-label="Open '
            + e(label.strip())
            + '"><span class="event-tile-head"><span class="tile-year">'
            + e(row["year"] or "Other")
            + '</span><span class="tile-status">'
            + e("Selected" if selected else row["status"])
            + '</span></span><strong class="tile-name">'
            + e(row["name"])
            + '</strong><span class="tile-details">'
            + e(row.get("dates", "Dates not cataloged"))
            + "<br><span>"
            + e(row["key"])
            + '</span></span><span class="tile-schedule">'
            + e(schedule_label(app, row["key"]))
            + '</span><span class="tile-action">Open event '
            + arrow()
            + "</span></button>"
        )
        out += (
            '<div data-event-search="'
            + e(label + " " + row["key"])
            + '" data-event-year="'
            + e(row["year"] or "")
            + '">'
            + app.form("load", content)
            + "</div>"
        )
    out += '</div><p id="event-search-empty" class="help" hidden>No matching event. Try another name or year, or enter a key below.</p></section>'
    out += (
        disclosure_button("Enter another event key")
        + '<details class="manual-event"><summary>Enter another event key</summary><p class="help">For an event not in this catalog. Use a verified Lovat tournament key.</p>'
    )
    out += app.form(
        "load",
        '<label for="event">Tournament key</label><div class="control-row"><input id="event" name="event" list="recent-events" required value="'
        + e(app.backend.event or "")
        + '" placeholder="2026cabl" autocomplete="off" spellcheck="false"><button type="submit" class="secondary">Load matches</button></div>',
    )
    out += (
        '<datalist id="recent-events">'
        + "".join(
            '<option value="'
            + e(key)
            + '" label="'
            + e(catalog.name(key))
            + '"></option>'
            for key in app.recent.keys
        )
        + "</datalist></details>"
    )
    return out


def match_roster(teams, color):
    ours = 7447 in teams
    out = (
        '<span class="match-roster '
        + color
        + '"><span class="match-roster-label">'
        + color.upper()
        + (" · OUR ALLIANCE" if ours else "")
        + '</span><span class="match-roster-teams">'
    )
    out += "".join(
        '<mark class="ronin-team">7447</mark>'
        if team == 7447
        else "<span>" + str(team) + "</span>"
        for team in teams
    )
    return out + "</span></span>"


def match_picker(app, show_preview=True):
    b = app.backend
    if not b.event:
        return ""
    out = (
        '<section class="match-selection" aria-labelledby="match-select-title"><div class="match-selection-heading"><h2 id="match-select-title">Matches</h2><span class="event-key">'
        + e(b.event)
        + "</span></div>"
    )
    if not b.matches:
        empty = getattr(b, "schedule_state", "") == "empty"
        out += (
            '<div class="schedule-empty"><svg class="schedule-icon" viewBox="0 0 48 48" aria-hidden="true"><rect x="7" y="11" width="34" height="30" rx="4"/><path d="M7 21h34M16 7v9m16-9v9M16 29h7m-7 5h13"/></svg><h3>'
            + (
                "Schedule not available yet"
                if empty
                else "Schedule could not be loaded"
            )
            + "</h3><p>"
            + (
                "Lovat returned no selectable match assignments for this event. Check again when assignments are published."
                if empty
                else "Check the Lovat connection and the message above, then try again. A failed request does not mean the schedule is unpublished."
            )
            + "</p>"
        )
        return (
            out
            + app.form(
                "load",
                '<input type="hidden" name="event" value="'
                + e(b.event)
                + '"><button type="submit" class="secondary">Refresh schedule</button>',
            )
            + "</div></section>"
        )
    groups = [
        ("pending", "Not marked finished"),
        ("completed", "Completed · hypothetical rematch tests"),
        ("unknown", "Completion status unavailable"),
    ]
    options = (
        '<option value="" disabled '
        + ("selected" if not b.selected else "")
        + ">Choose a match</option>"
    )
    for state, label in groups:
        matches = [
            m
            for m in b.matches
            if m.get("scheduleStatus", "completed" if m["finished"] else "unknown")
            == state
        ]
        if matches:
            options += '<optgroup label="' + label + '">'
            for m in matches:
                own = " · RONIN 7447" if 7447 in m["red"] + m["blue"] else ""
                options += (
                    '<option value="'
                    + e(m["id"])
                    + '" '
                    + ("selected" if b.selected == m else "")
                    + ">"
                    + e(m.get("label", "QM" + str(m["number"])))
                    + own
                    + (" · rematch test" if m["finished"] else "")
                    + "</option>"
                )
            options += "</optgroup>"
    if b.selected:
        out += (
            disclosure_button("Change selected match")
            + '<details class="match-browser-disclosure"><summary>Change selected match</summary>'
        )
    out += '<div class="visual-match-browser"><div class="match-browser-toolbar"><div role="group" aria-label="Filter matches"><button type="button" data-match-filter="all" aria-pressed="true">All matches</button><button type="button" data-match-filter="pending" aria-pressed="false">Not finished</button><button type="button" data-match-filter="completed" aria-pressed="false">Rematch tests</button><button type="button" data-match-filter="ronin" aria-pressed="false">Ronin 7447</button></div></div><div class="match-atlas-grid" role="region" aria-label="Matches" tabindex="0">'
    for match in b.matches:
        state = match.get(
            "scheduleStatus", "completed" if match["finished"] else "unknown"
        )
        status = {
            "pending": "Not marked finished",
            "completed": "Completed · rematch test",
            "unknown": "Status unavailable",
        }[state]
        ronin = 7447 in match["red"] + match["blue"]
        selected = b.selected == match
        content = (
            '<input type="hidden" name="match" value="'
            + e(match["id"])
            + '"><button type="submit" class="match-card '
            + state
            + (" selected-match-card" if selected else "")
            + '" aria-label="Select '
            + e(match.get("label", "QM" + str(match["number"])))
            + '" aria-pressed="'
            + str(selected).lower()
            + '"><span class="match-number"><span>'
            + e(match.get("prefix", "QM"))
            + "</span><strong>"
            + str(match["number"])
            + '</strong></span><span class="match-card-rosters">'
            + match_roster(match["red"], "red")
            + match_roster(match["blue"], "blue")
            + '</span><span class="match-card-status">'
            + e(status)
            + (" · SELECTED" if selected else "")
            + "</span></button>"
        )
        out += (
            '<div data-match-state="'
            + state
            + '" data-match-ronin="'
            + str(ronin).lower()
            + '">'
            + app.form("select", content)
            + "</div>"
        )
    out += '</div><p class="help" id="match-filter-empty" hidden>No matches in this view. Choose another filter.</p></div>'
    if b.selected:
        out += "</details>"
    out += '<div class="compact-match-picker">'
    out += app.form(
        "select",
        '<label for="match">Match</label><div class="control-row"><select id="match" name="match" required data-select-match>'
        + options
        + '</select><button type="submit" class="secondary">Select match</button></div>',
    )
    out += "</div>"
    out += '<p class="help">Unfinished entries are schedule status, not a guaranteed upcoming start. Completed matches use information available now as hypothetical rematches.</p>'
    if b.selected and show_preview:
        from competition_web_view import alliances

        match = b.selected
        ours = (
            "red" if 7447 in match["red"] else "blue" if 7447 in match["blue"] else None
        )
        out += (
            '<div class="selected-match"><h3>'
            + e(match.get("label", "QM" + str(match["number"])))
            + " <span>"
            + ("Hypothetical rematch" if match["finished"] else "Selected matchup")
            + "</span></h3>"
            + alliances(match["red"], match["blue"], ours)
            + "</div>"
        )
    return out + "</section>"


def prep_icon(kind):
    paths = {
        "robots": '<circle cx="8" cy="7" r="3"/><circle cx="24" cy="7" r="3"/><path d="M2 23v-5a6 6 0 0 1 12 0v5m4 0v-5a6 6 0 0 1 12 0v5"/>',
        "data": '<path d="M3 5h11v9H3zm15 0h11v9H18zM3 19h11v9H3zm15 0h11v9H18z"/>',
        "verify": '<path d="M16 2 28 7v9c0 7-12 13-12 13S4 23 4 16V7zM16 10v9m0 4v1"/>',
    }
    return (
        '<svg viewBox="0 0 32 32" class="prep-icon" aria-hidden="true">'
        + paths[kind]
        + "</svg>"
    )


def field_backdrop(event_key):
    """2026 only: simplified FIRST manual §5.2–5.6 geometry, not robot routes.

    Source: https://firstfrc.blob.core.windows.net/frc2026/Manual/HTML/2026GameManual.htm
    Omit other seasons rather than displaying the wrong game's field.
    """
    if not event_key.startswith("2026"):
        return ""
    return (
        '<svg class="prep-field" viewBox="0 0 651.2 317.7" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
        "<title>Simplified REBUILT field: two hubs, four bumps, four trenches; no robot positions or routes</title>"
        '<rect class="field-boundary" x="1" y="1" width="649.2" height="315.7"/>'
        '<path class="field-center" d="M325.6 1V316.7"/>'
        '<g class="field-red"><path d="M158.6 1V316.7"/>'
        '<rect class="field-hub" x="158.6" y="135.35" width="47" height="47"/>'
        '<path class="field-bumps" d="M159.9 62.35h44.4v73h-44.4zM159.9 182.35h44.4v73h-44.4z"/>'
        '<path class="field-trenches" d="M158.6 1h47v61.35h-47zM158.6 255.35h47v61.35h-47z"/></g>'
        '<g class="field-blue"><path d="M492.6 1V316.7"/>'
        '<rect class="field-hub" x="445.6" y="135.35" width="47" height="47"/>'
        '<path class="field-bumps" d="M446.9 62.35h44.4v73h-44.4zM446.9 182.35h44.4v73h-44.4z"/>'
        '<path class="field-trenches" d="M445.6 1h47v61.35h-47zM445.6 255.35h47v61.35h-47z"/></g></svg>'
    )


def selected_match_workspace(app, ours=None):
    """Preflight presentation only. No fetched/verified completion is presumed."""
    b = app.backend
    match = b.selected
    chosen = ours or "red"
    event_title = app.catalog.title(b.event)
    title = event_title + " · " + match.get("label", "QM" + str(match["number"]))
    out = (
        '<div class="pre-match-workspace"><section class="match-hero"><header><h1>'
        + e(title)
        + "</h1><p>"
        + (
            "Hypothetical rematch · information available now"
            if match["finished"]
            else "Selected matchup · confirm schedule status"
        )
        + '</p></header><div class="selected-match matchup-field-frame">'
        + field_backdrop(b.event)
        + '<div class="versus-matchup">'
    )
    for color in ("red", "blue"):
        if color == "blue":
            out += '<div class="match-versus" aria-label="versus"><strong>VS</strong></div>'
        out += (
            '<section class="alliance '
            + color
            + '" aria-label="'
            + color
            + ' alliance"><div class="alliance-label">'
            + color.upper()
            + (' <span class="ours">OUR ALLIANCE</span>' if color == chosen else "")
            + '</div><div class="team-numbers">'
        )
        out += (
            "".join(
                '<span class="hero-team">' + str(team) + "</span>"
                for team in match[color]
            )
            + "</div></section>"
        )
    out += "</div></div></section>"
    steps = '<div class="preparation-plan" aria-label="Planned preparation steps">'
    for kind, label, description in (
        ("robots", "Scouting", "Six robots in this matchup"),
        ("data", "Data", "Historical + current-event scouting"),
        (
            "verify",
            "Verify",
            "Request preflight before payment; strategy evidence checked after generation",
        ),
    ):
        steps += (
            "<div>"
            + prep_icon(kind)
            + "<h2>"
            + label
            + "</h2><p>"
            + description
            + "</p></div>"
        )
    steps += "</div>"
    out += '<aside class="prepare-panel"><h2>Prepare match analysis</h2><p class="prepare-intro">Fetch scouting for all six robots and build the strategy request for review.</p><div class="readiness-status" data-readiness="unestablished"><strong>Scouting readiness</strong><p>Prepare to check scouting coverage for all six robots.</p></div>'
    controls = (
        '<label for="alliance">Our alliance</label><select id="alliance" name="alliance"><option value="red" '
        + ("selected" if chosen == "red" else "")
        + '>RED alliance</option><option value="blue" '
        + ("selected" if chosen == "blue" else "")
        + ">BLUE alliance</option></select>"
    )
    if 7447 not in match["red"] + match["blue"]:
        controls += '<p class="help">7447 is not in this matchup. Choose the alliance whose strategy you want to prepare.</p>'
    controls += (
        disclosure_button("Preparation settings")
        + '<details class="technical"><summary>Preparation settings</summary><label for="budget">Input-token budget</label><input id="budget" name="budget" type="number" value="200000" min="1" required></details><button type="submit" class="prepare-primary">Prepare Strategy '
        + arrow()
        + '</button><p class="prepare-payment-note">No paid generation during this step. You will review coverage and estimated cost before approving a separate paid call.</p>'
    )
    out += (
        app.form("prepare", controls)
        + '<div class="preparation-loading" hidden role="status">Preparing scouting and request checks. Waiting for the server result; no paid generation has started.</div></aside>'
        + steps
        + "</div>"
    )
    return out
