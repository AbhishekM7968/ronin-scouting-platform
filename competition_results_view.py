"""Interactive Results presentation; no strategy inference, requests or writes."""

from decimal import Decimal
from html import escape
import math
import re
from pathlib import Path
from competition_strategy_report import short_text
from competition_analysis_view import coverage_segment, range_plot, report_observations


def e(value):
    return escape(str(value))


def text(value):
    return e(short_text(str(value), 1000))


def opponent_explanation(value):
    """Clarify a narrow wording pattern for display; saved model/audit text stays raw."""
    return re.sub(
        r"response beyond ([^.;]+) is unestablished\.",
        r"no separate response is specified beyond \1.",
        value,
    )


def team_control(team, label="", **attributes):
    attrs = " ".join(
        "data-" + key.replace("_", "-") + '="' + e(value) + '"'
        for key, value in attributes.items()
    )
    return (
        '<button type="button" class="robot-token" data-rteam="'
        + str(team)
        + '" aria-pressed="false" '
        + attrs
        + "><strong>"
        + str(team)
        + "</strong>"
        + ("<span>" + text(label) + "</span>" if label else "")
        + "</button>"
    )


def summary_for(robot, summaries):
    return next(
        (s for s in summaries if s["teamNumber"] == robot["team"]),
        {
            "teamNumber": robot["team"],
            "roleOrThreat": "Contribution needs confirmation.",
            "strengthSummary": "Calibrated capability summary is unavailable. Inspect verified scouting before acting.",
            "matchupContext": "No calibrated matchup interpretation available.",
            "whyItMatters": "Confirm the contribution with the strategy lead.",
            "tacticalResponse": "No additional tactical response established.",
            "keyMetrics": [],
            "uncertainties": ["Calibrated summary unavailable."],
        },
    )


def primary_teams(data):
    """Highlight only surviving assignments explicitly named primary scorer."""
    return {
        r["team"]
        for r in data["robots"]
        if data["teleopAvailable"]
        and r["friendly"]
        and r["assignment"]
        and re.search(r"\bprimary\s+scor(?:er|ing)\b", r["assignment"]["role"], re.I)
    }


def hero(brief, primary=()):
    out = '<section class="matchup-hero" aria-label="Interactive six-robot matchup"><svg class="field-identity" viewBox="0 0 1200 240" preserveAspectRatio="none" aria-hidden="true"><path d="M24 24H1176V216H24ZM24 120H1176M600 24V216M24 64H164V176H24M1176 64H1036V176H1176"/><circle cx="600" cy="120" r="48"/></svg>'
    for alliance in ("red", "blue"):
        if alliance == "blue":
            out += '<div class="versus-mark" aria-hidden="true">VS</div>'
        ours = brief["ourAlliance"] == alliance
        out += (
            '<div class="hero-roster '
            + alliance
            + '" data-ours="'
            + str(ours).lower()
            + '"><header><h2>'
            + alliance.upper()
            + "</h2><span>"
            + ("OUR ALLIANCE" if ours else "OPPONENT ALLIANCE")
            + '</span></header><div class="hero-robots">'
        )
        out += (
            "".join(
                team_control(
                    team,
                    "Primary scorer" if int(team) in primary else "Inspect robot",
                    hero="true",
                    primary_scorer=str(int(team) in primary).lower(),
                )
                for team in brief[alliance]
            )
            + "</div></div>"
        )
    return out + "</section>"


def metric_facts(metrics):
    out = '<p class="fact-origin">Historical scouting</p><dl class="capability-facts">'
    for metric in metrics[:3]:
        out += (
            "<div><dt>"
            + text(metric["label"])
            + '<span class="citation-mark" data-cited="'
            + str(metric["strategyCited"]).lower()
            + '" role="img" aria-label="'
            + (
                "Strategy cited"
                if metric["strategyCited"]
                else "Additional scouting context"
            )
            + '" title="'
            + (
                "Strategy cited"
                if metric["strategyCited"]
                else "Additional scouting context"
            )
            + '"></span></dt><dd>'
            + e(metric["value"])
            + "</dd><span>"
            + text(metric["unit"])
            + "</span></div>"
        )
    return out + "</dl>"


def dot_plot(metric, compact=False):
    facts = metric["facts"]
    values = [
        f["value"]
        for f in facts
        if type(f["value"]) in (int, float)
        and math.isfinite(f["value"])
        and f["value"] >= 0
    ]
    peak = max(values + [1])
    out = (
        '<div class="dot-exhibit'
        + (" compact" if compact else "")
        + '" role="group" aria-label="'
        + e(metric["label"] + " · " + metric["unit"])
        + '">'
    )
    for fact in facts:
        value = fact["value"]
        valid = type(value) in (int, float) and math.isfinite(value) and value >= 0
        out += (
            '<div class="dot-row '
            + fact["alliance"]
            + '" data-rmark="'
            + str(fact["team"])
            + '">'
            + team_control(fact["team"])
        )
        if valid:
            x = 12 + 376 * value / peak
            out += (
                '<svg viewBox="0 0 400 28" preserveAspectRatio="none" role="img" aria-label="'
                + e(str(value) + " " + metric["unit"])
                + '"><path d="M12 14H388" class="dot-axis"/><circle cx="'
                + str(x)
                + '" cy="14" r="6" class="data-dot"/></svg><strong>'
                + e(value)
                + "</strong>"
            )
        else:
            out += '<span class="missing-value">Unavailable</span><strong>—</strong>'
        out += "</div>"
    return (
        out
        + '<div class="dot-scale"><span>0</span><span>'
        + e(peak)
        + " "
        + text(metric["unit"])
        + "</span></div></div>"
    )


def pair_plot(robot, data):
    """Nearest supplied same-alliance scoring value; a chart comparison, not a target."""
    facts = data["comparisons"][0]["facts"]
    own = next((f for f in facts if f["team"] == robot["team"]), None)
    if not own or type(own["value"]) not in (int, float):
        return "<p>Scoring comparison unavailable.</p>"
    peers = [
        f
        for f in facts
        if f["team"] != robot["team"]
        and f["alliance"] == robot["alliance"]
        and type(f["value"]) in (int, float)
    ]
    if not peers:
        return "<p>Same-alliance scoring comparison unavailable.</p>"
    peer = min(peers, key=lambda f: abs(f["value"] - own["value"]))
    valid = [f["value"] for f in facts if type(f["value"]) in (int, float)]
    peak = max(valid + [1])
    x1 = 24 + 432 * own["value"] / peak
    x2 = 24 + 432 * peer["value"] / peak
    gap = abs(Decimal(str(own["value"])) - Decimal(str(peer["value"])))
    return (
        '<div class="pair-exhibit"><h4>Nearest same-alliance scoring value</h4><div class="pair-labels">'
        + team_control(own["team"])
        + "<span>"
        + e(own["value"])
        + " vs "
        + e(peer["value"])
        + "</span>"
        + team_control(peer["team"])
        + '</div><svg viewBox="0 0 480 48" role="img" aria-label="'
        + e(
            f"{own['team']}: {own['value']}; {peer['team']}: {peer['value']}; gap {gap} fuel/sec while actively scoring"
        )
        + '"><path d="M24 24H456" class="dot-axis"/><path d="M'
        + str(x1)
        + " 24H"
        + str(x2)
        + '" class="pair-join"/><circle cx="'
        + str(x1)
        + '" cy="24" r="7" class="pair-own"/><circle cx="'
        + str(x2)
        + '" cy="24" r="7" class="pair-peer"/></svg><p>Gap '
        + e(gap)
        + " fuel/sec while actively scoring. Historical baseline; no significance or capability threshold implied.</p></div>"
    )


def focus_workspace(data, summaries, scope, friendly=None):
    out = (
        '<section class="robot-focus-space" data-focus-scope="'
        + scope
        + '" aria-label="Robot inspection"><h2>'
        + ("Robot focus" if scope == "overview" else "Selected robot")
        + "</h2>"
    )
    for robot in data["robots"]:
        if friendly is not None and robot["friendly"] != friendly:
            continue
        summary = summary_for(robot, summaries)
        label = (
            "Opponent to watch · " + robot["alliance"].upper()
            if not robot["friendly"] and robot["threats"]
            else summary["roleOrThreat"]
        )
        explanation = (
            opponent_explanation(summary["whyItMatters"])
            if not robot["friendly"]
            else summary["whyItMatters"]
        )
        out += (
            '<article data-focus-team="'
            + str(robot["team"])
            + '"><header class="focus-identity '
            + robot["alliance"]
            + '"><h3>'
            + str(robot["team"])
            + "</h3><span>"
            + text(label)
            + "</span></header>"
        )
        if scope == "overview":
            out += '<p class="capability-sentence">' + text(explanation) + "</p>"
        out += metric_facts(summary["keyMetrics"])
        if scope != "overview":
            out += (
                "<details><summary>Capability interpretation</summary><p>"
                + text(summary["strengthSummary"])
                + "</p><p>"
                + text(summary["matchupContext"])
                + "</p></details>"
            )
            out += (
                '<div class="profile-story"><section><h3>'
                + ("Why this role fits" if robot["friendly"] else "Why it matters")
                + "</h3><p>"
                + text(summary["whyItMatters"])
                + "</p><h3>"
                + ("Responsibility" if robot["friendly"] else "Our supported response")
                + "</h3><p>"
                + text(summary["tacticalResponse"])
                + "</p></section><section>"
                + pair_plot(robot, data)
                + "<details><summary>Matchup interpretation</summary><p>"
                + text(summary["matchupContext"])
                + "</p></details></section></div>"
            )
        else:
            out += (
                "<details><summary>Contribution &amp; matchup context</summary><p>"
                + text(summary["whyItMatters"])
                + "</p><p>"
                + text(summary["matchupContext"])
                + "</p></details>"
            )
        material = [
            u for u in summary["uncertainties"] if u.startswith("Material disagreement")
        ]
        if material:
            out += '<p class="material-caution">Disputed evidence · keep the affected recommendation conditional.</p>'
        if scope != "overview":
            out += (
                '<details class="uncertainty-detail"><summary>Confirmations &amp; limits</summary><ul>'
                + "".join("<li>" + text(u) + "</li>" for u in summary["uncertainties"])
                + "</ul></details>"
            )
            out += '<details class="role-context"><summary>Defense / role context</summary><p>Role-selection tendencies describe activity, not effectiveness. Ratings are subjective and use a different scale.</p><dl class="capability-facts">'
            for fact in robot["tendencies"] + [robot["defenseRating"]]:
                if fact["value"] is not None:
                    out += (
                        "<div><dt>"
                        + text(fact["label"])
                        + "</dt><dd>"
                        + e(fact["value"])
                        + "</dd><span>"
                        + text(fact["unit"])
                        + "</span></div>"
                    )
            out += "</dl></details>"
            out += (
                '<details class="observation-depth"><summary>Current-event scouting</summary><p>'
                + text(
                    f"{robot['coverage']['state']} · {robot['coverage']['reports']} reports"
                )
                + "</p>"
                + coverage_segment(robot["coverage"])
                + report_observations(robot)
                + "</details>"
            )
        out += (
            '<button type="button" class="analysis-link" data-rteam="'
            + str(robot["team"])
            + '" data-rdeep="true">Inspect '
            + str(robot["team"])
            + ' in Analysis <span aria-hidden="true">↗</span></button></article>'
        )
    return out + "</section>"


def conditions(data):
    out = '<section class="condition-network"><h3>Adjust if…</h3>'
    if not data["adjustments"]:
        return (
            out
            + '<p class="quiet-state">No structured adjustment supplied in this saved strategy. Existing conditional language remains in the plan; confirm changes with the strategy lead.</p></section>'
        )
    for adjustment in data["adjustments"]:
        out += (
            '<details class="condition-node"><summary><span>IF</span>'
            + text(adjustment["condition"])
            + '</summary><div class="condition-response"><svg viewBox="0 0 24 32" aria-hidden="true"><path d="M12 0V28M5 21L12 28L19 21"/></svg><p><strong>THEN</strong>'
            + text(adjustment["response"])
            + "</p></div></details>"
        )
    return out + "</section>"


def contribution_icon(treatment):
    # Assigned-role symbols, never measured capability or a proposed field route.
    drawing = {
        "scoring": '<circle cx="16" cy="16" r="10"/><circle cx="16" cy="16" r="4"/>',
        "feeding": '<path d="M4 10H26M20 4L26 10L20 16M4 23H26M20 17L26 23L20 29"/>',
        "utility": '<rect x="4" y="4" width="9" height="9"/><rect x="19" y="19" width="9" height="9"/><path d="M19 8H26V13M6 19V26H13"/>',
    }[treatment]
    return (
        '<svg class="contribution-icon" viewBox="0 0 32 32" aria-hidden="true">'
        + drawing
        + "</svg>"
    )


def phase_responsibilities(brief, data, primary):
    """A responsibility diagram, never robot positions, paths or inferred tactics."""
    out = '<div class="phase-responsibilities" aria-label="Robot responsibilities, not field positions">'
    for robot in (r for r in data["robots"] if r["friendly"]):
        assignment = robot["assignment"] if data["teleopAvailable"] else None
        role = assignment["role"] if assignment else "Assignment withheld"
        out += (
            '<article class="responsibility-row" data-rmark="'
            + str(robot["team"])
            + '" data-primary-scorer="'
            + str(robot["team"] in primary).lower()
            + '">'
            + team_control(
                robot["team"], primary_scorer=str(robot["team"] in primary).lower()
            )
            + "<div><h3>"
            + text(role)
            + "</h3><p>"
            + text(
                assignment["reason"]
                if assignment
                else "Confirm this robot’s job with the strategy lead."
            )
            + "</p></div></article>"
        )
    return out + "</div>"


def alliance_rows(data, summaries, friendly):
    primary = primary_teams(data)
    out = '<div class="assignment-rows">'
    for robot in (r for r in data["robots"] if r["friendly"] == friendly):
        summary = summary_for(robot, summaries)
        assignment = robot["assignment"] if data["teleopAvailable"] else None
        role = (
            (assignment["role"] if assignment else "Assignment withheld")
            if friendly
            else (
                robot["threats"][0]["threat"]
                if robot["threats"]
                else "Additional scouting context"
            )
        )
        reason = (
            (
                assignment["reason"]
                if assignment
                else "Confirm the assignment with the strategy lead."
            )
            if friendly
            else (
                robot["threats"][0]["reason"]
                if robot["threats"]
                else summary["strengthSummary"]
            )
        )
        out += (
            '<article class="assignment-row" data-rmark="'
            + str(robot["team"])
            + '" data-primary-scorer="'
            + str(robot["team"] in primary).lower()
            + '">'
            + team_control(
                robot["team"], primary_scorer=str(robot["team"] in primary).lower()
            )
            + '<div class="assignment-copy"><h3>'
            + text(role)
            + "</h3><p>"
            + text(reason)
            + "</p>"
        )
        if not friendly:
            out += (
                "<details><summary>Our plan for this opponent</summary><p>"
                + text(summary["tacticalResponse"])
                + "</p></details>"
            )
        c = robot["coverage"]
        out += (
            '<p class="assignment-coverage">Event scouting: '
            + text(c["matches"] if c["matches"] is not None else "Unknown")
            + " matches · "
            + text(c["reports"] if c["reports"] is not None else "Unknown")
            + " reports · "
            + text(c["state"])
            + '</p></div><div class="assignment-metrics">'
            + metric_facts(summary["keyMetrics"][:2])
            + '</div><button type="button" class="inspect-assignment" data-rteam="'
            + str(robot["team"])
            + '" data-rdeep="true">Inspect '
            + str(robot["team"])
            + "</button></article>"
        )
    return out + "</div>"


def overview(brief, data, summaries):
    primary = primary_teams(data)
    out = (
        hero(brief, primary)
        + '<div class="overview-command"><section class="match-plan"><header><h2>'
        + text(brief["ourAlliance"].title())
        + '’s match plan</h2><div class="plan-switch" role="group" aria-label="Strategy state">'
    )
    for key, label in (
        ("auto", "Auto"),
        ("teleop", "Primary teleop"),
        ("endgame", "Endgame"),
    ):
        out += (
            '<button type="button" data-rplan="'
            + key
            + '" aria-pressed="'
            + str(key == "teleop").lower()
            + '">'
            + label
            + "</button>"
        )
    out += "</div></header>"
    plans = {
        "auto": data["autoPlan"],
        "teleop": data["teleopPlan"] if data["teleopAvailable"] else None,
        "endgame": (
            data["endgame"]["plan"] + " " + " ".join(data["endgame"]["limitations"])
        )
        if data["endgame"]
        else None,
    }
    for key, plan in plans.items():
        if key == "teleop" and plan:
            plan = "\n".join(
                line
                for line in plan.splitlines()
                if not re.fullmatch(r"IF: ([^\n]+?) THEN: ([^\n]+)", line.strip())
            )
        out += (
            '<section class="plan-instruction" data-rplan-panel="'
            + key
            + '"><h3>'
            + {
                "auto": "Autonomous coordination",
                "teleop": "Primary teleop plan",
                "endgame": "Endgame & confirmation",
            }[key]
            + "</h3><p>"
            + text(
                plan
                or "Withheld pending evidence review. Confirm with the strategy lead."
            )
            + "</p>"
        )
        if key == "teleop":
            out += phase_responsibilities(brief, data, primary)
        else:
            out += (
                '<div class="phase-lineup">'
                + "".join(
                    team_control(
                        r["team"],
                        "Confirm routine" if key == "auto" else "Confirm endgame plan",
                    )
                    for r in data["robots"]
                    if r["friendly"]
                )
                + "</div>"
            )
        out += "</section>"
    if re.search(r"2026", brief.get("match", "")):
        out += (
            '<details class="field-reference"><summary>2026 field reference</summary>'
            + Path(__file__)
            .with_name("web_assets")
            .joinpath("rebuilt_field_reference.svg")
            .read_text()
            + "<p>Field reference only. No robot positions, starting points or routes were supplied.</p></details>"
        )
    out += (
        conditions(data)
        + '</section><aside class="overview-inspection">'
        + focus_workspace(data, summaries, "overview")
    )
    out += (
        '<details class="critical-decisions" open><summary>Before the match <span>'
        + str(len(brief["checkBeforeMatch"]))
        + " checks</span></summary><ul>"
        + "".join("<li>" + text(c) + "</li>" for c in brief["checkBeforeMatch"])
        + "</ul>"
    )
    if brief["warnings"]:
        out += (
            '<details class="decision-caution" open><summary>Scouting warnings</summary><ul>'
            + "".join("<li>" + text(w) + "</li>" for w in brief["warnings"])
            + '</ul><button type="button" data-rdisputes="'
            + str(
                next(
                    (
                        s["teamNumber"]
                        for s in summaries
                        if any(
                            u.startswith("Material disagreement")
                            for u in s["uncertainties"]
                        )
                    ),
                    brief["ourRoles"][0]["teamNumber"]
                    if brief["ourRoles"]
                    else brief["red"][0],
                )
            )
            + '">Inspect observations</button></details>'
        )
    out += (
        '</details></aside></div><section class="contribution-space"><h2>Our robots · strength → role → purpose</h2>'
        + alliance_rows(data, summaries, True)
        + '</section><section class="matchup-snapshot"><h2>Compare the six robots</h2><p>Past scouting · one shared scale per metric. These are measurements, not predicted match scores.</p><div class="snapshot-switch" role="group" aria-label="Snapshot metric">'
    )
    for i, metric in enumerate(data["comparisons"]):
        out += (
            '<button type="button" data-rmetric="'
            + str(i)
            + '" aria-pressed="'
            + str(i == 0).lower()
            + '">'
            + text(
                {"scoring": "Scoring", "auto": "Auto", "feeding": "Feeding"}[
                    metric["key"]
                ]
            )
            + "</button>"
        )
    out += "</div>"
    for i, metric in enumerate(data["comparisons"]):
        out += (
            '<section data-rmetric-panel="'
            + str(i)
            + '"><p class="unit-label">Historical · '
            + text(metric["unit"])
            + "</p>"
            + dot_plot(metric, True)
            + "</section>"
        )
    return out + "</section>"


def alliance_workspace(data, summaries, friendly):
    robots = [r for r in data["robots"] if r["friendly"] == friendly]
    color = (
        data["ourAlliance"]
        if friendly
        else ("blue" if data["ourAlliance"] == "red" else "red")
    )
    out = (
        '<div class="alliance-studio"><header><h2>'
        + ("Our alliance" if friendly else "Opponent alliance")
        + "</h2><p>"
        + (
            "Each robot’s job, the scouting behind it, and what to confirm."
            if friendly
            else "What they can do, why it matters, and what our plan says about them."
        )
        + "</p></header>"
        + alliance_rows(data, summaries, friendly)
        + '<div class="studio-selectors '
        + color
        + '" aria-label="'
        + ("Our" if friendly else "Opponent")
        + ' robot selector">'
    )
    out += (
        "".join(
            team_control(
                r["team"],
                "Inspect contribution",
                roster="our" if friendly else "opponent",
            )
            for r in robots
        )
        + "</div>"
    )
    return (
        out
        + focus_workspace(data, summaries, "our" if friendly else "opponent", friendly)
        + "</div>"
    )


def disputes(data):
    out = '<section class="dispute-studio" data-focus-scope="disputes"><h2>Separate scout observations</h2><p>Per-match reports are separate observations. No averaging or confidence intervals.</p>'
    for robot in data["robots"]:
        out += (
            '<div data-focus-team="'
            + str(robot["team"])
            + '" class="dispute-focus"><h3>'
            + str(robot["team"])
            + " · scout disagreement</h3>"
        )
        if robot["conflicts"]:
            out += (
                '<label for="rdispute-'
                + str(robot["team"])
                + '">Match / metric</label><select id="rdispute-'
                + str(robot["team"])
                + '" data-rdispute-picker>'
            )
            for i, c in enumerate(robot["conflicts"]):
                out += (
                    '<option value="'
                    + str(i)
                    + '">'
                    + text(c["match"] + " · " + c["label"])
                    + "</option>"
                )
            out += "</select>"
            for i, c in enumerate(robot["conflicts"]):
                out += (
                    '<section data-rdispute-index="'
                    + str(i)
                    + '"><h4>'
                    + text(c["match"] + " · " + c["label"])
                    + "</h4><p>"
                    + text(c["unit"])
                    + "</p>"
                    + range_plot(c)
                    + "</section>"
                )
        else:
            out += "<p>No verified disagreements available for these fields. This does not establish scout consensus.</p>"
        out += "</div>"
    return out + "</section>"


def analysis_workspace(data, summaries):
    out = '<div class="visual-analysis"><header><h2>Read the matchup</h2><p>Historical comparisons stay separate from event observations. No alliance totals or capability scores.</p></header><div class="analysis-four">'
    for metric in data["comparisons"]:
        out += (
            '<section class="analysis-figure"><h3>'
            + text(metric["label"])
            + '</h3><p class="unit-label">'
            + text(metric["unit"])
            + "</p>"
            + dot_plot(metric)
            + "</section>"
        )
    out += '<section class="coverage-figure"><h3>Scouting coverage</h3><p>Matches with reports / identified matches. Not confidence.</p>'
    for robot in data["robots"]:
        c = robot["coverage"]
        out += (
            '<div class="coverage-row">'
            + team_control(robot["team"])
            + "<div><strong>"
            + text(c["matches"] if c["matches"] is not None else "Unknown")
            + " / "
            + text(c["identified"] if c["identified"] is not None else "Unknown")
            + "</strong>"
            + coverage_segment(c)
            + "<span>"
            + text(c["reports"] if c["reports"] is not None else "Unknown")
            + " reports · "
            + text(c["state"])
            + " · "
            + text(c["unresolved"] if c["unresolved"] is not None else "Unknown")
            + " unresolved</span></div></div>"
        )
    out += (
        '</section></div><section class="analysis-team-rail" aria-label="Six-robot analysis selector">'
        + "".join(
            team_control(r["team"], r["alliance"].upper()) for r in data["robots"]
        )
        + '</section><div class="analysis-focus-grid">'
        + focus_workspace(data, summaries, "analysis")
        + disputes(data)
        + "</div>"
    )
    return out + "</div>"
