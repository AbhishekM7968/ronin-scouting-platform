"""Purposeful SVG exhibits and accessible plain-text equivalents for verified facts."""

from html import escape
from competition_strategy_report import short_text


def e(value):
    return escape(str(value))


def number(value):
    return str(value) if value is not None else "Unavailable"


def prose(text):
    return e(short_text(text, 10000))


def team_button(team):
    return f'<button type="button" class="team-link" data-team="{int(team)}" aria-pressed="false">{int(team)}</button>'


def bar_plot(metric):
    """Fixed-size HTML labels remain readable while only the SVG marks scale."""
    facts = metric["facts"]
    values = [
        f["value"]
        for f in facts
        if type(f["value"]) in (int, float) and f["value"] >= 0
    ]
    peak = max(values + [1])
    out = (
        '<div class="comparison-plot" role="group" aria-label="'
        + e(metric["label"] + " · " + metric["unit"])
        + '">'
    )
    for alliance in ("red", "blue"):
        out += '<div class="plot-alliance"><h4>' + alliance.upper() + "</h4>"
        for fact in facts:
            if fact["alliance"] != alliance:
                continue
            value = fact["value"]
            valid = type(value) in (int, float) and value >= 0
            out += (
                '<div class="metric-row plot-team" data-team="'
                + str(fact["team"])
                + '"><strong>'
                + str(fact["team"])
                + "</strong>"
            )
            if valid:
                x = 8 + 404 * value / peak
                out += (
                    '<svg viewBox="0 0 420 24" preserveAspectRatio="none" role="img" aria-label="'
                    + e(str(fact["team"]) + ": " + str(value) + " " + metric["unit"])
                    + '"><line x1="8" x2="'
                    + str(x)
                    + '" y1="12" y2="12" class="bar '
                    + alliance
                    + '-mark"/><circle cx="'
                    + str(x)
                    + '" cy="12" r="4" class="'
                    + alliance
                    + '-dot"/></svg>'
                )
            else:
                out += '<span class="plot-unavailable">Unavailable</span>'
            out += (
                '<span class="metric-value">'
                + e(number(value) if valid else "—")
                + "</span></div>"
            )
        out += "</div>"
    return (
        out
        + '<div class="plot-scale"><span>0</span><span>'
        + e(peak)
        + " "
        + e(metric["unit"])
        + "</span></div></div>"
    )


def fact_list(facts):
    if not facts:
        return '<p class="help">No verified supporting metrics available.</p>'
    return (
        '<dl class="fact-list">'
        + "".join(
            "<div><dt>"
            + e(f["label"])
            + "</dt><dd>"
            + e(number(f["value"]))
            + " <small>"
            + e(f["unit"])
            + '</small></dd><span class="evidence-tag">'
            + ("Strategy cited" if f["cited"] else "Additional scouting context")
            + "</span></div>"
            for f in facts
        )
        + "</dl>"
    )


def coverage_label(row):
    return f"{number(row['matches'])} matches with reports / {number(row['identified'])} identified · {number(row['reports'])} reports · {row['state']}"


def range_plot(conflict):
    dots = conflict["observations"]
    lo = conflict["min"]
    hi = conflict["max"]
    if lo is None or hi is None:
        return (
            '<div class="rating-observations">'
            + "".join(
                "<p>Observation "
                + str(o["observation"])
                + " <strong>"
                + e(o["value"])
                + "</strong></p>"
                for o in dots
            )
            + '</div><p class="help">Separate subjective ratings. No performance range is calculated.</p>'
        )
    span = hi - lo if hi > lo else 1
    out = '<div class="separate-observations" role="group" aria-label="Separate conflicting observations; not a confidence interval">'
    for observation in dots:
        x = 40 + 560 * (observation["value"] - lo) / span
        out += (
            '<div class="observation-row"><span>Observation '
            + str(observation["observation"])
            + '</span><svg viewBox="0 0 680 36" class="range-plot" role="img" aria-label="Observation '
            + str(observation["observation"])
            + ": "
            + e(str(observation["value"]))
            + '"><line x1="40" x2="600" y1="18" y2="18" class="range-line"/><circle cx="'
            + str(x)
            + '" cy="18" r="7" class="observation-dot"/></svg><strong>'
            + e(observation["value"])
            + "</strong></div>"
        )
    return (
        out
        + '<div class="range-endpoints"><span>Min '
        + e(lo)
        + "</span><span>Max "
        + e(hi)
        + "</span></div></div>"
    )


def coverage_segment(row):
    """Literal part-to-whole coverage only; never an estimate of confidence."""
    found, total = row["matches"], row["identified"]
    if (
        type(found) is not int
        or type(total) is not int
        or not 0 <= found <= total
        or total == 0
    ):
        return '<p class="help">Coverage proportion unavailable.</p>'
    width = 300 * found / total
    return (
        '<svg class="coverage-segment" viewBox="0 0 300 10" preserveAspectRatio="none" role="img" aria-label="'
        + str(found)
        + " of "
        + str(total)
        + ' identified matches have reports; not confidence"><rect width="300" height="10" fill="var(--line)"/><rect width="'
        + str(width)
        + '" height="10" fill="var(--accent)"/></svg>'
    )


def robot_selector(robot):
    return (
        '<button type="button" class="robot-selector" data-robot-select="'
        + str(robot["team"])
        + '" data-team="'
        + str(robot["team"])
        + '" aria-pressed="false"><strong>'
        + str(robot["team"])
        + "</strong><span>"
        + ("Our robot" if robot["friendly"] else "Opponent")
        + "</span></button>"
    )


def report_observations(robot):
    out = (
        '<details class="robot-observations"><summary>Current-event report observations ('
        + str(len(robot["observations"]))
        + ')</summary><p class="help">Additional verified report context. Reports remain separate observations, not match averages.</p>'
    )
    for observation in robot["observations"]:
        out += (
            "<details><summary>"
            + e(observation["match"])
            + " · observation "
            + str(observation["observation"])
            + '</summary><dl class="observation-facts">'
        )
        for f in observation["facts"]:
            out += (
                "<div><dt>"
                + e(f["label"])
                + "</dt><dd>"
                + e(f["value"])
                + " <small>"
                + e(f["unit"])
                + "</small></dd></div>"
            )
        out += "</dl></details>"
    if not robot["observations"]:
        out += "<p>No verified observations available for these fields. This does not establish no capability.</p>"
    return out + "</details>"


def render_analysis(data):
    robots = data["robots"]
    out = '<div class="analysis-intro"><h2>The matchup workspace</h2><p>Select any robot to inspect its evidence, coverage and scout disagreements. Historical baselines and event observations remain separate.</p></div>'
    out += '<section class="matchup-cockpit" aria-label="Six-robot selector">'
    for alliance in ("red", "blue"):
        ours = alliance == data["ourAlliance"]
        out += (
            '<div class="cockpit-side '
            + alliance
            + '"><h3>'
            + alliance.upper()
            + " <span>"
            + ("OUR ALLIANCE" if ours else "OPPONENT ALLIANCE")
            + '</span></h3><div class="robot-selectors">'
        )
        out += (
            "".join(robot_selector(r) for r in robots if r["alliance"] == alliance)
            + "</div></div>"
        )
    out += "</section>"
    out += '<div class="mobile-widget-tabs" role="group" aria-label="Evidence workspace"><button type="button" data-widget="compare" aria-pressed="true">Compare</button><button type="button" data-widget="robot" aria-pressed="false">Robot</button><button type="button" data-widget="coverage" aria-pressed="false">Coverage</button><button type="button" data-widget="conflict" aria-pressed="false">Disputes</button></div>'
    out += '<div class="analysis-exhibits" data-mobile-panel="compare">'
    for metric in data["comparisons"]:
        out += (
            '<section class="analytical-exhibit"><h2>'
            + e(metric["label"])
            + '</h2><p class="unit-label">Historical baseline · '
            + e(metric["unit"])
            + "</p>"
            + bar_plot(metric)
            + "<details><summary>Source context / exact values</summary><ul>"
        )
        for fact in metric["facts"]:
            out += (
                "<li>"
                + team_button(fact["team"])
                + " "
                + e(number(fact["value"]))
                + " · "
                + ("Strategy cited" if fact["cited"] else "Additional scouting context")
                + "</li>"
            )
        out += "</ul></details></section>"
    out += '<section class="analytical-exhibit defense-context"><h2>Defense / role context</h2><p>Historical activity does not establish defensive effectiveness. Subjective ratings and role tendencies have different scales.</p>'
    for robot in robots:
        out += (
            "<details><summary>"
            + str(robot["team"])
            + " · role and rating context</summary><h3>Activity / role selection</h3>"
            + fact_list(robot["tendencies"])
            + "<h3>Subjective effectiveness</h3>"
            + fact_list([robot["defenseRating"]])
            + "</details>"
        )
    out += '</section></div><div class="analysis-rosters">'
    for friendly in (True, False):
        out += (
            "<section><h2>"
            + ("Our robots" if friendly else "Opponent robots")
            + '</h2><div class="robot-selectors">'
            + "".join(
                team_button(r["team"]) for r in robots if r["friendly"] == friendly
            )
            + "</div></section>"
        )
    out += '</div><div class="analysis-workbench">'
    out += '<section class="workspace-panel robot-inspector" data-mobile-panel="robot"><h2>Robot focus</h2><p class="help">Select any of the six teams above. Supporting facts are labeled by citation status.</p>'
    for r in robots:
        out += (
            '<article data-robot-panel="'
            + str(r["team"])
            + '"><header><h3>'
            + str(r["team"])
            + "</h3><span>"
            + e(r["alliance"].upper())
            + " · "
            + ("OUR ROBOT" if r["friendly"] else "OPPONENT")
            + "</span></header>"
        )
        if r["assignment"]:
            out += (
                '<p class="focus-role">'
                + prose(r["assignment"]["role"])
                + "</p><p>"
                + prose(r["assignment"]["reason"])
                + "</p>"
            )
        elif r["friendly"]:
            out += "<p>Assignment withheld pending evidence review.</p>"
        for t in r["threats"]:
            out += (
                "<p><strong>"
                + prose(t["threat"])
                + "</strong> "
                + prose(t["reason"])
                + "</p>"
            )
        if not r["friendly"] and not r["threats"]:
            out += "<p>No strategy-specific threat identified. Verified scouting context is available.</p>"
        out += (
            fact_list(r["facts"])
            + '<p class="profile-coverage">'
            + e(coverage_label(r["coverage"]))
            + "</p>"
        )
        for response in r["responses"]:
            out += (
                "<p><strong>Verified assignment: "
                + str(response["defender"])
                + " → "
                + str(response["target"])
                + "</strong> "
                + prose(response["reason"])
                + "</p>"
            )
        out += report_observations(r) + "</article>"
    out += '</section><section class="workspace-panel" data-mobile-panel="coverage"><h2>Scouting coverage</h2><p class="help">Matches are performances. Reports are separate observations—not a confidence score.</p><div class="coverage-table">'
    for r in robots:
        c = r["coverage"]
        out += (
            '<div class="coverage-line" data-team="'
            + str(r["team"])
            + '">'
            + team_button(r["team"])
            + "<p><strong>"
            + e(number(c["matches"]))
            + " / "
            + e(number(c["identified"]))
            + "</strong> matches with reports<br><span>"
            + e(number(c["reports"]))
            + " reports · "
            + e(c["state"])
            + " · "
            + e(number(c["unresolved"]))
            + " unresolved</span>"
            + coverage_segment(c)
            + "</p></div>"
        )
    out += '</div></section><section class="workspace-panel" data-mobile-panel="conflict"><h2>Scout disagreement</h2><p class="help">Selected robot · separate observations, no averaging. Ranges are not confidence intervals. Raw time units remain unconverted.</p>'
    for r in robots:
        out += (
            '<div data-robot-panel="'
            + str(r["team"])
            + '"><h3>'
            + str(r["team"])
            + " observations</h3>"
        )
        if not r["conflicts"]:
            out += "<p>No verified disagreements available for these fields. This does not establish scout consensus.</p>"
        else:
            out += (
                '<label for="conflict-'
                + str(r["team"])
                + '">Match / metric</label><select id="conflict-'
                + str(r["team"])
                + '" data-conflict-select="'
                + str(r["team"])
                + '">'
            )
            for i, c in enumerate(r["conflicts"]):
                out += (
                    '<option value="'
                    + str(i)
                    + '">'
                    + e(c["match"] + " · " + c["label"])
                    + "</option>"
                )
            out += "</select>"
            for i, c in enumerate(r["conflicts"]):
                out += (
                    '<div class="focused-conflict" data-conflict-team="'
                    + str(r["team"])
                    + '" data-conflict-index="'
                    + str(i)
                    + '"><h3>'
                    + e(c["match"] + " · " + c["label"])
                    + '</h3><p class="conflict-state">Scouts disagree</p><p class="unit-label">'
                    + e(c["unit"])
                    + " · "
                    + (
                        "Match cited in strategy"
                        if c["strategyMatch"]
                        else "Additional event context"
                    )
                    + "</p>"
                    + range_plot(c)
                    + "</div>"
                )
        out += "</div>"
    out += (
        '</section></div><details class="tactical-context"><summary>Auto / endgame responsibilities &amp; uncertainty</summary><div class="auto-endgame-grid"><section><h3>Autonomous plan</h3><p>'
        + prose(data["autoPlan"] or "Withheld pending evidence review.")
        + '</p><p class="help">Historical auto estimates are in Compare alliances; raw report auto points are in each robot’s current-event observations. Confirm routines and routes manually.</p></section><section><h3>Endgame plan</h3>'
    )
    end = data["endgame"]
    if end:
        out += (
            "<p>"
            + prose(end["plan"])
            + "</p><ul>"
            + "".join("<li>" + prose(v) + "</li>" for v in end["limitations"])
            + "</ul>"
        )
        for c in end["notAttempted"]:
            out += (
                "<p>"
                + str(c["team"])
                + " · "
                + e(c["value"])
                + "% NOT_ATTEMPTED <small>historical relevant observations/selections</small></p>"
            )
    else:
        out += "<p>Withheld pending evidence review.</p>"
    return (
        out
        + '<p class="help">Not attempted does not mean incapable. Confirm current climb capability.</p></section></div></details>'
    )


def render_alliance(data, friendly):
    """Three equally substantial roster panels; no new strategy or capability claims."""
    name = "Our alliance" if friendly else "Opponent alliance"
    color = (
        data["ourAlliance"]
        if friendly
        else ("blue" if data["ourAlliance"] == "red" else "red")
    )
    out = (
        '<div class="alliance-view"><header class="alliance-view-heading"><h2>'
        + name
        + '</h2><span class="roster-color '
        + color
        + '">'
        + color.upper()
        + "</span></header>"
    )
    out += (
        '<section class="alliance-plan-summary"><h3>'
        + ("Our plan" if friendly else "Opponent capabilities")
        + "</h3><p>"
        + prose(
            (data["teleopPlan"] or "Teleop plan withheld pending evidence review.")
            if friendly
            else "Inspect each opposing robot’s verified performance and observations. These facts do not establish their planned strategy."
        )
        + '</p></section><div class="alliance-robot-grid">'
    )
    for r in data["robots"]:
        if r["friendly"] != friendly:
            continue
        assignment = r["assignment"]
        out += (
            '<article class="alliance-robot" data-alliance-card="'
            + str(r["team"])
            + '" data-team="'
            + str(r["team"])
            + '"><header><h3>'
            + str(r["team"])
            + "</h3><span>"
            + e(r["coverage"]["state"])
            + "</span></header>"
        )
        if friendly:
            out += (
                "<h4>"
                + prose(assignment["role"] if assignment else "Assignment withheld")
                + '</h4><p class="role-explanation">'
                + prose(
                    assignment["reason"]
                    if assignment
                    else "No surviving verified role assignment. Confirm with the strategy lead before acting."
                )
                + "</p>"
            )
        else:
            out += "<h4>What to watch</h4>"
            for t in r["threats"]:
                out += (
                    '<p class="role-explanation"><strong>'
                    + prose(t["threat"])
                    + "</strong> "
                    + prose(t["reason"])
                    + "</p>"
                )
            if not r["threats"]:
                out += '<p class="role-explanation">No strategy-specific threat identified. Verified scouting context is available.</p>'
        if r["conflicts"]:
            labels = list(
                dict.fromkeys(c["label"] for c in r["conflicts"] if c["strategyMatch"])
            )
            out += (
                '<p class="robot-disagreement-note">Conflicting scout observations: '
                + e(", ".join(labels))
                + ". Inspect individual reports before relying on a disputed metric.</p>"
            )
        out += (
            '<button type="button" class="secondary scouting-link" data-team="'
            + str(r["team"])
            + '" data-open-scouting="'
            + str(r["team"])
            + '">View scouting</button>'
        )
        out += "<h4>Supporting historical facts</h4>" + fact_list(
            assignment["facts"] if friendly and assignment else r["facts"]
        )
        out += (
            '<details class="robot-depth"><summary>View scouting: observations, tendencies &amp; disputes</summary><details class="robot-tendencies"><summary>Historical role tendencies</summary><p class="help">Relevant observations/selections, not necessarily percentages of matches. Activity does not establish effectiveness.</p>'
            + fact_list(r["tendencies"])
            + "</details>"
        )
        if not friendly:
            out += "<h4>How to respond</h4>"
            for response in r["responses"]:
                out += (
                    "<p>"
                    + str(response["defender"])
                    + " → "
                    + str(response["target"])
                    + ": "
                    + prose(response["reason"])
                    + "</p>"
                )
            if not r["responses"]:
                out += "<p>No surviving robot-specific defensive assignment. Check the shared response below; do not invent a target or trigger.</p>"
        out += (
            '<h4>Scouting coverage</h4><p class="profile-coverage">'
            + e(coverage_label(r["coverage"]))
            + '</p><p class="help">'
            + e(number(r["coverage"]["unresolved"]))
            + " unresolved entries. Historical sampling is unknown."
            + (
                " Historical data unavailable."
                if r["coverage"]["historicalUnavailable"]
                else ""
            )
            + "</p>"
        )
        cited = r.get("citedObservations", [])
        if cited:
            out += (
                "<h4>Strategy-cited event observation</h4><p>"
                + e(cited[0]["match"])
                + " · observation "
                + str(cited[0]["observation"])
                + " · "
                + e(cited[0]["label"])
                + ": "
                + e(cited[0]["value"])
                + "</p>"
            )
        out += report_observations(r)
        out += (
            '<details class="alliance-disputes"><summary>Scout disagreements ('
            + str(len(r["conflicts"]))
            + ' metric comparisons)</summary><p class="help">Separate reports. No averages or confidence intervals; subjective ratings remain distinct observations.</p>'
        )
        for c in r["conflicts"]:
            out += (
                "<details><summary>"
                + e(c["match"] + " · " + c["label"])
                + '</summary><p class="unit-label">'
                + e(c["unit"])
                + " · "
                + (
                    "Match cited in strategy"
                    if c["strategyMatch"]
                    else "Additional event context"
                )
                + "</p>"
                + range_plot(c)
                + "</details>"
            )
        if not r["conflicts"]:
            out += "<p>No verified disagreements for these fields. This does not establish consensus.</p>"
        out += "</details></details></article>"
    out += "</div>"
    if not friendly:
        out += (
            '<section class="shared-response"><h3>Shared response / counterplay</h3><p>'
            + prose(
                data["defensePlan"]
                or "No surviving defensive plan. Do not infer assignments."
            )
            + "</p></section>"
        )
    return out + "</div>"
