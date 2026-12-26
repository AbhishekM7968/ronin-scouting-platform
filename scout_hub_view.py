"""Member scouting entry point. External forms own submission and confirmation.

These views never fetch scouting, submit reports, infer assignments, or grant roles.
"""

from html import escape
from urllib.parse import urlencode, urlsplit


def e(value):
    return escape(str(value), quote=True)


def icon(kind):
    paths = {
        "pit": '<path d="M9 7H5v22h22V7h-4M11 4h10v6H11zM10 17h12M10 23h8"/>',
        "match": '<rect x="3" y="6" width="26" height="20" rx="3"/><path d="M16 6v20M3 16h26M8 11h3M21 21h3"/>',
        "open": '<path d="M12 5H5v22h22v-7M16 5h11v11M27 5 13 19"/>',
    }
    return (
        '<svg class="scout-icon" viewBox="0 0 32 32" aria-hidden="true">'
        + paths[kind]
        + "</svg>"
    )


def external_button(url, label, description_id, enabled=True):
    """A configured destination only; never generate a guessed or prefilled URL."""
    try:
        parsed = urlsplit(url or "")
        valid = (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and not parsed.username
            and not parsed.password
        )
    except (TypeError, ValueError):
        valid = False
    if enabled and valid:
        return (
            '<a class="scout-open" href="'
            + e(url)
            + '" target="_blank" rel="noopener noreferrer" aria-describedby="'
            + e(description_id)
            + '">'
            + e(label)
            + icon("open")
            + "</a>"
        )
    return (
        '<button class="scout-open" type="button" disabled aria-describedby="'
        + e(description_id)
        + '">'
        + e(label)
        + "</button>"
    )


def render_scout_hub(app, context=None, mode="member"):
    """Render member tasks. `mode` affects navigation only, never authorization."""
    context = context or {}
    links = app.scout_links.get()
    pit = links.get("pitFormUrl")
    lovat = links.get("lovatUrl")
    verified = links.get("lovatVerified") is True
    event = context.get("eventName") or context.get("event")
    match = context.get("match")
    robot = context.get("robot") or context.get("team")
    assignment = context.get("assignedTask")
    out = '<section class="scout-hub"><header class="scout-welcome"><div><h1>Scout Hub</h1></div>'
    if event:
        out += (
            '<p class="scout-event"><span>Selected event</span><strong>'
            + e(event)
            + "</strong></p>"
        )
    out += "</header>"
    if assignment:
        out += (
            '<section class="scout-task" aria-label="Assigned task"><h2>Your assignment</h2><p>'
            + e(assignment)
            + "</p></section>"
        )
    else:
        out += '<p class="scout-assignment-empty">No scouting assignment is loaded. Confirm your job with a lead.</p>'
    if match or robot:
        out += '<div class="scout-context-strip" aria-label="Current scouting context">'
        if match:
            out += "<p><span>Match</span><strong>" + e(match) + "</strong></p>"
        if robot:
            out += "<p><span>Robot</span><strong>" + e(robot) + "</strong></p>"
        out += '<p class="scout-context-note">Context only—not a task assignment. Check your assigned robot in Lovat.</p></div>'
    out += (
        '<div class="scout-actions"><section class="scout-action pit-action" aria-labelledby="pit-title"><div class="scout-action-title">'
        + icon("pit")
        + '<h2 id="pit-title">Pit scouting</h2></div><p class="scout-action-purpose">Interview a team and record how its robot works.</p>'
    )
    out += external_button(pit, "Open Pit Scouting Form", "pit-link-state")
    out += (
        '<p class="scout-link-state" id="pit-link-state">'
        + (
            "Opens the team’s Google Form in a new tab. Keep this tab open to return to Scout Hub."
            if pit
            else "Form not configured. Ask a lead to add the published Google Form link."
        )
        + "</p>"
    )
    out += '<details class="scout-steps"><summary>Pit interview checklist</summary><ol class="scout-instructions"><li><strong>Confirm the team and event.</strong> Ask before taking photos.</li><li><strong>Ask how the robot works.</strong> Scoring, intake, aiming, storage, driving and climbing.</li><li><strong>Record what you know.</strong> Separate “I observed” from “the team reported.” Leave unknowns unknown.</li><li><strong>Submit the form.</strong> Wait for its confirmation. Your answers wait for lead review before updating confirmed hardware facts.</li></ol></details></section>'
    out += (
        '<section class="scout-action match-action" aria-labelledby="match-title"><div class="scout-action-title">'
        + icon("match")
        + '<h2 id="match-title">Match scouting</h2></div><p class="scout-action-purpose">Use the Lovat Collection mobile app to record your assigned robot’s match.</p>'
    )
    out += external_button(
        lovat, "Get Lovat Collection app", "lovat-link-state", enabled=verified
    )
    out += (
        '<p class="scout-link-state" id="lovat-link-state">'
        + (
            "Match scouting happens in the Lovat Collection mobile app. This button opens its download page; if already installed, open the app on your phone."
            if verified and lovat
            else "Scouting link not configured or not verified. Ask a lead for the team’s official Lovat destination."
        )
        + "</p>"
    )
    out += '<p class="scout-tournament-tip"><strong>Change tournament in Lovat</strong>Open the app → tap the gear on its home screen → select your tournament. Check your assigned match and robot afterward.</p><details class="scout-steps"><summary>Match scouting steps</summary><ol class="scout-instructions"><li><strong>Open Lovat Collection.</strong> Use the team code supplied by your lead, then select or create your scout name. Enter the code in Lovat, not here.</li><li><strong>Check your selection.</strong> Choose the correct tournament and assigned schedule entry. If directed to enter details manually, confirm the match and robot with a lead.</li><li><strong>Watch and record.</strong> Follow Lovat’s scouting controls, then complete its post-match questions. Record observations, not guesses.</li><li><strong>Submit and check upload.</strong> Confirm success in Lovat. If you see Upload Failed, keep the saved data and ask a lead; opening the app does not prove upload. Use its past-data upload workflow when needed.</li></ol></details></section></div>'
    out += (
        '<p class="scout-submit-note">Opening a form or Lovat does not submit a report. This app cannot confirm an external submission.</p><nav class="scout-resources" aria-label="Lovat scouting help"><h2>Scouting help</h2><a href="https://learn.lovat.app/guides/collection-onboarding" target="_blank" rel="noopener noreferrer"><span>Set up Lovat Collection</span>'
        + icon("open")
        + '</a><a href="https://learn.lovat.app/guides/scouting-a-match" target="_blank" rel="noopener noreferrer"><span>Scout and submit a match</span>'
        + icon("open")
        + '</a><a href="https://learn.lovat.app/guides/uploading-past-data" target="_blank" rel="noopener noreferrer"><span>Check or upload saved reports</span>'
        + icon("open")
        + "</a></nav>"
    )
    out += (
        '<details class="scout-context-editor"><summary>Change displayed event / match</summary><p>This changes the labels on Scout Hub only. It does not change Lovat or assign a scouting task.</p><form method="get"><input type="hidden" name="view" value="hub"><label>Event key<input name="event" maxlength="100" value="'
        + e(context.get("event") or "")
        + '" placeholder="Event key from your lead"></label><label>Match<input name="match" maxlength="80" value="'
        + e(match or "")
        + '" placeholder="For example, QM8"></label><label>Robot team number<input type="number" min="1" name="robot" value="'
        + e(robot or "")
        + '" inputmode="numeric"></label><button type="submit" class="secondary">Update displayed context</button></form></details>'
    )
    out += '<footer class="scout-hub-footer"><p>Need help or a different assignment? Ask your scouting lead.</p><a class="scout-utility-button" href="/?view=lead">Lead tools</a></footer></section>'
    return out


def render_lead_tools(app):
    """Lead workflow destinations, with explicit boundaries on unfinished integration."""
    arrow = '<svg class="scout-icon" viewBox="0 0 32 32" aria-hidden="true"><path d="M5 16h22M19 8l8 8-8 8"/></svg>'
    out = '<section class="scout-lead lead-workspace"><header class="scout-welcome"><div><h1>Scouting lead</h1></div></header>'
    out += (
        '<div class="lead-primary-actions"><section class="lead-action-panel"><div class="lead-action-heading">'
        + icon("pit")
        + '<h2>Pit reports</h2></div><p>Collect robot hardware details from the pit form and keep profiles up to date.</p><ul><li>Import the Google Form response CSV.</li><li>Form answers wait for source review before becoming confirmed hardware facts.</li><li>Keep conflicting observations visible in Robot Profiles.</li></ul><a class="scout-open" href="/?view=review">Open pit reports'
        + arrow
        + '</a><p class="lead-action-footnote">Connect the response Sheet for automatic imports, or import a CSV.</p></section>'
    )
    out += (
        '<section class="lead-action-panel lead-strategy-panel"><div class="lead-action-heading">'
        + icon("match")
        + '<h2>Prepare match strategy</h2></div><p>Choose an event, match and alliance. Review the scouting and estimated cost before approving generation.</p><ol><li>Preview all six robots.</li><li>Prepare scouting and review coverage.</li><li>Approve one paid request, then read the verified result.</li></ol><a class="scout-open" href="/?view=strategy">Open Strategy Center'
        + arrow
        + '</a><p class="lead-action-footnote">Opening this page does not start a paid call.</p></section></div>'
    )
    out += '<aside class="lead-integration-note"><h2>What goes into a strategy?</h2><p><strong>Now:</strong> historical and current-event Lovat scouting, with evidence checks. <strong>Not connected yet:</strong> reviewed pit hardware facts. Saving a robot profile does not add it to the AI request.</p></aside>'
    out += '<nav class="lead-support-tools" aria-label="Supporting lead tools">'
    for title, description, label, url in (
        (
            "Robot profiles",
            "Look up mechanisms, sources and conflicting observations.",
            "Find a robot",
            "/?view=hardware",
        ),
        (
            "Scouting coverage",
            "See the data available for a match you have prepared.",
            "View coverage",
            "/?view=coverage",
        ),
        (
            "Pit data connection",
            "Connect private form responses to Robot Profiles.",
            "Connect responses",
            "/?view=connections",
        ),
        (
            "Scouting link settings",
            "Manage the pit form and official Lovat destination.",
            "Manage links",
            "/?view=scout-settings",
        ),
    ):
        if getattr(app, "access_role", None) == "lead" and url in (
            "/?view=connections",
            "/?view=scout-settings",
        ):
            continue
        out += (
            "<section><h2>"
            + e(title)
            + "</h2><p>"
            + e(description)
            + '</p><a class="scout-utility-button" href="'
            + e(url)
            + '">'
            + e(label)
            + arrow
            + "</a></section>"
        )
    note = (
        "Lead browser tools are password protected. Sessions expire after four hours; use Lock lead tools on a shared computer. Local files and cloud deployment require separate protection."
        if getattr(app, "lead_access", False)
        else "These links do not authenticate a lead or protect private tools. Strategy Center is intended for leads; real member/lead permissions are required before team deployment."
    )
    out += (
        '</nav><details class="scout-steps lead-access-note"><summary>Access and session details</summary><p>'
        + note
        + "</p></details></section>"
    )
    return out
