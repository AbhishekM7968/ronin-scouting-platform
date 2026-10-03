# Phase 6A: Lovat current-event discovery

This is an isolated discovery step. No Phase 5 retrieval, normalization, payload,
strategy, or report behavior has changed. No live Lovat or OpenAI requests were
made during this implementation. Existing successful live category/breakdown
retrieval is user-reported prior verification. Phase 6A.1 observations below now
verify that dashboard source selection affects these responses, but do not
establish how selection is stored or written.

## Evidence and status

- **VERIFIED**: supported by an actual request/response or the user's explicitly
  confirmed prior live test. State the scope of that evidence.
- **NOT VERIFIED**: request, response, or interpretation still needs inspection.
- **NOT AVAILABLE**: use only when confirmed unavailable by Lovat documentation
  or sufficiently specific evidence. An unknown route, missing field, empty
  response, or failed request alone does not prove unavailability.

| Feature | Verified? | Endpoint/request | Event-filter mechanism | Returned fields | Notes / limitations |
| --- | --- | --- | --- | --- | --- |
| Existing category aggregates | VERIFIED | GET `/v1/analysis/category/team/{team_number}` | Not established by this request | Previously observed: totalPoints, autoPoints, teleopPoints, accuracy, fuelPerSecond, driverAbility, defenseEffectiveness, feedingRate, etc. | Prior successful live tests; selected-source aggregation, weighting, and denominators are not established here. Fields may be absent. |
| Existing breakdown distributions | VERIFIED | GET `/v1/analysis/breakdown/team/{team_number}` | Not established by this request | Previously observed: robotRole, autoClimb, climbResult, beached, disrupts, feederType, fieldTraversal, intakeType, scoresWhileMoving | Prior successful live tests; do not assume category and breakdown share sampling or aggregation rules. |
| Event-specific category data | VERIFIED | Same category URL for Team 7447 | Dashboard selection affects response; mechanism NOT VERIFIED | ALL: historical values; Beach Blitz only: all zeros (user-confirmed live observation) | Verifies selection-dependent behavior only, not a programmatic event filter or sample coverage. |
| Event-specific breakdown data | VERIFIED | Same breakdown URL for Team 7447 | Dashboard selection affects response; mechanism NOT VERIFIED | ALL: distributions; Beach Blitz only: {} | Saved HTTP 200 samples corroborate user-confirmed selection context. |
| Tournament-source read route observed | VERIFIED | GET `/v1/manager/settings/tournamentsource` | Read semantics and returned schema NOT VERIFIED | No saved response for this route yet | User observed the GET in Network; dedicated read-only inspector added. |
| Tournament-source write mechanism | VERIFIED | POST `/v1/manager/settings/tournamentsource` | Captured JSON payload: `{"tournaments":["2026cabl"]}` | HTTP 200 OK | Observed dashboard Save action on 2026-10-02; no programmatic setter implemented. Scope and ALL payload remain NOT VERIFIED. |
| Observed flag request | NOT VERIFIED | Observed shape: GET `/v1/analysis/flag/team/{team_number}?tournamentKey=...&flags=...` | tournamentKey appears in observed URL | Response not inspected | Route shape was observed, but exact flags values and filtering semantics are unknown. Do not execute this placeholder. |
| Match-level scouting records and match identifiers | NOT VERIFIED | Unknown; inspect match/history view | Unknown | Match number, match ID, team/event IDs unknown | Check whether records are per match, per scout submission, or already aggregated. |
| Scout notes | NOT VERIFIED | Unknown; inspect notes view | Unknown | Note text, match association, author and timestamp unknown | Notes may contain private information; review before sharing samples. |
| Sample counts / observation quality | NOT VERIFIED | No count field verified in this discovery | Unknown | Counts, missingness and denominator semantics unknown | A distribution percentage does not establish sample size. Distinguish match counts from scout observations. |
| Update timestamps | NOT VERIFIED | Unknown | Unknown | Submission/update/aggregation timestamp fields unknown | Utility capturedAtUtc is local capture time, not a Lovat update timestamp. |
| Auto-path information | NOT VERIFIED | Unknown; inspect auto-path view if available | Unknown | Coordinates, image references or path records unknown | Do not infer a path from auto scoring or autoClimb. |
| Refresh / update behavior | NOT VERIFIED | Requires repeated observation of a verified request | Must keep source selection fixed | No measured freshness/delay | A successful GET or changed response alone cannot establish immediate ingestion or a guaranteed delay. |

No feature is currently labeled NOT AVAILABLE. Beach Blitz key `2026cabl` was
previously observed by the user. It is not used as a default or automatically
added to any request. The user's intended pre-event context is historical data
from all available tournaments; no actual event-occurrence state is inferred
from the date or hard-coded into this utility.

## Browser workflow: establish the actual requests

1. Open Lovat in Chrome and sign in normally. Open **DevTools → Network**, select
   **Fetch/XHR**, enable **Preserve log**, and filter for `api.lovat.app`. Clear
   the log before each comparison. Optionally disable the browser cache while
   DevTools is open; this does not disable server-side aggregation caches.
2. Select **all historical tournaments / all available sources**, open **Team
   Lookup**, and choose a team with known data. Open averaged/category stats,
   breakdowns, notes, individual match/history, and auto-path views if available.
3. For each request, record its method, exact **Request URL**, status, query
   parameter names/values, and response field names. Note which UI action
   triggered it. Inspect both Headers (General/Query String Parameters) and
   Preview/Response. Never copy Authorization, Cookie, or a full cURL/HAR export.
4. Change the source selection to **2026 Beach Blitz only** (or another single
   tournament with known records), keep the same team, and repeat each view.
   Record exact URLs and responses again. Look for tournamentKey or another
   actual identifier; do not manufacture a parameter that is absent.
5. Observe source-selection requests too. If the data URL stays the same,
   account/server selection state or caching may be involved. An unchanged URL
   is not proof of an unfiltered response. This utility only replays GET URLs;
   it cannot reproduce an unobserved POST, body, special header, or selection
   mutation. Record non-secret method/body/header names for review instead.
6. For notes/history requests, identify actual field paths for event ID, team,
   match number/ID, observation ID, note, count and timestamps. Record missing
   fields as unknown. Check pagination/cursors: one response may not be the full
   event. Only follow actual observed requests; do not invent pagination.
7. To investigate freshness, use a legitimate new scout submission (not a fake
   scouting record). Record its known submission time, keep team/source filters
   fixed, and manually refresh the same verified views/requests. Record when the
   match record, category aggregate, and breakdown each change. Compare sample
   counts when available. Repeat before generalizing; document polling interval,
   caching, permissions and any aggregation delay as limitations. No automated
   polling or scouting writes are performed by this utility.

An empty Beach Blitz response may mean no scouting yet, unavailable data,
permissions, or a different filter interpretation. It does not prove the
endpoint is unavailable. Use an event with known records as a control.

## Isolated inspector

Run from the project directory with the existing virtual environment. The token
comes from environment / local `.env`; never place it in a command or request URL.

Known routes (these do not establish event scoping):

```bash
.venv/bin/python inspect_lovat_event_data.py --team 7447 --kind category --label historical-category
.venv/bin/python inspect_lovat_event_data.py --team 7447 --kind breakdown --label historical-breakdown
```

For a newly observed **GET** request:

```bash
.venv/bin/python inspect_lovat_event_data.py --request --label event-category
```

At the hidden prompt paste only the exact URL from DevTools → Headers → General
→ Request URL, or its exact `/v1/...` path and query. Input is hidden to avoid
accidentally displaying copied credentials. Do not paste placeholders, headers,
cURL commands, or URLs containing tokens. The utility validates the origin,
rejects credential-like query keys, follows no redirects, makes one GET without
retries, and never enumerates routes. Origin validation cannot prove a custom
endpoint is documented or previously observed: that is the user's responsibility.

Successful samples are saved to ignored `discovery/samples/` with unique timestamped
filenames. The terminal shows HTTP status, top-level keys and sanitized JSON.
Failures show status or a safe message without response bodies/headers. Save
metadata includes the exact non-secret request URL, local capture time, status,
and response. Credential fields and recognized/known secret strings are redacted;
other values are neither recalculated nor normalized. Redaction can affect field
names or values, so samples are sanitized evidence, not byte-exact archival copies.
Do not place secret values in sample labels.

To compare two saved samples without making a request (replace the filenames):

```bash
.venv/bin/python inspect_lovat_event_data.py --compare discovery/samples/FIRST.json discovery/samples/SECOND.json
```

Comparison reports paths/types found only in each response, including array
item shapes. It does not compare metric values or prove event filtering, shared
weighting, sample quality, or freshness. Inspect the saved values separately.

Samples can contain private scout notes or identifiers. Automated credential
redaction is not a complete privacy scrub; review locally before sharing. Never
share `.env`, full request headers, cURL exports, or HAR files containing secrets.

## Next action / evidence needed

In Chrome, open **DevTools → Network → Fetch/XHR**, select **Beach Blitz only**,
then open **Team Lookup → Team 7447 → averaged/category stats**. Capture the exact
GET Request URL and inspect its response. Repeat with all source tournaments
selected. Supply those two credential-free URLs and sanitized samples, plus the
observed source-selection request if the URLs are identical. Then repeat for
breakdowns and notes/history to fill the unresolved rows above.


## Phase 6A.1: source-selection investigation

**VERIFIED:** The user confirms ALL → historical category/distributions, and
Beach Blitz only → zero category values / empty breakdown, at unchanged analysis
URLs. Local samples inspected: `all-tournaments-category-20261002T084952246479Z.json`,
`all-tournaments-breakdown-20261002T085134994877Z.json`, and
`beach-blitz-breakdown-20261002T085347887157Z.json` under `discovery/samples/`.
`auth-check-20261002T084726200929Z.json` is another category response, not a source
settings response. Sample filenames alone do not prove the active UI setting;
that context comes from the user's live observation.

**Initial local-only investigation (superseded by the browser evidence below):**
source persistence, scope (user/team/session), write method,
endpoint and body. No Lovat frontend JS, HTML or source map was found in the
project, excluding dependencies/Git. Discovery samples contain analysis responses,
not dashboard code. Browser caches/profiles were not inspected. There is no exact
setter method/body evidence to report. Do not assume PUT from a test fixture or
infer a setter from a GET route.

Authentication inspection: production uses LOVAT_TOKEN as a bearer header, with
no explicit browser cookie jar or source parameter. Discovery uses a new requests
Session per GET, disables redirects and environment/netrc overrides, and does not
load browser cookies. This does not establish whether server-side selection is
attached to a user, team or token. Production behavior remains unchanged.

### Read the observed source route

```bash
.venv/bin/python inspect_lovat_event_data.py --tournament-source --label source-all
```

Manually select ALL first. Repeat after selecting Beach Blitz, with label
`source-beach-blitz`. This command only GETs the observed settings route; it does
not set anything. Sanitized JSON is printed and saved to `discovery/samples/`.
The new mode has offline verification only; no live request was made during this
implementation. A successful read still does not verify how writes work.

### Exact Chrome capture steps

1. Open DevTools → Network. Clear the log, enable Fetch/XHR and Preserve log,
   and remove name filters such as `tournamentsource`.
2. Switch from ALL tournaments to 2026 Beach Blitz. Inspect **all** new requests,
   including ones with unrelated names or hosts. Do not replay them.
3. Enable the Method column (right-click the column headers), then sort/check
   Request Method. Inspect Payload for POST/PUT/PATCH requests only. Record method,
   path and credential-free source-selection field names/values. A GET's query
   parameters can be inspected separately. OPTIONS preflight is not the setter.
4. Search Network for `2026cabl` (use Network search, not only the URL filter).
   Check where it occurs: URL, a write payload, or response. A response occurrence
   alone does not identify a setter.
5. If Fetch/XHR shows no change request, switch to All and repeat the transition.
   Check document/form requests and WebSocket activity as possible alternatives;
   do not assume no network write merely because Fetch/XHR was empty.
6. Open Sources global search (Command+Option+F on Mac) for `tournamentsource`.
   Also search `tournamentSource`, `settings/tournamentsource`, `tournamentKey`,
   `tournaments`, `teamSource`, and `teamsource`. Pretty-print minified code and
   follow its caller to see the actual method and body construction. Nearby
   method literals may belong to a different call.
7. If network evidence remains inconclusive, inspect Application → Local Storage
   and Session Storage for source-related key **names** before/after selection.
   Do not copy whole storage or any cookie/session values. Source code references
   to cookie/session state can be recorded without recording the secrets. Storage
   changes alone do not prove which state the backend uses.
8. Copy a small credential-free source snippet or save the relevant JS file under
   ignored `discovery/frontend/`. Provide its file/line, exact method/path and
   non-secret body field names if established. Never send Authorization headers,
   cookies, credential-bearing cURL, or HAR exports.

These steps distinguish POST/PUT/PATCH to the same route, another endpoint,
local/session storage, cookie/session state, query/body on another request, or
another mechanism. The POST mechanism is now **VERIFIED** by the browser evidence below; other
possible state mechanisms and scope remain **NOT VERIFIED**.

### Search a saved frontend file safely

```bash
mkdir -p discovery/frontend
# Save the actual dashboard JS/snippet there first, then use its filename:
.venv/bin/python inspect_lovat_frontend.py discovery/frontend/dashboard.js
```

This helper only reads supplied local text; it never executes JS or sends requests.
It reports up to 20 literal matches per file, line/column, bounded nearby context,
method literals and property-name hints. Those hints are **NOT VERIFIED** as a
setter or body schema until the call is traced: comments, dead code and adjacent
calls can all match. Minified output uses character windows; source maps are not
resolved. A no-match result is **NOT VERIFIED**, not **NOT AVAILABLE**.

Possible credential-bearing windows are suppressed completely and known secrets
are redacted before display. Supply only credential-free code: automated detection
cannot recognize every arbitrary secret. The helper does not print input file
paths or raw filesystem errors. All saved frontend artifacts stay Git-ignored.


## Browser verification — 2026-10-02

This section supersedes the earlier local-only write-mechanism uncertainty.
Inspection was performed on the signed-in Lovat Settings page, dashboard version
26.0.4 / build 36, using ordinary UI actions and Chrome DevTools Network.

| Evidence | Status | Observation |
| --- | --- | --- |
| Initial scouting-source state | VERIFIED | Use data from tournaments: 1020 tournaments; the selection view displayed checked tournaments and Deselect all. |
| Beach Blitz save method and endpoint | VERIFIED | POST `https://api.lovat.app/v1/manager/settings/tournamentsource`; HTTP 200 OK. |
| Beach Blitz save request payload | VERIFIED | DevTools Payload displayed `{tournaments: ["2026cabl"]}`. JSON representation: `{"tournaments":["2026cabl"]}`. |
| Saved UI state | VERIFIED | Use data from tournaments displayed 2026 Beach Blitz after Save. |
| Restoration | VERIFIED | Select all → Save restored Use data from tournaments to 1020 tournaments. |
| Separate event setting | VERIFIED | At tournament remained 2026 Beach Blitz throughout; it was not edited. |
| ALL request body | NOT VERIFIED | Restoration succeeded in the UI, but its exact request payload was not captured. Do not assume an empty array, ALL sentinel, or full key list. |
| Persistence and concurrency scope | NOT VERIFIED | It is not established whether selection applies per user, team, token or browser session, or whether other scouts/analysts share it. |
| Server storage implementation | NOT VERIFIED | A successful POST establishes a backend write interaction, not its database schema or any local caching details. |

The save request was selected from the Network entries generated by the actual
Beach Blitz source-selection Save action. Its General section showed POST and
200 OK; its Payload tab showed the tournaments array above. This was not inferred
from a route name or frontend search. No speculative request was sent, no setter
was added, and no Phase 5 or OpenAI calls were made. Credentials and full headers
are excluded from this evidence record.

Next discovery, before integration: capture the exact ALL Save payload and the
GET source response in both states; establish selection scope and persistence.
Changing a shared source setting could affect concurrent readers, so reliable
historical/current-event retrieval must not assume isolated per-request filters.

## Phase 6B follow-up

The earlier NOT VERIFIED rows for match records, report counts, timestamps,
notes and auto paths are superseded by the scoped evidence in
[Phase 6B current-event ingestion](PHASE6B_CURRENT_EVENT.md). It documents the
newly supplied verified GET routes and the 7447/2026caoec live validation.
Freshness, externalReports semantics, aggregate denominators and source-setting
scope remain NOT VERIFIED. There is no strategy integration or source setter.
