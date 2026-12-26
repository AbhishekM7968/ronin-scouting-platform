"""Decision-first overview of surviving strategy; no inferred roles or triggers."""

from html import escape
import re
from competition_analysis_view import fact_list, bar_plot
from competition_strategy_report import short_text


def e(text):
    return escape(short_text(str(text), 10000))


def plan_section(title, text, css=""):
    return (
        '<section class="decision-section '
        + css
        + '"><h2>'
        + e(title)
        + "</h2><p>"
        + e(text or "Withheld pending evidence review.")
        + "</p></section>"
    )


def robot_strength(robot):
    assignment = robot["assignment"]
    out = (
        '<article class="strength-summary '
        + robot["alliance"]
        + '" data-team="'
        + str(robot["team"])
        + '"><header><h3>'
        + str(robot["team"])
        + "</h3><span>"
        + e(assignment["role"] if assignment else "Assignment withheld")
        + "</span></header>"
    )
    out += (
        "<p>"
        + e(
            assignment["reason"]
            if assignment
            else "Confirm the role with the strategy lead; evidence review did not retain an assignment."
        )
        + "</p>"
    )
    out += (
        '<p class="help">Supporting historical facts · broader aggregate baseline</p>'
    )
    out += fact_list(assignment["facts"] if assignment else robot["facts"])
    cited = robot.get("citedObservations", [])
    if cited:
        observation = cited[0]
        out += (
            '<p class="event-observation"><strong>Strategy-cited event report:</strong> '
            + e(observation["match"])
            + " · observation "
            + str(observation["observation"])
            + " · "
            + e(observation["label"])
            + ": "
            + e(observation["value"])
            + "</p>"
        )
    relevant = [c for c in robot["conflicts"] if c["strategyMatch"]]
    if relevant:
        out += (
            '<p class="local-uncertainty">Scouts disagree on '
            + e(
                ", ".join(
                    dict.fromkeys(
                        {
                            "Autonomous points": "auto",
                            "Total points": "scoring",
                            "Contact-defense time": "defense",
                            "Total defense time": "defense",
                            "Defense effectiveness": "defense",
                        }.get(c["label"], c["label"].lower())
                        for c in relevant
                    )
                )
            )
            + ". Keep affected decisions conditional.</p>"
        )
    return out + "</article>"


def render_overview(brief, data):
    out = '<div class="decision-overview"><div class="opening-decisions">'
    out += plan_section("Auto", data["autoPlan"])
    end = data["endgame"]
    out += plan_section(
        "Endgame", (end["plan"] + " " + " ".join(end["limitations"])) if end else None
    )
    out += "</div>" + plan_section(
        "Our alliance plan", data["alliancePlan"], "alliance-intent"
    )
    out += '<section class="teammate-strengths"><h2>Teammate strengths</h2><div class="strength-grid">'
    out += (
        "".join(robot_strength(r) for r in data["robots"] if r["friendly"])
        + "</div></section>"
    )
    default_plan = "\n".join(
        line
        for line in (data["teleopPlan"] or "").splitlines()
        if not re.fullmatch(r"IF: ([^\n]+?) THEN: ([^\n]+)", line.strip())
    )
    out += '<div class="tactical-decisions">' + plan_section(
        "Primary teleop plan",
        (
            default_plan
            or "No separate default plan supplied. Review the supported adjustments."
        )
        if data["teleopAvailable"]
        else None,
    )
    out += '<section class="decision-section adjustments"><h2>Adjust if…</h2>'
    if data["adjustments"]:
        out += (
            "<dl>"
            + "".join(
                "<div><dt>If "
                + e(a["condition"])
                + "</dt><dd>→ "
                + e(a["response"])
                + "</dd></div>"
                for a in data["adjustments"]
            )
            + "</dl>"
        )
    else:
        out += "<p>No supported tactical adjustment specified. Confirm changes with the strategy lead.</p>"
    out += '</section></div><div class="response-decisions"><section class="decision-section"><h2>Opponent response</h2>'
    for robot in data["robots"]:
        if robot["friendly"]:
            continue
        out += '<div class="opponent-summary"><h3>' + str(robot["team"]) + "</h3>"
        out += (
            "".join(
                "<p><strong>" + e(t["threat"]) + "</strong> " + e(t["reason"]) + "</p>"
                for t in robot["threats"]
            )
            if robot["threats"]
            else "<p>No strategy-specific threat identified. Verified scouting context is available in Opponent Alliance.</p>"
        )
        out += "</div>"
    out += (
        "<p>"
        + e(
            data["defensePlan"]
            if data["teleopAvailable"] and data["defensePlan"]
            else "No supported defensive assignment available."
        )
        + "</p></section>"
    )
    out += (
        '<section class="decision-section before-match"><h2>Before the match</h2><ul>'
    )
    out += "".join(
        "<li>" + e(t) + "</li>"
        for t in dict.fromkeys(brief["checkBeforeMatch"] + brief["warnings"])
    )
    out += '</ul></section></div><section class="at-glance"><h2>Matchup at a glance</h2><p class="help">Historical baselines. One shared scale per metric; no summed alliance score.</p><div class="glance-grid">'
    for metric in data["comparisons"]:
        out += (
            "<section><h3>"
            + e(metric["label"])
            + '</h3><p class="unit-label">'
            + e(metric["unit"])
            + "</p>"
            + bar_plot(metric)
            + "</section>"
        )
    return out + "</div></section></div>"
