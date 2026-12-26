"""Request-review presentation only; never retrieves data or submits a paid call."""

from html import escape
import json
import os
from event_catalog import event_name


def disclosure_button(label):
    """JS upgrades native details to a button; no-JS retains the native summary."""
    return (
        '<button type="button" class="workflow-toggle secondary" data-disclosure hidden '
        'aria-expanded="false">'
        + escape(label)
        + '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg></button>'
    )


def workflow_steps(backend):
    current = (
        3 if backend.result else 2 if backend.prepared else 1 if backend.selected else 0
    )
    labels = ("Event & match", "Prepare scouting", "Review request", "Strategy result")
    out = '<ol class="request-workflow" aria-label="Strategy workflow">'
    for index, label in enumerate(labels):
        state = (
            "complete"
            if index < current
            else "current"
            if index == current
            else "pending"
        )
        out += (
            f'<li data-workflow-step="{index}" data-step-state="{state}"'
            + (' aria-current="step"' if index == current else "")
            + f"><span>{index + 1}</span>{label}</li>"
        )
    return out + "</ol>"


def operation_feedback():
    return (
        '<section id="operation-status" class="operation-feedback" role="status" aria-live="polite" hidden>'
        '<div class="operation-heading"><h2 id="operation-title">Working on your match</h2>'
        '<span id="operation-elapsed">Just started</span></div>'
        '<p id="operation-message">No paid call has started.</p>'
        '<div class="operation-track"><progress aria-label="Waiting for the server result"></progress><span class="operation-sweep" aria-hidden="true"></span></div>'
        '<p id="operation-detail" class="help"></p>'
        '<p class="operation-expectation">Keep this page open. Progress is not reported by the server; '
        "this indicator stays active until the response arrives.</p></section>"
    )


def request_review(app, review):
    """Presence is configuration status, never proof of valid account or credits."""
    prepared = app.backend.prepared
    key = os.getenv("OPENAI_API_KEY", "").strip()
    ready = bool(key and key != "your_openai_api_key_here")
    allowed = getattr(app, "can_generate", True)
    paid_disabled = getattr(app, "paid_disabled", False)
    allowed = allowed and not paid_disabled
    evidence_ready = True
    if prepared.get("package"):
        from match_readiness import assess_readiness

        assessment = assess_readiness(prepared)
        evidence_ready = not assessment["blockPaid"]
    else:
        assessment = None
    e = lambda value: escape(str(value))
    out = '<section class="review request-review" aria-labelledby="review-title"><header class="review-heading"><div><h2 id="review-title">Review your strategy request</h2><p>Check all six robots, then approve one paid generation.</p></div></header>'
    if assessment:
        out += (
            '<p class="readiness-status"><strong>Scouting readiness: '
            + e(assessment["status"])
            + "</strong></p>"
        )
        out += (
            "<details><summary>Readiness findings and collection time</summary><p>"
            + e(assessment.get("collectedAtUtc") or "Collection time not recorded")
            + " · "
            + e(assessment["freshnessNote"])
            + "</p>"
            + "".join(
                "<p><strong>"
                + e(row["teamNumber"])
                + "</strong>: "
                + e(" ".join(row["messages"]) or "Usable scouting evidence available.")
                + "</p>"
                for row in assessment["teams"]
            )
            + "</details>"
        )
    out += '<h3 class="coverage-title">Scouting for all six robots</h3><p class="review-explainer">These counts describe available scouting, not robot performance. Several scouts can report the same match. Partial means some coverage is unresolved.</p>'
    snapshot = review.get("sourceSnapshot")
    source_details = '<details class="source-definitions"><summary>Sources and coverage definitions</summary><p>Usable metrics means at least one known metric has a valid value; zero counts as a value. Report listings alone do not establish capability. A populated timeline does not prove its events are valid.</p>'
    if snapshot:
        keys = snapshot["before"]["tournamentKeys"]
        source_details += (
            "<p><strong>Historical sources:</strong> "
            + (
                ", ".join(e(event_name(key)) + " (" + e(key) + ")" for key in keys)
                if keys
                else "Empty selection; coverage unknown"
            )
            + ". Selection matched before and after retrieval. This does not prove complete coverage or live freshness.</p>"
        )
    else:
        out += '<p class="coverage-limitation">Source selection was not recorded for this saved request. Prepare again to capture it.</p>'
    source_details += "</details>"
    out += '<div class="review-workspace"><div class="review-evidence"><div class="review-alliance-coverage">'
    for color in ("red", "blue"):
        out += f'<section class="coverage-alliance {color}" aria-label="{color} scouting coverage"><ul>'
        for team in review[color]:
            item = review["coverage"][team]
            counts = item["counts"]

            def count(name):
                value = counts.get(name)
                return e(value) if value is not None else "Unknown"

            out += (
                '<li id="coverage-team-'
                + e(team)
                + '" tabindex="-1"><div><strong class="coverage-team-bubble">'
                + e(team)
                + '</strong><span class="coverage-side">'
                + color.upper()
                + (" · OUR ALLIANCE" if review["alliance"] == color else "")
                + '</span><span class="coverage-state" data-state="'
                + e(item["state"])
                + '">'
                + e(
                    {
                        "available": "Data available",
                        "partial": "Data available · gaps",
                        "missing": "No usable event data",
                        "unavailable": "Could not load data",
                        "notRequested": "Not loaded",
                    }.get(item["state"], item["state"])
                )
                + "</span></div>"
            )
            out += (
                '<p class="coverage-summary"><strong>'
                + count("retainedReportObjects")
                + " scout reports</strong><span>across "
                + count("matchesWithReports")
                + " matches</span></p>"
            )
            out += '<dl class="coverage-facts">'
            for name, label in (
                ("reportsWithUsableMetrics", "Reports containing usable metrics"),
                ("reportsWithPopulatedTimelines", "Reports containing timeline data"),
            ):
                value, total = counts.get(name), counts.get("retainedReportObjects")
                amount = (
                    count(name) + " of " + count("retainedReportObjects")
                    if type(value) is int and type(total) is int
                    else "Unknown"
                )
                out += "<div><dt>" + label + "</dt><dd>" + amount + "</dd></div>"
            out += "</dl>"
            unresolved = counts.get("unresolvedMatchEntries")
            empty_matches = counts.get("entriesWithConfirmedEmptyReports")
            if empty_matches:
                out += (
                    '<p class="coverage-limitation">'
                    + e(empty_matches)
                    + " matches have no returned scout reports. Other available scouting is still included.</p>"
                )
            if item["state"] == "missing":
                out += '<p class="coverage-limitation">No usable scouting for this event. Any available past scouting is kept.</p>'
            if unresolved:
                out += (
                    '<p class="coverage-limitation">'
                    + e(unresolved)
                    + " unresolved schedule entries — scouting coverage unknown.</p>"
                )
            elif item["state"] == "partial":
                out += '<p class="coverage-limitation">Some report content is missing or has retrieval warnings.</p>'
            elif item["state"] == "available":
                out += '<p class="coverage-note">Coverage shown for retrieved data only.</p>'
            out += "</li>"
        out += "</ul></section>"
    out += "</div></div>"
    extra_details = (
        source_details
        + '<details class="review-cautions"><summary>All warnings and limitations ('
        + str(len(review["warnings"]))
        + ')</summary><ul class="review-warnings">'
        + "".join("<li>" + e(w) + "</li>" for w in review["warnings"])
        + "</ul></details>"
    )
    extra_details += (
        '<details class="technical"><summary>Token estimate &amp; coverage details</summary><p>'
        + str(review["tokens"])
        + " approximate input tokens; "
        + str(review["bytes"])
        + " input bytes. Maximum "
        + e(prepared["request"]["max_output_tokens"])
        + " output tokens.</p><p>Conservative allowance includes cache-write pricing. Actual usage and billing may differ. Populated timelines are not proof of valid events; see evidence verification.</p><pre>"
        + e(
            json.dumps(
                {"coverage": review["coverage"], "sourceSnapshot": snapshot}, indent=2
            )
        )
        + "</pre></details>"
    )
    out += (
        '<aside class="generation-station" aria-labelledby="generation-title"><h3 id="generation-title">Generate this match strategy</h3><p>One GPT-5.6 Terra strategy request for <strong>'
        + e(review["alliance"].upper())
        + ' alliance</strong>.</p><div class="cost-review"><span>Estimated allowance</span><strong>$'
        + f"{review['costAllowanceUSD']:.3f}"
        + "</strong><p>Not a guaranteed spending cap. Actual token usage determines billing.</p></div>"
    )
    if paid_disabled:
        out += '<div class="credential-status"><strong>AI generation is disabled for staging.</strong><p>You can review scouting data; no paid strategy request can be sent.</p></div>'
    else:
        out += (
            '<div class="credential-status" data-credential-ready="'
            + str(ready).lower()
            + '"><strong>OpenAI key: '
            + ("configured" if ready else "not configured")
            + "</strong><p>"
            + (
                "Loaded on the server only. Account access and billing have not been tested."
                if ready
                else "Ask an administrator to configure the server key. Never enter a key in this page."
            )
            + "</p></div>"
        )
    controls = (
        '<input type="hidden" name="request" value="'
        + e(prepared["requestSha256"])
        + '"><label class="consent"><input type="checkbox" name="consent" value="yes" required><span>I approve one paid call for this request.</span></label>'
    )
    if not allowed or not evidence_ready:
        out += (
            '<p role="status">'
            + (
                "AI generation is disabled for staging."
                if paid_disabled
                else "Paid generation is not authorized for this member."
                if not allowed
                else "No usable scouting evidence. Inspect sources before preparing a paid request."
            )
            + "</p>"
        )
    controls += (
        '<button type="submit" class="generate" data-credential-ready="'
        + str(ready and allowed and evidence_ready).lower()
        + '"'
        + ("" if ready and allowed and evidence_ready else " disabled")
        + '>Generate Strategy</button><p class="help" data-approval-hint>'
        + (
            "Check the approval box to enable generation."
            if ready
            else "Generation is unavailable until the server key is configured."
        )
        + '</p><p class="generation-boundary">One submission. No automatic retry. The returned strategy is evidence-checked before display.</p><noscript><p>JavaScript is unavailable. Required consent and server payment protections remain active; wait for navigation after submitting.</p></noscript>'
    )
    out += (
        app.form("generate", controls)
        + '</aside></div><div class="review-extra-details">'
        + extra_details
        + "</div></section>"
    )
    return out
