"""Administrator workspace. The server gate, not this view, enforces authorization."""

from html import escape


def e(value):
    return escape(str(value), quote=True)


def _member_tools(app):
    store = getattr(app, "platform_store", None)
    actor = getattr(app, "current_user", None)
    if store is None or not actor:
        return "<section><h2>Team accounts</h2><p>Not configured on this screen. Local shared passwords are for development only. Named identities must be allowlisted before team sign-in.</p></section>"
    if actor.get("role") != "admin" or actor.get("active") is not True:
        return "<section><h2>Team accounts</h2><p>Administrator access is required.</p></section>"
    members = store.list_users()
    mode = getattr(app, "auth_mode", None)
    description = (
        "Team sign-in is configured for this environment; live provider access must be validated separately."
        if mode in ("production", "oidc")
        else "Local development access. Local lead and administrator identities are not individual team accounts."
    )
    out = (
        '<section aria-labelledby="member-tools-title"><h2 id="member-tools-title">Member access</h2><p>'
        + description
        + "</p>"
    )
    out += "<p>Change existing allowlisted identities only. Saving revokes that member’s current sessions. No accounts or invitations are created here.</p>"
    if not members:
        out += "<p>No identities are allowlisted.</p>"
    for member in members:
        local = member.get("issuer") == "local-development"
        title = (
            (
                "Local "
                + (
                    "administrator"
                    if member["subject"] == "admin"
                    else member["subject"]
                )
            )
            if local
            else "Team identity"
        )
        out += (
            '<section class="review-item"><h3>'
            + e(title)
            + (" · You" if member["id"] == actor["id"] else "")
            + "</h3>"
        )
        if not local:
            out += "<p>Account identifier: " + e(member["subject"]) + "</p>"
        out += (
            "<p>"
            + ("Local development only" if local else "Allowlisted identity")
            + "</p>"
        )
        form = (
            '<input type="hidden" name="member" value="'
            + e(member["id"])
            + '"><input type="hidden" name="revision" value="'
            + e(member["revision"])
            + '">'
        )
        form += '<div class="mapping-grid"><label>Role<select name="role">'
        for value, label in (
            ("scout", "Scout"),
            ("lead", "Scouting lead"),
            ("admin", "Administrator"),
        ):
            form += (
                '<option value="'
                + value
                + '"'
                + (" selected" if member["role"] == value else "")
                + ">"
                + label
                + "</option>"
            )
        form += (
            '</select></label><div><label class="review-confirm"><input type="checkbox" name="active" value="yes"'
            + (" checked" if member["active"] else "")
            + "> Access enabled</label>"
        )
        form += (
            '<label class="review-confirm"><input type="checkbox" name="can_generate" value="yes"'
            + (" checked" if member["can_generate"] else "")
            + "> May approve paid generation</label></div></div>"
        )
        form += '<p>Scouts cannot approve paid generation. Uncheck that permission when changing a member to Scout.</p><button type="submit">Save member access</button>'
        out += app.form("member-update", form) + "</section>"
    out += "</section>"
    diagnostics = store.diagnostics(actor["id"])
    out += '<section aria-labelledby="operations-title"><h2 id="operations-title">Operations</h2><dl class="coverage-facts">'
    for label, value in (
        ("Active identities", diagnostics["users"]["active"]),
        ("Strategy sessions", diagnostics["workspaces"]),
        ("Completed generations", diagnostics["generations"]["succeeded"]),
        ("Requests needing attention", diagnostics["pendingAttempts"]),
    ):
        out += "<div><dt>" + e(label) + "</dt><dd>" + e(value) + "</dd></div>"
    out += "</dl><p>In-progress or uncertain requests must not be repeated automatically. Counts contain no private scouting or strategy content.</p></section>"
    return out


def render_administration(app):
    return (
        """<section class="scout-lead lead-workspace"><header class="scout-welcome"><h1>Administration</h1></header>
<div class="lead-primary-actions"><section class="lead-action-panel"><h2>Scouting destinations</h2><p>Set the published pit form and the verified Lovat Collection link members use.</p><a class="scout-open" href="/?view=scout-settings">Manage scouting links</a></section>
<section class="lead-action-panel"><h2>Form responses</h2><p>Configure private Google Sheet access and map response columns. New hardware observations wait for lead review.</p><a class="scout-open" href="/?view=connections">Manage Sheet connection</a></section></div>"""
        + _member_tools(app)
        + """
<a class="scout-utility-button" href="/?view=lead">Back to lead tools</a></section>"""
    )
