"""Local pit-scouting presentation. Hardware never creates strategy instructions."""

from datetime import date
from html import escape
import json
from urllib.parse import urlencode

from hardware_store import FIELDS


def e(value):
    return escape(str(value), quote=True)


PIT_HARDWARE_QUESTIONS = {
    "mechanism": "What type of shooter do you have?",
    "aiming": "What type of shooter do you have?",
    "drivetrain": "Drivebase Type",
    "hopper": "How many fuels can your hopper hold?",
    "climb": "Can you climb?",
    "notes": "What is your robot’s primary strength?",
}

PIT_ADDITIONAL_QUESTIONS = (
    ("Bump", "Can you go over the bump?"),
    ("Trench", "Can you go under the trench?"),
    ("Shooting while moving", "Can you shoot on the move?"),
    ("Autonomous", "What can you reliably do in auto?"),
    (
        "Autonomous starting positions",
        "What starting configurations for auton do you have?",
    ),
    ("Teleop strategy", "What is your main teleop scoring strategy?"),
    ("When the hub is inactive", "What does your robot do when HUB is INACTIVE"),
    ("Team-reported shooting accuracy", "How accurate is your shooter?"),
    ("Team-reported shooting rate", "How many fuels can you score per second (bps)"),
    (
        "Vision system",
        "Are you using Limelight/PhotonVision? How many cameras? What compute module (if applicable)?",
    ),
    ("Swerve module", "If swerve, what swerve module?"),
    ("Climb time", "If so, how fast can you climb?"),
    ("Programming language", "What programming language are you using?"),
    (
        "Other robot details",
        "Anything interesting features or MAJOR updates about this robot?",
    ),
)


def pit_answers(responses, question):
    values = []
    for report in responses:
        value = report["answers"].get(question, "").strip()
        if value and (value, report["event"]) not in values:
            values.append((value, report["event"]))
    return values


def status_label(status):
    return {"reported": "Pit report", "sourced": "Source-supported"}.get(status, status)


def display_value(value):
    if value is None or value == "unknown" or value == "":
        return "Unknown"
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    labels = {
        "shooter": "Shooter",
        "dumper": "Dumper",
        "hybrid": "Hybrid",
        "other": "Other",
        "ground": "Ground intake",
        "human-player": "Human-player intake",
        "both": "Ground + human-player intake",
        "fixed": "Fixed shooter",
        "turreted": "Turreted shooter",
        "adjustable": "Adjustable aiming",
        "not-applicable": "Not applicable",
    }
    return labels.get(value, value) if isinstance(value, str) else str(value)


def profile_url(team, season, event_key=""):
    return "/?" + urlencode(
        {"view": "hardware", "team": team, "season": season, "event": event_key or ""}
    )


def hardware_panel(app, team, season, event_key=""):
    """An independently sourced profile; never imply it informed a saved strategy."""
    profile = app.hardware.read_profile(int(team), int(season), event_key or None)
    fields = profile["fields"]
    mechanism = fields.get("mechanism", {})
    confirmed = any(f.get("status") == "confirmed" for f in fields.values())
    out = (
        '<section class="hardware-mini"><header><h3>Robot hardware · '
        + e(team)
        + '</h3><a href="'
        + e(profile_url(team, season, event_key))
        + '">Open pit profile</a></header>'
    )
    out += '<p class="hardware-separate">Pit scouting — not used in this generated strategy.</p>'
    if not confirmed:
        out += "<p>Hardware configuration not yet verified.</p>"
    out += (
        '<p class="hardware-mechanism" data-hardware-status="'
        + e(mechanism.get("status", "unknown"))
        + '">'
        + e(display_value(mechanism.get("value")))
        + "<span>"
        + e(status_label(mechanism.get("status", "unknown")))
        + "</span></p>"
    )
    out += '<dl class="hardware-mini-facts">'
    for field in ("intake", "aiming", "drivetrain", "hopper", "climb"):
        fact = fields.get(field, {})
        out += (
            "<div><dt>"
            + e(FIELDS[field]["label"])
            + "</dt><dd>"
            + e(display_value(fact.get("value")))
            + " <span>"
            + e(fact.get("status", "unknown"))
            + "</span></dd></div>"
        )
    return out + "</dl></section>"


def render_robot_media(app, team, season):
    from pathlib import Path
    from robot_media import RobotMedia

    store = RobotMedia(Path(app.hardware.path).parent / "research_media")
    data = store.read(int(team), int(season))
    source = f"https://www.thebluealliance.com/team/{int(team)}/{int(season)}"
    out = (
        '<section class="robot-media" aria-labelledby="robot-media-title"><header><div><h2 id="robot-media-title">Robot photos &amp; videos</h2><p>Team '
        + e(team)
        + " · "
        + e(season)
        + " · From The Blue Alliance’s year-specific media section</p></div>"
    )
    form = (
        '<input type="hidden" name="team" value="'
        + e(team)
        + '"><input type="hidden" name="season" value="'
        + e(season)
        + '"><button type="submit">'
        + ("Refresh robot media" if data else "Load robot media")
        + "</button>"
    )
    out += app.form("hardware-media-load", form) + "</header>"
    if data is None:
        out += (
            '<p class="media-empty">Load photos and videos from The Blue Alliance.</p>'
        )
    elif not data["items"]:
        out += '<p class="media-empty">No supported photos or videos are listed for this team and year.</p>'
    else:
        out += '<div class="robot-media-gallery">'
        for index, item in enumerate(data["items"]):
            if item["kind"] == "image":
                out += (
                    '<figure><img src="'
                    + e(item["url"])
                    + '" alt="Team '
                    + e(team)
                    + " robot photo listed by TBA for "
                    + e(season)
                    + '" loading="lazy" referrerpolicy="no-referrer"><figcaption>Photo '
                    + str(index + 1)
                    + " · Listed for "
                    + e(season)
                    + '</figcaption><details><summary>Enlarge photo</summary><img src="'
                    + e(item["url"])
                    + '" alt="Enlarged team '
                    + e(team)
                    + ' robot photo" loading="lazy" referrerpolicy="no-referrer"></details></figure>'
                )
            else:
                out += (
                    '<figure><iframe src="https://www.youtube-nocookie.com/embed/'
                    + e(item["videoId"])
                    + '" title="Team '
                    + e(team)
                    + " video listed for "
                    + e(season)
                    + '" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe><figcaption>Video listed by TBA · '
                    + e(season)
                    + ' · <a href="https://www.youtube.com/watch?v='
                    + e(item["videoId"])
                    + '" target="_blank" rel="noopener noreferrer">Open video on YouTube</a></figcaption></figure>'
                )
        out += "</div>"
    out += (
        '<p class="media-source-note"><a href="'
        + e(source)
        + '" target="_blank" rel="noopener noreferrer">Original TBA source</a></p></section>'
    )
    return out


def hardware_research(team, season):
    """Public research shortcuts only. No fetch, classification or stored claims."""
    query = f"FRC {int(team)} {int(season)} robot"
    sources = (
        (
            "The Blue Alliance",
            "Team page, photos and videos",
            f"https://www.thebluealliance.com/team/{int(team)}/{int(season)}",
        ),
        (
            "Chief Delphi",
            "Search build threads and mechanism discussions",
            "https://www.google.com/search?"
            + urlencode({"q": "site:chiefdelphi.com " + query}),
        ),
        (
            "Behind the Bumpers",
            "Search FUN robot walkthroughs",
            "https://www.youtube.com/results?"
            + urlencode(
                {"search_query": query + " Behind the Bumpers FUN Robotics Network"}
            ),
        ),
        (
            "Team technical material",
            "Search for team-published CAD, code and documentation",
            "https://www.google.com/search?"
            + urlencode({"q": query + " CAD technical documentation GitHub"}),
        ),
    )
    out = (
        '<section class="hardware-research" aria-labelledby="hardware-research-title"><h2 id="hardware-research-title">Research this robot</h2><p>Team '
        + e(team)
        + " · "
        + e(season)
        + '. Open a source, check the robot and year, then record only what it supports.</p><div class="hardware-source-links">'
    )
    for label, description, url in sources:
        out += (
            '<a href="'
            + e(url)
            + '" target="_blank" rel="noopener noreferrer"><strong>'
            + e(label)
            + "</strong><span>"
            + e(description)
            + '</span><span class="hardware-source-action">Open research</span></a>'
        )
    return (
        out
        + '</div><p class="hardware-research-boundary"><strong>Research links only.</strong> Automatic source import is not connected. Photos and search results do not verify a mechanism. Save the source URL and video timestamp when relevant; leave new claims unverified until reviewed. Lovat performance statistics do not establish robot hardware.</p></section>'
    )


def render_hardware(app, team=None, season=2026, event_key=""):
    can_edit = getattr(app, "lead_access", True)
    out = (
        '<section class="hardware-workspace"'
        + ("" if can_edit else ' data-readonly="true"')
        + '><header class="hardware-heading"><div><h1>Robot profiles</h1></div></header>'
    )
    out += (
        '<form method="get" class="hardware-search"><input type="hidden" name="view" value="hardware"><label>Team number<input type="number" min="1" name="team" value="'
        + e(team or "")
        + '" required inputmode="numeric" placeholder="Team number"></label><label>Year<input type="number" min="1990" max="2200" name="season" value="'
        + e(season)
        + '" required></label><button type="submit">Open profile</button></form>'
    )
    if not team:
        return (
            out
            + '<div class="hardware-empty"><h2>Start with a team number</h2><p>Open a robot by team and year. Review saved pit observations or use the research links to find source material. Online hardware sources are not imported automatically; unknown information stays unknown.</p></div></section>'
        )
    profile = app.hardware.read_profile(int(team), int(season), event_key or None)
    fields = profile["fields"]
    mechanism = fields.get("mechanism", {})
    out += (
        '<div class="hardware-profile-heading"><div><h2>Team '
        + e(team)
        + " <span>"
        + e(season)
        + "</span></h2>"
    )
    if event_key:
        out += "<p>" + e(event_key) + "</p>"
    out += "</div>"
    if mechanism.get("value") not in (None, "unknown", ""):
        out += (
            '<div class="hardware-mechanism" data-hardware-status="'
            + e(mechanism.get("status", "unknown"))
            + '">'
            + e(display_value(mechanism.get("value")))
            + "<span>"
            + e(status_label(mechanism.get("status", "unknown")))
            + "</span></div>"
        )
    out += "</div>"
    # The public profile shows only the explicitly selected robot answers below;
    # complete source submissions stay available only to signed-in members.
    from pit_response_store import PitResponseStore

    responses = (
        PitResponseStore(app.hardware).for_team(int(team), int(season))
        if app.hardware.path.exists()
        else []
    )
    out += '<section class="hardware-match-data"><h2>Lovat match scouting</h2>'
    try:
        from lovat_client import LovatAPIError

        category = app.backend.client_factory().get_team_analysis(int(team))
        if not isinstance(category, dict):
            raise LovatAPIError("Unexpected response.")
        out += "<p>Historical aggregates from the Lovat account’s selected sources; these are not necessarily specific to the pit event.</p><dl>"
        for key, label in (
            ("autoPoints", "Estimated auto points per match"),
            ("teleopPoints", "Estimated teleop points per match"),
            ("totalPoints", "Estimated total points per match"),
            ("feedingRate", "Fuel per second while feeding"),
            ("totalBallsFed", "Fuel fed per match"),
            ("defenseEffectiveness", "Scout-rated defense effectiveness"),
        ):
            value = category.get(key)
            out += (
                "<div><dt>"
                + e(label)
                + "</dt><dd>"
                + e(value if type(value) in (int, float) else "Not available")
                + "</dd></div>"
            )
        out += "</dl>"
    except (LovatAPIError, ValueError, TypeError, AttributeError):
        out += "<p>Match scouting could not be loaded. Check the Lovat connection and try again.</p>"
    out += "</section>"
    from pit_connections_view import profile_pending, research_controls

    if can_edit:
        out += profile_pending(app, team, season)
    out += render_robot_media(app, team, season)
    from robot_research_discovery import RobotResearch

    research = RobotResearch(
        app.hardware, app.hardware.path.parent / "discovered_sources"
    )
    cached = research.cached(int(team), int(season))
    if can_edit:
        out += app.form(
            "hardware-discover",
            '<input type="hidden" name="team" value="'
            + e(team)
            + '"><input type="hidden" name="season" value="'
            + e(season)
            + '"><button type="submit">Find hardware research</button>',
        )
    if cached:
        out += '<section class="hardware-public-research"><h2>Published robot research</h2>'
        if not cached.get("sources"):
            out += "<p>No supported technical sources were listed in this team’s TBA robot-profile section.</p>"
        for source in cached.get("sources", []):
            out += (
                "<article><h3>"
                + e(source["title"])
                + '</h3><a href="'
                + e(source["url"])
                + '" target="_blank" rel="noopener noreferrer">Original technical source</a>'
            )
            for fact in source.get("findings", []):
                out += (
                    "<p><strong>"
                    + e(FIELDS[fact["field"]]["label"])
                    + ": "
                    + e(display_value(fact["value"]))
                    + "</strong><br>"
                    + e(fact["excerpt"])
                    + "</p>"
                )
            out += "</article>"
        if cached.get("errors"):
            out += "<p>Some linked sources could not be read.</p>"
        out += "</section>"
    if can_edit:
        out += research_controls(app, team, season)
    out += (
        '<details class="hardware-more-research"><summary>More research sources</summary>'
        + hardware_research(team, season)
        + "</details>"
    )
    out += '<div class="hardware-composition"><section class="hardware-observations"><h2>What we know</h2><dl class="hardware-facts">'
    for key, spec in FIELDS.items():
        fact = fields.get(key, {})
        status = fact.get("status", "unknown")
        reports = pit_answers(responses, PIT_HARDWARE_QUESTIONS.get(key, ""))
        out += (
            '<div data-hardware-status="'
            + e(status)
            + '"><dt>'
            + e(spec["label"])
            + "</dt>"
        )
        if status != "unknown" or not reports:
            out += (
                "<dd>"
                + e(display_value(fact.get("value")))
                + (
                    ""
                    if status == "unknown"
                    else '<span class="hardware-status">'
                    + e(
                        "Source-supported"
                        if status == "confirmed"
                        and fact.get("claims")
                        and all(
                            c.get("source", "").startswith("Published source: ")
                            for c in fact["claims"]
                            if c.get("status") == "confirmed"
                        )
                        else status_label(status)
                    )
                    + "</span>"
                )
                + "</dd>"
            )
        for value, event in reports:
            out += (
                "<dd>"
                + e(value)
                + ' <span class="hardware-status">Pit report · '
                + e(event)
                + " · not independently verified</span></dd>"
            )
        if len({value.casefold() for value, _ in reports}) > 1:
            out += '<p class="hardware-conflict">Pit reports differ; check each answer before relying on it.</p>'
        if status == "disputed":
            out += '<p class="hardware-conflict">Conflicting observations. Review the separate reports below; no value is treated as settled.</p>'
        if fact.get("claims"):
            out += "<details><summary>Sources and observations</summary><ul>"
            for claim in fact["claims"]:
                out += (
                    "<li><strong>"
                    + e(display_value(claim.get("value")))
                    + "</strong> · "
                    + e(status_label(claim.get("status", "unknown")))
                    + "<br>"
                    + e(claim.get("source", ""))
                    + "<br><span>"
                    + e(claim.get("observedAt", "Date unknown"))
                    + " · "
                    + e(claim.get("scout") or "Scout not recorded")
                    + "</span></li>"
                )
            out += "</ul></details>"
        out += "</div>"
    for label, question in PIT_ADDITIONAL_QUESTIONS:
        reports = pit_answers(responses, question)
        if not reports:
            continue
        out += "<div><dt>" + e(label) + "</dt>"
        for value, event in reports:
            out += (
                "<dd>"
                + e(value)
                + ' <span class="hardware-status">Pit report · '
                + e(event)
                + " · not independently verified</span></dd>"
            )
        if len({value.casefold() for value, _ in reports}) > 1:
            out += '<p class="hardware-conflict">Pit reports differ; check each answer before relying on it.</p>'
        out += "</div>"
    out += "</dl></section>"
    if can_edit:
        out += '<section class="hardware-editor"><h2>Add an observation</h2><p>Save one characteristic at a time. Each entry keeps its own source and date.</p>'
        form = (
            '<input type="hidden" name="team" value="'
            + e(team)
            + '"><input type="hidden" name="season" value="'
            + e(season)
            + '"><details class="hardware-observation-scope"><summary>Event-specific observation (optional)</summary><label>Observed event key<input name="event" maxlength="100" value="'
            + e(event_key)
            + '" placeholder="Leave blank for a year-wide observation"></label><p class="help">Use only when this observation belongs to a particular event. Existing event records remain separate in history.</p></details><label for="hardware-field">Characteristic</label><select id="hardware-field" name="field">'
        )
        form += (
            "".join(
                '<option value="' + e(key) + '">' + e(spec["label"]) + "</option>"
                for key, spec in FIELDS.items()
            )
            + "</select>"
        )
        form += (
            '<label for="hardware-value">Observed value</label><div id="hardware-value-control"><select id="hardware-value" name="value">'
            + "".join(
                '<option value="'
                + e(v)
                + '"'
                + (" selected" if v == "unknown" else "")
                + ">"
                + e(display_value(v))
                + "</option>"
                for v in FIELDS["mechanism"]["options"]
            )
            + '</select></div><p id="hardware-value-help" class="help">Choose Hybrid when both scoring mechanisms are verified. Unknown never means No.</p>'
        )
        form += '<label for="hardware-status">Verification</label><select name="status" id="hardware-status"><option value="unverified">Unverified — needs confirmation</option><option value="confirmed">Confirmed from the source</option><option value="disputed">Disputed — conflicting information</option></select>'
        form += (
            '<label for="hardware-source">Source</label><textarea id="hardware-source" name="source" rows="2" maxlength="2000" required placeholder="Pit observation, team explanation, document link, or video timestamp"></textarea><div class="hardware-editor-pair"><label>Observed date<input type="date" name="observed_at" value="'
            + date.today().isoformat()
            + '" required></label><label>Scout<input name="scout" maxlength="100" placeholder="Name or scout identifier"></label></div>'
        )
        form += '<details class="hardware-correction"><summary>Correct an earlier observation</summary><p>Select only a record you are correcting. Leave this blank to preserve both independent reports.</p><label for="hardware-supersedes">Earlier record</label><select id="hardware-supersedes" name="supersedes"><option value="">Independent observation</option>'
        for claim in profile.get("history", []):
            if claim.get("eventKey") == (event_key or None):
                form += (
                    '<option value="'
                    + e(claim["claimId"])
                    + '">'
                    + e(FIELDS.get(claim["field"], {}).get("label", claim["field"]))
                    + " · "
                    + e(display_value(claim.get("value")))
                    + " · "
                    + e(claim.get("observedAt", ""))
                    + "</option>"
                )
        form += '</select></details><button type="submit">Save observation</button><p class="help">Saving does not fetch scouting, change Lovat settings, or generate strategy.</p>'
        out += app.form("hardware-save", form) + "</section>"
    out += "</div>"
    history = profile.get("history", [])
    out += (
        '<details class="hardware-history"><summary>Observation history · '
        + str(len(history))
        + " records</summary><p>Earlier and event-specific records remain available. A later entry does not silently erase another report.</p><ol>"
    )
    for claim in history:
        out += (
            "<li><strong>"
            + e(FIELDS.get(claim["field"], {}).get("label", claim["field"]))
            + ": "
            + e(display_value(claim.get("value")))
            + "</strong><span>"
            + e(status_label(claim.get("status", "unknown")))
            + " · "
            + e(claim.get("observedAt", ""))
            + " · "
            + e(claim.get("eventKey") or "Season scope")
            + "</span><p>"
            + e(claim.get("source", ""))
            + "</p>"
        )
        if claim.get("supersedes"):
            out += "<p>Correction of an earlier observation; the earlier record is retained.</p>"
        out += "</li>"
    out += '</ol></details><details class="hardware-about"><summary>About hardware evidence</summary><p>Photos are reference material. Record the source and date for each hardware observation. Pit scouting is not used in this generated strategy; hardware facts are not yet included in AI requests.</p></details></section>'
    if not can_edit:
        return out
    specs = json.dumps(FIELDS).replace("<", "\\u003c")
    out += (
        '<script nonce="'
        + e(app.csrf)
        + '">(()=>{const specs='
        + specs
        + ';const field=document.getElementById("hardware-field");field.addEventListener("change",()=>{const spec=specs[field.value],box=document.getElementById("hardware-value-control");let input;if(spec.options){input=document.createElement("select");for(const value of spec.options){const option=document.createElement("option");option.value=value;option.selected=value==="unknown";option.textContent=value.replaceAll("-"," ");input.append(option);}}else{input=document.createElement("input");input.type=spec.type==="integer"?"number":"text";input.maxLength=2000;if(spec.type==="integer"){input.min="0";input.step="1";}input.placeholder="Leave blank for unknown";}input.id="hardware-value";input.name="value";box.replaceChildren(input);document.getElementById("hardware-value-help").textContent=spec.type==="integer"?"Verified capacity only. Zero is a value; blank remains unknown.":"Record only what your source supports. Blank or Unknown does not mean No.";});})();</script>'
    )
    return out
