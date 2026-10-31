# Hardware research and private pit-response connection

Pit form answers save directly as pit reports; public research suggestions use review. It does not add hardware to the
strategy prompt or alter evidence verification, Lovat calls or paid generation.

## Public research

Open a robot by team/year, then expand **Read hardware details from a source**.
Supply a public Chief Delphi topic or raw GitHub Markdown/text URL, source date,
and researcher. Confirm that the source describes the selected robot/year.
Only explicit labelled specifications are proposed, for example:

- `Scoring mechanism: Shooter`
- `Shooter configuration: Turret`
- `Drivetrain: Swerve`
- `Hopper capacity: 80 fuel`

No model is called. Narrative, ambiguous and unsupported values are not interpreted.
Photos/video media remains reference material; no image interpretation or video
transcription is implemented. Sources are not automatically discovered across the
web. Some pages may block automated reading or contain no supported specifications.

Each proposal preserves the source URL, supporting text, supplied date, team/year,
and researcher. A private hashed text snapshot is saved under ignored
`local_data/hardware/research_sources/`. Review candidates in Lead Tools → pit
review. Approval creates a normal confirmed hardware claim with its source. The
profile labels confirmed publication-only fields **Source-supported**. A later
conflicting report remains separate and makes the field disputed. A document does
not prove a robot's current configuration or match performance.

## Private Google Form responses

The latest user-supplied response Sheet is readable by the connected Google account.
The linked responder form was verified through Sheets → Tools → Manage form → Go
to live form, and matches Scout Hub. No sharing settings were changed by the app.
Browser/connector access does not authorize the local app; a service account is not used.

1. Obtain a Google Cloud project (IUSD-approved if using a school account) with Google Sheets API enabled and
   a **Desktop app** OAuth client. IUSD administrator approval may be required.
2. Save that client JSON under ignored `local_data/`. Set
   `GOOGLE_OAUTH_CLIENT_FILE` in local `.env` to its path. Do not commit it.
3. Install requirements, then run:

   ```bash
   .venv/bin/python connect_google_sheets.py
   ```

4. Complete Google sign-in yourself using the Gmail or IUSD account that can read the Sheet.
   Only `https://www.googleapis.com/auth/spreadsheets.readonly` is requested.
   If Google or IUSD blocks the app, stop and ask the school administrator; do not
   bypass controls or make the response Sheet public.
5. Open Lead Tools → **Pit data connection**. The supplied Sheet URL and observed
   `Form Responses 1` tab are prefilled locally. Read columns, explicitly map them,
   save, and optionally enable automatic checks every 60 seconds while the normal
   app runs. Saved preview mode never starts polling.
6. New answers automatically update Robot Profiles as **Pit reports**. No lead
   approval is needed. Sources and original answers remain available; conflicting
   reports are disputed, not overwritten. This does not label a report as an
   independently verified inspection.

OAuth tokens stay server-side in ignored
`local_data/hardware/google_sheets_token.json` with owner-only permissions. The app
uses a bounded read of the configured Sheet/tab. It never submits Forms responses
or writes Google Sheets. Poll failures preserve existing observations; duplicate
answers are skipped. Changed answers are separate observations, not replacements.

Automatic sync requires a mapped **observation date** column. Submission time is
not silently substituted. A fixed date default is permitted only with automatic
checks disabled, for an explicitly checked batch. The current pit form lacks this
question; add it before enabling automatic imports. Year must be mapped or supplied
as an explicit default. Missing event is allowed for year-wide observations.

Unsupported choice values are flagged, not reinterpreted. The exact verified form choices `Turret` → `turreted` and
`Stationary Single Shooter` → `fixed` are normalized for shooter aiming. The original
answer remains in the source row and answers save without lead approval. No scoring
mechanism is inferred from these answers; other ambiguous values remain flagged.
Original source rows are retained. Unmapped questions remain in original rows but
are not promoted into hardware claims.

Limits: up to 500 response rows and 100 columns/128 KB per import. Oversized data
fails explicitly rather than silently truncating. Real account authentication and
member/lead permissions in Ronin are still a separate unfinished deployment task.

References:
- [Google Sheets values.get](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/get)
- [Google Python Sheets quickstart and Desktop OAuth setup](https://developers.google.com/workspace/sheets/api/quickstart/python)

The observation-date column must supply ISO YYYY-MM-DD values for the importer.
The latest verified form has 20 columns, including team, drivetrain, shooter type,
hopper and climb, but no observation date. No responses existed at the latest
read-only inspection; this is not a continuing live status. The connector
is therefore saved as a pending setup, with automatic checks disabled.

## Automatic discovery from actual team sources

Lead users can select **Find hardware research** on a robot profile. The app reads
that team's year-specific TBA Robot Profile section, follows supported Chief Delphi
technical-source links, checks the topic's team/year, and extracts explicit hardware
facts. Source-supported facts appear directly in the profile with citations.

The first live-verified team adapter is **4414 / 2026**:
TBA profile → Chief Delphi topic 519602 → https://2026.team4414.com . The public
binder's own text establishes a shooter, turret, and swerve drivetrain. Only text
string literals are parsed from its published asset; no JavaScript is executed.
The source post publication date is kept as source context, not an assertion that
the configuration was inspected today. Hopper capacity, intake type and climb are
not inferred from photos or missing text.

Other teams depend on supported technical links and explicit source text. This is
not comprehensive web search, arbitrary-site scraping, automatic video transcription
or image recognition. Unsupported source formats remain available through research
links/manual citation. New site-specific adapters need verified source examples.
Repeated source loads are deduplicated. Conflicts with pit or confirmed observations
stay disputed; refreshing research does not overwrite records. Discovery and edits
require the [local lead password](LEAD_ACCESS.md). Profiles remain readable to members.

These hardware facts are still separate from the strategy-generation payload.
