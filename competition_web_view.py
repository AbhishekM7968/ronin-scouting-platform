"""Ronin field briefing presentation. No networking or strategy decisions."""

from html import escape
from app_navigation import app_navigation, NAVIGATION_STYLE
import json
import base64
from pathlib import Path
from competition_web_backend import preflight_summary
from competition_analysis_view import render_analysis, render_alliance
from competition_overview_view import render_overview
from competition_results_view import overview, alliance_workspace, analysis_workspace
from competition_setup_view import event_picker, match_picker, selected_match_workspace
from event_catalog import EVENTS
from competition_review_view import (
    disclosure_button,
    workflow_steps,
    operation_feedback,
    request_review,
)

STYLE = (Path(__file__).with_name("competition_web.css")).read_text()
STYLE += (Path(__file__).with_name("competition_results.css")).read_text()
STYLE += (Path(__file__).with_name("hardware_ui.css")).read_text()
for weight, name in [(400, "Barlow-Regular.ttf"), (600, "Barlow-SemiBold.ttf")]:
    font = base64.b64encode(
        (Path(__file__).parent / "web_assets" / name).read_bytes()
    ).decode()
    STYLE += f"@font-face{{font-family:Barlow;src:url(data:font/ttf;base64,{font}) format('truetype');font-weight:{weight};font-display:swap}}"

STYLE += NAVIGATION_STYLE

RESULTS_SCRIPT = (Path(__file__).with_name("competition_results.js")).read_text()

SCRIPT = """document.querySelectorAll('form').forEach(form=>{
 const paid=form.querySelector('[name=consent]'); const button=form.querySelector('button[type=submit]');
 if(paid){const updateApproval=()=>{button.disabled=!paid.checked||button.dataset.credentialReady==='false';const hint=form.querySelector('[data-approval-hint]');if(hint&&button.dataset.credentialReady!=='false')hint.textContent=paid.checked?'Ready to submit one paid request.':'Check the approval box to enable generation.';};updateApproval();paid.addEventListener('change',updateApproval);}
 form.addEventListener('submit',event=>{
  if(document.body.dataset.busy){event.preventDefault();return;}
  document.body.dataset.busy='true';form.setAttribute('aria-busy','true');
  const action=form.querySelector('[name=action]').value;
  if(action==='prepare'){
   const panel=document.querySelector('.prepare-panel');if(panel)panel.dataset.preparing='true';
   const loading=document.querySelector('.preparation-loading');if(loading)loading.hidden=false;
  }
  const status=document.getElementById('operation-status');status.hidden=false;
  const messages={
   'refresh-events':['Refreshing the event list','No paid call or settings change.','Reading event names and dates from Lovat.'],
   new:['Starting a new match','Saved runs remain available in Past runs.','Returning to event selection. No API call is made.'],
   generate:['Generating your match strategy','One paid request is being submitted. Wait for the result; do not resubmit.','The response will be checked against the supplied evidence before Results appears. No automatic retry.'],
   prepare:['Preparing scouting and preflight','No paid call has started. This can take several minutes.','This step retrieves historical and current-event scouting for six robots, builds the request and measures its input.'],
   load:['Loading the event schedule','No paid call has started.','Waiting for match assignments from Lovat.'],
   select:['Opening your matchup','No paid call has started.','Confirm all six robots and choose the alliance you want to plan for.']
  };
  const copy=messages[action]||messages.select;
  document.getElementById('operation-title').textContent=copy[0];
  document.getElementById('operation-message').textContent=copy[1];
  document.getElementById('operation-detail').textContent=copy[2];
  const began=Date.now();
  setInterval(()=>{const seconds=Math.floor((Date.now()-began)/1000);document.getElementById('operation-elapsed').textContent=seconds<60?seconds+'s elapsed':Math.floor(seconds/60)+'m '+seconds%60+'s elapsed';},1000);
  if(action==='generate'){document.querySelectorAll('[data-workflow-step]').forEach(step=>{const active=step.dataset.workflowStep==='3';step.dataset.stepState=active?'current':'complete';if(active)step.setAttribute('aria-current','step');else step.removeAttribute('aria-current');});}
  status.scrollIntoView({block:'center',behavior:'instant'});
  document.querySelectorAll('button[type=submit]').forEach(b=>b.disabled=true);
 });
 });
document.querySelectorAll('details').forEach((panel,index)=>{
 const summary=panel.querySelector(':scope > summary');if(!summary)return;
 let button=panel.previousElementSibling;
 if(!button?.matches('[data-disclosure]')){
  button=document.createElement('button');button.type='button';button.className='workflow-toggle secondary';
  button.dataset.disclosure='';button.append(document.createTextNode(summary.textContent.trim()));
  const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');
  const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d','m9 5 7 7-7 7');icon.append(path);button.append(icon);
  panel.before(button);
 }
 panel.id=panel.id||'workflow-disclosure-'+index;button.setAttribute('aria-controls',panel.id);
 summary.hidden=true;
 button.hidden=false;button.setAttribute('aria-expanded',String(panel.open));
 button.addEventListener('click',()=>{panel.open=!panel.open;button.setAttribute('aria-expanded',String(panel.open));});
 panel.addEventListener('toggle',()=>button.setAttribute('aria-expanded',String(panel.open)));
});
const tabs=Array.from(document.querySelectorAll('[data-mode]'));
function showMode(mode){
 document.body.dataset.resultsMode=mode;
 tabs.forEach(t=>{const chosen=t.dataset.mode===mode;t.setAttribute('aria-selected',String(chosen));t.tabIndex=chosen?0:-1;});
 document.querySelectorAll('[data-mode-panel]').forEach(p=>p.hidden=p.dataset.modePanel!==mode);
}
function activateMode(mode){showMode(mode);document.getElementById(mode+'-panel')?.scrollIntoView({block:'start'});}
if(tabs.length){showMode('brief');tabs.forEach((t,i)=>{t.addEventListener('click',()=>activateMode(t.dataset.mode));t.addEventListener('keydown',event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();const index=event.key==='Home'?0:event.key==='End'?tabs.length-1:(i+(event.key==='ArrowLeft'?-1:1)+tabs.length)%tabs.length;const next=tabs[index];next.focus();activateMode(next.dataset.mode);}});});}
const modeBar=document.querySelector('.mode-bar');
if(modeBar){const sizeBar=()=>document.documentElement.style.setProperty('--mode-bar-height',modeBar.getBoundingClientRect().height+'px');sizeBar();if(window.ResizeObserver)new ResizeObserver(sizeBar).observe(modeBar);}
const metricButtons=Array.from(document.querySelectorAll('[data-metric]'));
function metricView(key){metricButtons.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.metric===key)));document.querySelectorAll('[data-metric-panel]').forEach(p=>p.hidden=p.dataset.metricPanel!==key);}
if(metricButtons.length){metricView('0');metricButtons.forEach(b=>b.addEventListener('click',()=>metricView(b.dataset.metric)));}
function widgetView(key){
 document.querySelectorAll('[data-widget]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.widget===key)));
 document.querySelectorAll('[data-mobile-panel]').forEach(p=>p.classList.toggle('mobile-active',p.dataset.mobilePanel===key));
}
if(document.querySelector('[data-mobile-panel]')){
 document.body.classList.add('interactive-workspace');widgetView('compare');
 document.querySelectorAll('[data-widget]').forEach(b=>b.addEventListener('click',()=>widgetView(b.dataset.widget)));
}
function selectRobot(team){
 document.querySelectorAll('[data-team]').forEach(n=>{const active=n.dataset.team===team;n.classList.toggle('team-highlight',active);if(n.tagName==='BUTTON')n.setAttribute('aria-pressed',String(active));});
 document.querySelectorAll('[data-robot-panel]').forEach(p=>p.hidden=p.dataset.robotPanel!==team);
}
const firstRobot=document.querySelector('[data-robot-select]');
if(firstRobot)selectRobot(firstRobot.dataset.robotSelect);
document.querySelectorAll('button[data-team]').forEach(b=>b.addEventListener('click',()=>{
 selectRobot(b.dataset.team);
 if(window.matchMedia('(max-width:760px)').matches){
  const parentPane=b.closest('[data-mobile-panel]');
  const current=document.querySelector('[data-widget][aria-pressed=true]')?.dataset.widget;
  const key=parentPane?.dataset.mobilePanel||(b.closest('.matchup-cockpit')&&current==='conflict'?'conflict':'robot');
  widgetView(key);document.querySelector('[data-mobile-panel="'+key+'"]')?.scrollIntoView({block:'start'});
 }
}));
document.querySelectorAll('[data-open-scouting]').forEach(button=>button.addEventListener('click',()=>{activateMode('analysis');selectRobot(button.dataset.openScouting);widgetView('robot');document.querySelector('.robot-inspector')?.scrollIntoView({block:'start'});}));
document.querySelectorAll('[data-conflict-select]').forEach(select=>{
 const show=()=>document.querySelectorAll('[data-conflict-team]').forEach(p=>{if(p.dataset.conflictTeam===select.dataset.conflictSelect)p.hidden=p.dataset.conflictIndex!==select.value;});
 select.addEventListener('change',show);show();
});
const eventSearch=document.getElementById('event-search');
let catalogSeason='all';
function filterEvents(){
 const query=eventSearch?.value.toLocaleLowerCase().trim()||'';let visible=0;
 document.querySelectorAll('[data-event-search]').forEach(row=>{row.hidden=!row.dataset.eventSearch.toLocaleLowerCase().includes(query)||(catalogSeason!=='all'&&row.dataset.eventYear!==catalogSeason);if(!row.hidden)visible++;});
 document.getElementById('event-search-empty').hidden=visible>0;
}
if(eventSearch)eventSearch.addEventListener('input',filterEvents);
document.querySelectorAll('[data-season]').forEach(button=>button.addEventListener('click',()=>{
 catalogSeason=button.dataset.season;document.querySelectorAll('[data-season]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));filterEvents();
}));
document.querySelectorAll('[data-match-filter]').forEach(button=>button.addEventListener('click',()=>{
 const filter=button.dataset.matchFilter;let visible=0;
 document.querySelectorAll('[data-match-state]').forEach(row=>{row.hidden=filter==='ronin'?row.dataset.matchRonin!=='true':filter!=='all'&&row.dataset.matchState!==filter;if(!row.hidden)visible++;});
 document.querySelectorAll('[data-match-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
 document.getElementById('match-filter-empty').hidden=visible>0;
}));
const matchSelect=document.querySelector('[data-select-match]');
if(matchSelect)matchSelect.addEventListener('change',()=>{if(matchSelect.value)matchSelect.form.requestSubmit();});
const allianceSelect=document.getElementById('alliance');
if(allianceSelect)allianceSelect.addEventListener('change',()=>{
 document.querySelectorAll('.selected-match .ours').forEach(n=>n.remove());
 const label=document.querySelector('.selected-match .'+allianceSelect.value+' .alliance-label');
 if(label){const mark=document.createElement('span');mark.className='ours';mark.textContent='OUR ALLIANCE';label.appendChild(mark);}
});
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload();});"""


def e(value):
    return escape(str(value))


def alliances(red, blue, ours=None, inspect_coverage=False):
    out = '<div class="alliances">'
    for name, teams in [("red", red), ("blue", blue)]:
        out += f'<section class="alliance {name}" aria-label="{name} alliance"><div class="alliance-label">{name.upper()}'
        if ours == name:
            out += ' <span class="ours">OUR ALLIANCE</span>'
        out += '</div><div class="team-numbers team-bubbles">'
        for team in teams:
            if inspect_coverage:
                out += (
                    '<a class="team-bubble" href="#coverage-team-'
                    + e(team)
                    + '" aria-label="View scouting coverage for team '
                    + e(team)
                    + '">'
                    + e(team)
                    + "</a>"
                )
            else:
                out += '<span class="team-bubble">' + e(team) + "</span>"
        out += "</div></section>"
    return out + "</div>"


def result_view(data, details, include_audit=True):
    out = '<section class="briefing" aria-labelledby="plan-title"><h2 id="plan-title">Drive team quick plan</h2>'
    out += '<dl class="phases">'
    for label, key in [
        ("Auto", "auto"),
        ("Early Teleop", "earlyTeleop"),
        ("Mid Match", "midMatch"),
        ("Final Phase", "finalPhase"),
    ]:
        out += f'<div class="phase phase-{key}"><dt>{label}</dt><dd>{e(data["quickPlan"][key])}</dd></div>'
    out += "</dl></section>"
    if data["warnings"]:
        out += (
            '<aside class="warning" aria-label="Strategy warnings"><h2>Warnings</h2><ul>'
            + "".join("<li>" + e(w) + "</li>" for w in data["warnings"])
            + "</ul></aside>"
        )
    out += '<div class="support"><section class="roles-panel"><h2>Our roles</h2><dl class="roles">'
    for role in data["ourRoles"]:
        out += f"<div><dt>{e(role['teamNumber'])}</dt><dd>{e(role['role'])}</dd></div>"
    out += '</dl></section><section class="watch-panel"><h2>Opponent watch</h2><ul class="watch">'
    out += (
        "".join(
            f"<li><strong>{e(t['teamNumber'])}</strong> {e(t['threat'])}</li>"
            for t in data["opponentWatch"]
        )
        or "<li>No verified threat summary; check detailed report.</li>"
    )
    out += '</ul></section><section class="checks-panel"><h2>Check before match</h2><ul class="checks">'
    out += (
        "".join("<li>" + e(c) + "</li>" for c in data["checkBeforeMatch"])
        or "<li>Review detailed report for manual checks.</li>"
    )
    out += "</ul></section></div>"
    return out + (audit_view(details) if include_audit else "")


def audit_view(details):
    out = ""
    out += '<details class="audit"><summary>Evidence &amp; detailed report</summary><p>Verification checks source facts, not tactical correctness.</p><h3>Verification status</h3>'
    out += (
        "<ul>"
        + "".join("<li>" + e(w) + "</li>" for w in details["verificationWarnings"])
        + "</ul>"
        if details["verificationWarnings"]
        else "<p>No evidence verification warnings.</p>"
    )
    out += (
        "<h3>Current-event coverage</h3><pre>"
        + e(json.dumps(details["coverage"], indent=2))
        + "</pre><h3>Full audit report</h3><pre>"
        + e(details["report"])
        + "</pre></details>"
    )
    return out


# Confirmed project event names; presentation only, never an API filter or lookup.
TOURNAMENT_NAMES = {event["key"]: event["heading"] for event in EVENTS}


def tournament_heading(title, key, catalog=None):
    """Replace only a leading known key, preserving match/rematch wording exactly."""
    name = catalog.name(key) if catalog else TOURNAMENT_NAMES.get(key)
    if name == key:
        name = None
    if name and (
        title == key or title.startswith(key + " ") or title.startswith(key + " ·")
    ):
        return name + title[len(key) :]
    return title


def workstation_header(title, data):
    out = (
        '<div class="mode-bar workstation-header"><div class="command-heading"><div class="persistent-context"><h1>'
        + e(title)
        + "</h1><span>OUR ALLIANCE · "
        + e(data["ourAlliance"].upper())
        + '</span></div><button type="button" class="audit-trigger" data-raudit><span class="audit-long">Source audit</span><span class="audit-short">Audit</span> ↗</button></div><div class="mode-tabs" role="tablist" aria-label="Results mode">'
    )
    for key, label in (
        ("brief", "Overview"),
        ("our", "Our Alliance"),
        ("opponent", "Opponent Alliance"),
        ("analysis", "Analysis"),
    ):
        out += (
            '<button type="button" id="tab-'
            + key
            + '" role="tab" aria-selected="'
            + str(key == "brief").lower()
            + '" aria-controls="'
            + key
            + '-panel" data-mode="'
            + key
            + '">'
            + label
            + "</button>"
        )
    out += '</div><div class="compact-matchup" hidden>'
    for color in ("red", "blue"):
        out += '<div class="' + color + '"><span>' + color.upper() + "</span>"
        for team in data[color]:
            out += (
                '<button type="button" data-rteam="'
                + e(team)
                + '">'
                + e(team)
                + "</button>"
            )
        out += "</div>"
    return out + "</div></div>"


def render_page(app):
    b = app.backend
    review = preflight_summary(b.prepared) if b.prepared else None
    ours = (
        b.result["ourAlliance"] if b.result else review["alliance"] if review else None
    )
    if ours is None and b.selected:
        ours = (
            "red"
            if 7447 in b.selected["red"]
            else "blue"
            if 7447 in b.selected["blue"]
            else None
        )
    title = (
        b.result["match"]
        if b.result
        else review["match"]
        if review
        else f"{b.event} · " + b.selected.get("label", f"QM{b.selected['number']}")
        if b.selected
        else b.event or "Prepare your match"
    )
    title = tournament_heading(title, b.event, app.catalog)
    if b.event and not b.selected and not b.result and not review:
        title = app.catalog.name(b.event)
    if review and b.selected:
        title = (
            app.catalog.title(b.event)
            + " · "
            + b.selected.get("label", "QM" + str(b.selected["number"]))
        )
    opening = not b.result and not review and not b.event
    workstation = bool(b.result and b.details.get("analysis"))
    selected_state = bool(b.selected and b.event and not b.result and not review)
    body = (
        '<a class="skip" href="#main">Skip to match briefing</a><header class="brand"><a href="/" aria-label="Ronin field strategy home">RONIN <span>7447</span></a><div class="session-controls">'
        + (
            ""
            if getattr(app, "preview_only", False)
            else app.form(
                "new", '<button type="submit" class="secondary">New match</button>'
            )
        )
        + '</div></header><main id="main">'
        + app_navigation("strategy", getattr(app, "access_role", None))
    )
    if not workstation and not selected_state:
        body += (
            '<div class="context'
            + (" opening-context" if opening else "")
            + '"><h1>'
            + ("Prepare the next match" if opening else e(title))
            + "</h1></div>"
        )
    if review and b.selected:
        body += (
            '<p class="review-context-note">'
            + (
                "Hypothetical rematch · uses information available now, including this match and later scouting."
                if b.selected["finished"]
                else "Selected matchup · confirm schedule status before use."
            )
            + "</p>"
        )
    if "OPENAI_API_KEY is missing" in app.message:
        body += '<aside class="credential-recovery"><h2>Configure your OpenAI key locally</h2><p>No paid request was made. Add OPENAI_API_KEY to .env on this computer, restart the app, then select and prepare the match again. Never paste the key into the browser or chat.</p></aside>'
    if b.result and not workstation:
        body += alliances(b.result["red"], b.result["blue"], ours)
    elif b.selected and (review or not b.event):
        body += alliances(
            b.selected["red"], b.selected["blue"], ours, inspect_coverage=bool(review)
        )
    if app.message:
        body += '<p class="notice" role="status">' + e(app.message) + "</p>"
    if not getattr(app, "preview_only", False):
        body += workflow_steps(b)
    body += operation_feedback()
    if b.result:
        if workstation:
            body += workstation_header(title, b.result)
            data = b.details["analysis"]
            summaries = b.details.get("summaries", [])
            panels = {
                "brief": overview(b.result, data, summaries),
                "our": alliance_workspace(data, summaries, True),
                "opponent": alliance_workspace(data, summaries, False),
                "analysis": analysis_workspace(data, summaries),
            }
            from hardware_web_view import hardware_panel
            import sqlite3
            import re

            season_match = re.match(r"(20[0-9]{2})", b.event or "")
            hardware_season = int(season_match[1]) if season_match else None
            if hardware_season is not None and hasattr(app, "hardware"):
                for key, color in (
                    ("our", b.result["ourAlliance"]),
                    ("opponent", "blue" if b.result["ourAlliance"] == "red" else "red"),
                ):
                    panels[key] += (
                        '<section class="alliance-hardware"><h2>Pit scouting · hardware</h2><p>Current pit profiles. These observations were not used to generate this strategy.</p>'
                    )
                    for team in b.result[color]:
                        try:
                            panels[key] += hardware_panel(
                                app, int(team), hardware_season, b.event
                            )
                        except (sqlite3.Error, OSError, ValueError):
                            panels[key] += (
                                "<p>Hardware profile unavailable for "
                                + e(team)
                                + ". The saved strategy is unchanged.</p>"
                            )
                    panels[key] += "</section>"
            for key, contents in panels.items():
                body += (
                    '<div id="'
                    + key
                    + '-panel" role="tabpanel" tabindex="0" aria-labelledby="tab-'
                    + key
                    + '" data-mode-panel="'
                    + key
                    + '">'
                    + contents
                    + "</div>"
                )
            body += (
                '<details id="source-audit" class="source-audit"><summary>Source audit / technical details</summary><p>Verification checks source facts, not tactical correctness.</p>'
                + audit_view(b.details)
                + "</details>"
            )
        else:
            body += result_view(b.result, b.details)
    if not getattr(app, "preview_only", False):
        if b.result or review:
            body += (
                disclosure_button("Change event or match")
                + '<details class="setup"><summary>Change event or match</summary>'
            )
        else:
            body += '<section class="setup-workspace">'
        if selected_state:
            body += selected_match_workspace(app, ours)
        if b.event:
            body += match_picker(app, show_preview=not selected_state)
        if b.selected and not selected_state:
            body += (
                '<section class="prepare-stage"><h2>Bring in the scouting</h2><p>Confirm our alliance, then prepare the evidence and cost review.</p>'
                + app.form(
                    "prepare",
                    '<label for="alliance">Our alliance</label><select id="alliance" name="alliance"><option value="red" '
                    + ("selected" if ours == "red" else "")
                    + '>RED alliance</option><option value="blue" '
                    + ("selected" if ours == "blue" else "")
                    + '>BLUE alliance</option></select><details class="technical"><summary>Preparation settings</summary><label for="budget">Input-token budget</label><input id="budget" name="budget" type="number" value="200000" min="1" required></details><button type="submit">Prepare strategy request</button><p class="help">Fetch scouting and review the request before payment. Allow several minutes.</p>',
                )
                + "</section>"
            )
        if b.event:
            body += (
                disclosure_button("Choose another event")
                + '<details class="change-event"><summary>Choose another event</summary>'
                + event_picker(app)
                + "</details>"
            )
        else:
            body += event_picker(app)
        body += "</details>" if b.result or review else "</section>"
    if review:
        body += request_review(app, review)
    body += "</main>"
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Ronin · Field strategy</title><style>'
        + STYLE
        + '</style></head><body class="'
        + (
            "results-workstation"
            if workstation
            else "match-atlas"
            + (
                " selected-preparation"
                if selected_state
                else " preflight-review"
                if review
                else ""
            )
        )
        + '">'
        + body
        + '<script nonce="'
        + app.csrf
        + '">'
        + SCRIPT
        + RESULTS_SCRIPT
        + "</script></body></html>"
    ).encode()
