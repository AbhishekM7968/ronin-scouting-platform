# Scout Hub and Strategy Center

## Start locally

```bash
.venv/bin/python competition_web.py --port 8773 --no-event-refresh
```

Open `http://127.0.0.1:8773/` for Scout Hub. Strategy Center is
`http://127.0.0.1:8773/?view=strategy`; lead navigation is `/?view=lead`.
The server remains loopback-only. Responsive phone layouts are implemented, but
actual phone/LAN access is not enabled. Navigation is not authentication: anyone
using this local app can open lead tools. Add real member/lead/admin authorization
before any shared deployment.

## Verified Lovat collection workflow

Official sources checked 2026-10-30:

- https://lovat.app/download distinguishes Dashboard (analytics/management) from
  Collection (member match collection).
- https://lovat.app/collection/download is the configured, verified Collection
  install/start destination. No browser collection deep link has been verified.
- https://learn.lovat.app/guides/collection-onboarding describes team-code onboarding,
  scout names, tournament selection, assigned schedules and manual entry.
- https://learn.lovat.app/guides/scouting-a-match describes observations, post-match
  questions, submission and upload confirmation.
- https://learn.lovat.app/guides/uploading-past-data describes Uploaded/Upload Failed,
  retained local reports, History and the lead's QR upload workflow.

The button opens the official start page in a new tab. Installed-app users open
Lovat Collection on their phone. This app never collects team codes, signs users
into Lovat, submits reports, confirms external submissions or changes source settings.
An event/match/robot displayed in Scout Hub is context only, not a personal assignment.
No assignment is invented from a Strategy Center match selection.

## Configure the actual pit form

Open Lead tools → Scouting link settings. Use a published responder URL such as a
Google Forms `viewform` destination or a `forms.gle` responder short link. Editor,
management, credential-bearing and unverified prefill URLs are rejected.
The user-provided form's real responder URL was read from Google Forms' **Copy
responder link** control and verified in the response page. It is saved only in
ignored `local_data/hardware/scout_links.json`, never embedded in source code.
No form question, publication state or sharing permission was changed. An earlier inspection found an Orange County title; the latest editor view shows
Beach Blitz. The owner controls these labels; the app does not rewrite the form. An existing editor can still see Google's
Edit control because of their account permissions; a responder link grants no edit role.

No `entry.*` parameters or guessed question identifiers are generated. Members keep
Scout Hub open in its original tab and return after the external form's confirmation.
Form answers save directly as attributed pit reports after import or sync; no lead approval is required.
An optional private IUSD Google Sheets connector is now implemented; it remains
disabled until Google sign-in and column/date mapping are completed. See
[hardware connections](HARDWARE_CONNECTIONS.md). No access check for every member is claimed.

Suggested form metadata: Team number, Season, Event key, Observed date (YYYY-MM-DD),
Scout, Observation source (direct observation vs team-reported). Suggested hardware
columns: Scoring mechanism, Intake, Shooter / aiming, Drivetrain, Hopper capacity,
Climbing information, Operating strengths / limitations. Include Unknown answers.
Get consent before photos; photo upload remains out of scope.
The current real form lacks some of these metadata questions; no fields were added.
Leads must supply supported explicit defaults when importing, without treating a
submission timestamp as an observation date.

## Pit answers and CSV imports

1. Export form answers as CSV, or configure the private Google response connection.
2. For CSV: open Lead Tools → Pit reports → Import a Google Sheets CSV export.
3. Preview and map the columns explicitly, including the observation date and year.
4. Select **Save pit reports**. Valid answers immediately update Robot Profiles
   with status `reported` (displayed as **Pit report**). No approval step is required.

Original answers, sources, dates and mappings are retained. Blank fields remain
missing, explicit Unknown stays unknown, and zero remains zero. Repeated imports
are idempotent. Conflicting pit reports, or a conflict with a confirmed observation,
remain disputed rather than silently replacing a value. Corrections use the profile's
existing revision mechanism.

Exact verified form choices `Turret` → `turreted` and `Stationary Single Shooter`
→ `fixed` normalize aiming terminology while preserving original answers. Other
unsupported values are flagged for correction; no robot classification is inferred.
The limit is 128 KB / 500 response rows per batch; larger data fails explicitly.

Public research candidates remain separate and still require source review. Pit
reports are accepted information, not a claim that an independent hardware inspection
occurred. Local member/lead access protection is not implemented.

All records use the existing hardware SQLite database. Back up
`local_data/hardware/` before moving computers.

## Strategy boundary

Hardware and reviewed form observations are not included in the current model payload.
The existing request hash, preflight/cost calculation, explicit paid approval,
no-automatic-retry behavior and evidence verifier are unchanged. Versioned hardware
citations, frozen hardware context and hardware-based request invalidation remain pending.
Old saved strategies remain readable and are not silently reinterpreted with new hardware.
