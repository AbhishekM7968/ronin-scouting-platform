# Lovat AI

Phase 5: enter three Red Alliance teams and three Blue Alliance teams to retrieve
raw scouting data from the two confirmed Lovat endpoints for each team:

`GET https://api.lovat.app/v1/analysis/category/team/{team_number}`

`GET https://api.lovat.app/v1/analysis/breakdown/team/{team_number}`

`get_team_analysis()` retrieves numerical category data, `get_team_breakdown()`
retrieves behavioral distributions, and `get_complete_team_analysis()` combines
both responses:

```python
{
    "teamNumber": 7447,
    "category": category_response,
    "breakdown": breakdown_response,
}
```

`get_match_analysis(client, red_teams, blue_teams)` calls the existing complete
analysis method once per team and organizes the results by alliance and team
number. Successful responses are preserved without removing or interpreting
fields. Missing fields stay absent and nulls stay null. Both complete representations are saved as indented UTF-8 JSON in the project
`output/` directory, which is created automatically and ignored by Git.

Both single-team endpoints and six-team retrieval have been verified live by the
user. Phase 4 preserves a separate normalized representation. Phase 5 adds
optional evidence-based AI recommendations after explicit consent. There is
no frontend, custom overall robot score, winner prediction, or six-team ranking.

## Setup and run (macOS / Linux)

From this project folder:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Copy the example only when first setting up: do not overwrite an existing `.env`.
Open `.env` in your editor and replace `your_lovat_token_here` with your real token:

```dotenv
LOVAT_TOKEN=your_lovat_token_here
```

Keep the real token only in your local `.env` or environment. Never paste it into
source files, terminal commands, commits, or shared output. `.env` is Git-ignored.
An already-exported `LOVAT_TOKEN` takes precedence over `.env`.

Run the six-team workflow:

```sh
python main.py
```

Enter a positive integer at each labeled prompt: `red1`, `red2`, `red3`, then
`blue1`, `blue2`, `blue3`. Invalid entries are prompted again. Duplicate team
numbers are rejected across both alliances so each of the six teams has its own
entry. Ctrl-C or end-of-input cancels entry before any API request is sent.

For example, enter Red teams 7447, 8033, 254 and Blue teams 1678, 4414, 5940.
The raw structure is shown below (the empty objects stand for full raw responses):

```json
{
  "red": {
    "7447": {"teamNumber": 7447, "category": {}, "breakdown": {}},
    "8033": {"teamNumber": 8033, "category": {}, "breakdown": {}},
    "254": {"teamNumber": 254, "category": {}, "breakdown": {}}
  },
  "blue": {
    "1678": {"teamNumber": 1678, "category": {}, "breakdown": {}},
    "4414": {"teamNumber": 4414, "category": {}, "breakdown": {}},
    "5940": {"teamNumber": 5940, "category": {}, "breakdown": {}}
  }
}
```

If either endpoint fails for one team, that team's entry instead contains:

```json
{"teamNumber": 8033, "error": "Team 8033 breakdown request failed: Lovat request timed out. Try again later."}
```

The remaining teams are still retrieved. The existing complete-team method
returns both responses only when both succeed; an unsuccessful team has an
error entry instead of partial data. A category failure skips that team's
breakdown request. Requests run sequentially, with up to 12 requests per match.
The program exits with status 0 once both representations are saved, even if
they contain team errors. Missing credentials, cancelled input, or a file-writing
failure exit with status 1. Prompts go to stderr; stdout first confirms:

```text
Saved raw data to output/raw_match_data.json
Saved strategy data to output/strategy_match_data.json
```

Open these files to inspect the complete six-team data. They are saved beside
`main.py`, regardless of the terminal's working directory. Each completed run
overwrites the previous output files. Failed-team error entries are also saved.
Generated output is not committed because `output/` is Git-ignored.

Requests use Bearer authentication, a 5-second connection timeout and 30-second
read timeout. HTTP errors, network failures, redirects and invalid JSON are
handled without printing credentials or server error bodies.

## Raw data and strategy data

`raw_match_data` keeps the complete parsed Lovat JSON returned by successful
complete-team requests, including unknown fields. It is never overwritten or
modified by normalization. The existing client still records an error instead
of partial data if either endpoint fails. Raw data is saved completely to `output/raw_match_data.json`. The complete
strategy representation is saved to `output/strategy_match_data.json`.

`strategy_match_data = build_strategy_match_data(raw_match_data)` creates a
separate object with the same Red/Blue membership and actual team identifiers.
`build_strategy_team_data(raw_team)` can also convert one complete team response.
The strategy representation contains:

- Estimated points per match, scoring rates, feeding, defense, intake actions,
  subjective ratings, and climb timing, using supplied category values.
- `fuelOutput.totalFuelOutputtedPerMatch`, separate from scoring because fuel
  output includes scoring **and feeding**, not just fuel scored.
- `tendencies` with supplied decimal proportions and readable percentages.
- `primaryTendencies` from unique largest positive proportions only. Ties,
  all-zero, missing, or invalid distributions yield null labels.
- `interpretationNotes` explaining metric limitations, plus `dataWarnings` for
  unexpected data shapes/values and ambiguous climb zeros. Failed-team errors
  are retained and unavailable metrics are null.

Missing values become null. Legitimate zero measurements remain zero. Only
ambiguous zero climb timing becomes null in strategy data; raw zeros remain
unchanged. Numeric strings, booleans used as numeric metrics, non-finite numbers,
and out-of-range proportions are not guessed or coerced. Unexpected values
remain in raw data and receive a warning in strategy data.

`lovatAccuracyEstimatePercent` is an observed scouting rating converted by
Lovat to a percentage-like estimate, **not exact measured shot accuracy**. Its
value is copied unchanged. `driverAbility` and `defenseEffectiveness` remain
subjective ratings, without percentage conversion or claims of precision.
Point totals are Lovat estimates, not necessarily official FRC match scores.

Breakdown percentages describe relevant observations/selections. In particular,
`robotRole` and `feederType` may be multi-select: a proportion of 0.56 does not
prove a robot performed that action in 56% of matches. Distributions are never
renormalized. The readable percentage is the supplied proportion times 100,
rounded to 10 decimal places only to avoid floating-point display artifacts;
the original proportion is retained exactly as parsed.

### Source context and assumptions

The Lovat account is intentionally configured for **all available tournaments**.
The current match context is **2026 Beach Blitz**, which has not happened yet
in this project's supplied context. Pre-event information is therefore historical
scouting wherever Lovat has data, including teams from other events. There is
no specific historical-event whitelist in this application.

No tournament names or filters are added to the API client. The account's source
configuration is supplied context, not independently verified by this code.
Category and breakdown aggregation, weighting, and sampling may differ. We do
not infer a shared denominator, sample size, or recalculate Lovat statistics.
Only the explicitly documented percentage display conversion is derived.

The normalizer expects category objects with the supplied field names and
breakdown objects mapping each field to a selection/proportion object. It does
not guess undocumented nested wrappers. Unexpected shapes produce warnings and
null strategy fields while their complete raw responses stay available.
Unknown field names stay in raw data; unknown selection names inside known
breakdowns are preserved. No timing clock reference is assumed for nonzero
climb values. Phase 4 has been manually verified by the user; Phase 5 is
offline-tested only until you explicitly perform the first live AI test.

## Phase 5: optional AI strategy

The existing Lovat retrieval and normalization logic remains unchanged:

```text
six teams -> Lovat -> raw JSON -> normalized JSON -> compact LLM payload
  -> explicit y -> OpenAI Responses API -> strict strategy schema
  -> deterministic evidence-path verification -> report + usage
```

After local files are saved, the app asks `Generate AI strategy? [y/N]`.
Enter or `n` stops successfully with **no OpenAI request**. Only `y` (case
insensitive) authorizes the call. An OpenAI key is unnecessary for local scouting.
Do not use a ChatGPT or Codex subscription token as an API key.

Add these lines to your existing local `.env` (do not replace your Lovat token):

```dotenv
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-5.6-terra
OPENAI_REASONING_EFFORT=medium
OPENAI_VERBOSITY=low
MATCH_EVENT=2026 Beach Blitz
MATCH_EVENT_HAS_OCCURRED=false
```

Replace the API key placeholder privately. `MATCH_EVENT` is optional context,
not an API filter. If omitted, event is null and the report uses a generic FRC
title. No tournament name is hard-coded in the client or prompt. Red is our
alliance for this phase; `ourAlliance` is represented in matchContext. Neither
source coverage nor sample counts are claimed to be known.

Defaults are **gpt-5.6-terra**, **medium** reasoning, **low** verbosity. The model
default is defined once in Python. If your existing `.env` still has the old
model setting, explicitly change `OPENAI_MODEL` to `gpt-5.6-terra`; an environment
override takes precedence over the default. All three settings can be changed in `.env`.
The request explicitly uses Standard processing (`service_tier="default"`),
no external tools, no web search, no Pro reasoning, and `store=False`. Each
confirmed generation makes at most one request: SDK retries are disabled, with
a 120-second timeout and an 8,000-output-token ceiling (including reasoning).
An incomplete answer fails clearly rather than making a paid repair request.
API failures/refusals/invalid schemas preserve local scouting and previous AI
files. Previous AI output may be stale after any skipped/failed generation.

### Payload and evidence

`llm_payload.py` sends normalized performance, all tendency selections as
percentages, team-specific warnings/errors, and shared match context. It does
not send raw responses, terminal history, Git data, environment variables,
credentials, repeated interpretation notes, or redundant proportion/percent
pairs. Ties remain visible in full distributions; primary shortcuts are omitted.
Raw and Phase 4 strategy files remain complete and unchanged by compression.

`strategy_prompt.py` supplies interpretation and reasoning rules once, in a
stable developer message before the dynamic payload. The SDK uses an explicit
cache breakpoint at that static message and explicit cache mode, without padding
or a cache-hit guarantee. Only the compact payload is dynamic scouting context.

`strategy_schema.py` defines strict Pydantic models. The response contains:
alliance summaries, exactly three friendly robot assignments, autonomous and
teleop plans, opponent threats, defensive assignments, endgame, risks, and a
short drive-team quick plan. Each reasoning section has evidence references.
Summary keys are `ourAllianceSummary` and `opponentAllianceSummary`, so the
report does not assume our alliance color deep in the schema. Team membership
and defense assignment direction are checked locally.

Evidence contains a team number, a metric path relative to its submitted team
object, and why it matters. The model supplies **no evidence value**. Python
resolves each value from the exact payload, verifies its alliance, and labels
invalid or unavailable references. It never treats null as zero or as evidence
of capability. Defense assignments require available references for both teams.

Verification establishes that a cited value exists, **not that a recommendation
logically follows from it**. Prose remains model-generated and needs drive-team
review; this is not a general hallucination-proof or tactical-correctness check.
Specifically, verification confirms team membership, metric-path existence, and
correct copying of the source value. It does not establish metric comparability,
valid tactical inference, that correlation implies capability, or that historical
behavior remains current.

Phase 5.1 adds explicit prompt rules for every section, evidence rationale, risk,
and quick-plan item:

- Never numerically compare incompatible metrics. A DEFENDING role percentage
  and a subjective defense-effectiveness rating have different meanings and scales;
  describe each independently, without a cross-scale ranking, ratio, or difference.
- Defense time and role tendency indicate historical **activity**, not proven
  **effectiveness**. Consider subjective effectiveness separately where available;
  otherwise disclose the missing effectiveness evidence. Activity alone does not
  justify calling a robot a good or proven effective defender.
- Missing/weak climb evidence, NOT_ATTEMPTED selections, and null timing do not
  establish inability to climb. Use: "Insufficient scouting evidence for a reliable
  climb assignment. Confirm current climb capability with the drive team."
  A no-planned-climb recommendation is a planning decision under limited evidence,
  not a capability claim. The final-phase quick plan must retain that qualification
  and the manual check.

Offline regression tests check that these rules reach the actual outgoing model
request and that formatting preserves qualified wording. They do not prove that
a future model response will always obey them. No live call is needed for these
tests, and existing saved reports are not regenerated by this patch.

The prompt forbids copying numerical statistics into prose, invented paths,
capabilities, routes, field locations, and win probabilities. Invalid references
produce warnings and remain explicitly unverified. Evidence warnings suppress only affected report sections; their model drafts
remain available in the structured file. Every citation must point to a scalar
leaf, for example `tendencies.climbResultPercent.NOT_ATTEMPTED`, never the entire
`climbResultPercent` dictionary. Cite multiple leaves to discuss a distribution.

Quick-plan suppression follows explicit dependencies: AUTO uses autonomousPlan;
EARLY TELEOP and MID MATCH use teleopPlan, robotAssignments, defensivePlan, and
opponentThreats; FINAL PHASE uses endgamePlan. Thus an endgame citation failure
withholds the endgame narrative and final-phase instruction while preserving
independently supported early/mid-match instructions. This is section-level source
validation, not semantic proof that model prose follows the required dependencies.

The prompt also requires each defensive target to be compared with the other
major opponents, citing available scalar metrics for alternatives and explaining
why the selected target is strategically preferable. Missing comparative evidence
must be disclosed; a choice without a supported preference remains conditional
on manual confirmation. Source-path verification does not establish that the
comparison is tactically sound. No second formatting or repair call is made.

### Generated files and usage

All files are in Git-ignored `output/`:

| File | Contents |
| --- | --- |
| `raw_match_data.json` | Complete existing raw six-team result |
| `strategy_match_data.json` | Complete Phase 4 normalized result |
| `llm_payload.json` | Exact non-secret dynamic JSON object used for AI input |
| `llm_strategy.json` | Schema-validated model draft, annotated evidence, verification warnings, payload hash |
| `strategy_report.txt` | Deterministically formatted human-readable report |
| `usage.json` | Model, response ID, time, payload hash, token totals, complete available API usage details |

The first three files are saved before AI consent. The last three are replaced
only after a parsed and assignment-validated response. API failure never deletes
prior output. Files are written via temporary files and atomically replaced
individually; a disk failure during multiple replacements may leave mixed file
versions. The payload hash in AI output and usage can identify the associated
payload. No fake report is substituted on failure.

The terminal displays the report and available input, cached-input, output, reasoning, and
total tokens. Missing usage is reported as unavailable, never zero. Extra API
usage details, including cache writes when provided, are retained in `usage.json`.
No prices are hard-coded and no exact dollar cost is guessed. **OpenAI API billing
is separate from ChatGPT subscriptions**, and pricing can change.

Official implementation references:
[Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[GPT-5.6 Terra](https://developers.openai.com/api/docs/models/gpt-5.6-terra),
[prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching),
and [API pricing](https://developers.openai.com/api/docs/pricing).

### First live test (run it yourself)

```sh
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Planned test teams: Red 7447 / 9408 / 2601; Blue 4123 / 4415 / 5124. These are
examples only, never runtime hard-coded teams. Enter `y` only when ready for
one billable API call. No live OpenAI test is performed during implementation.

## Team Deployment / Handoff

A service account is a software identity in an OpenAI project. Its API key lets
an application use that project's permitted resources; team administrators manage
its access rather than tying production operation to a student's personal key.
See OpenAI's [service-account guidance](https://developers.openai.com/api/docs/guides/terraform/service-accounts).
This phase does not create a service account or deploy the application.

**Development now:** developer computer -> local `.env` -> developer/project API
key -> application.

**Future team use:** team-owned deployment -> secure environment variables ->
team OpenAI Project -> service-account API key -> the same application.

Team administrators should own the project, billing, access, and key rotation.
Store the team key in the deployment's secret configuration as `OPENAI_API_KEY`.
Do not share a developer's account login or commit/copy their `.env` as part of
the handoff. Replacing the development key with a team-managed key requires **no
application code changes**, provided the team project has model access and billing.
An existing process environment takes precedence over local `.env` values because
`load_dotenv` does not override exported settings by default.

There is no developer username, personal account ID, or absolute workstation path
in application code. Local paths are resolved relative to `main.py`. The team can
clone the project to another computer, create a virtual environment, install
`requirements.txt`, configure its own secrets, and run the same CLI. Model and
match settings remain environment configuration. Deployment/hosting automation is
outside Phase 5.

**Lovat authentication is still prototype-level.** `LOVAT_TOKEN` may currently be
a temporary bearer token from a user's Lovat browser session. That is sufficient
for this prototype, but team production use needs team-owned, durable authentication
if Lovat supports it, so operation does not depend on a developer manually
refreshing a personal token. Confirm an official supported authentication workflow
with Lovat before that deployment. No undocumented authentication endpoint is
assumed and no Lovat authentication redesign is included here.

Before the first live AI test, configure API billing/funding and confirm the chosen
model is accessible in the project owning the key. Add the key privately to `.env`,
set `OPENAI_MODEL=gpt-5.6-terra`, keep medium reasoning and low verbosity, and leave
the existing Lovat token intact. A ChatGPT subscription does not fund these API
requests. Run the CLI and type `y` only when ready to authorize one paid request.

## Files

- `main.py`: loads `.env`, prompts for teams, retrieves the match, and saves both representations to JSON files.
- `strategy_data.py`: pure normalization functions and interpretation notes; no API requests.
- `llm_payload.py`: compact normalized payload and configurable context.
- `strategy_prompt.py`: stable interpretation and strategic reasoning instructions.
- `strategy_schema.py`: strict response models and alliance-membership checks.
- `strategy_llm.py`: one Responses request, safe errors, and usage extraction.
- `evidence_verifier.py`: source-path resolution and evidence warnings.
- `strategy_report.py`: deterministic report and usage display.
- `ai_workflow.py`: opt-in generation and output file handling.
- `data_safety.py`: credential checks before sending/saving AI data.
- `lovat_client.py`: reusable authenticated client and readable API errors.
- `requirements.txt`: requests, python-dotenv, the official OpenAI SDK, and Pydantic for strict response models.
- `.env.example`: credential placeholders and configurable model/match settings.
- `.gitignore`: excludes local credentials, environments, Python caches, and generated output.
- `test_lovat_client.py`: offline checks using fake responses, never live tokens.
- `test_main.py`: offline input, six-team retrieval, failure-continuation, and output checks.
- `test_strategy_data.py`: offline normalization, missing data, tendencies, and raw-preservation checks.
- `test_phase5.py`: offline payload, SDK, schema, evidence, report, usage, consent, and failure tests.

Run offline checks after installing dependencies:

```sh
python -m unittest -v
```

Offline checks do not establish that a real Lovat request succeeds. Run
`python main.py` with your token and six team numbers to verify this workflow live.

## Private GitHub repository

If GitHub CLI is missing on macOS with Homebrew installed:

```sh
brew install gh
gh auth login
```

Otherwise install GitHub CLI using https://cli.github.com/ and then run
`gh auth login`. Once authenticated, from this folder with the initial commit:

```sh
gh auth status
gh repo create lovat-ai --private --source=. --remote=origin --push
```

Before every commit, inspect `git diff --cached --name-only` and
`git diff --cached` locally to ensure `.env` and secrets are not staged.
Never change the repository to public without explicit authorization.

### Phase 6A: isolated event-data discovery

See [the discovery worksheet](discovery/PHASE6_LOVAT_EVENT_DISCOVERY.md) for the
verified endpoint inventory, unanswered event-filter questions, exact DevTools
workflow, and inspector commands. `inspect_lovat_event_data.py` accepts known
category/breakdown routes or an exact observed GET URL; it does not guess routes
or integrate data into Phase 5. Sanitized samples go to ignored
`discovery/samples/`. No OpenAI call is involved.


Phase 6A.1 adds read-only source inspection:

```sh
.venv/bin/python inspect_lovat_event_data.py --tournament-source
```

For a locally saved, credential-free dashboard JS file:

```sh
.venv/bin/python inspect_lovat_frontend.py discovery/frontend/dashboard.js
```

Frontend files under `discovery/frontend/` are ignored by Git. The helper searches
text only, never executes it, and treats nearby methods/properties as unverified
hints. Dashboard selection is now confirmed to affect the same category/breakdown
URLs; a captured dashboard Save verifies POST `/v1/manager/settings/tournamentsource`
with `{"tournaments":["2026cabl"]}` for Beach Blitz only. The ALL payload and
user/team/session scope remain NOT VERIFIED. See the worksheet
for exact capture steps. No setter or Phase 5 integration is included.

## Phase 6B: current-event reports (independent)

```sh
.venv/bin/python fetch_current_event.py --tournament 2026caoec --team 7447 --include-notes
```

Saves `output/current_event/2026caoec-team-7447.json` with scheduled team matches,
separate raw scout headers/metrics, raw and decoded timelines, exact returned
report counts, and optional notes matched to the full event/match/robot identity.
No historical blending, source-setting changes, or OpenAI calls occur. `main.py`
and Phase 5 are unchanged. See [Phase 6B details](discovery/PHASE6B_CURRENT_EVENT.md)
for the structure, verified endpoints, preservation rules and live results.

Qualification matchType 0 is verified. Other types remain in the output with
null identity/count and an error until their identity mapping is verified.
Exit 2 means a saved partial result; exit 0 means retrieval complete for the
supplied schedule. Neither missing data nor zero-filled metrics establish robot
capability. Private live samples remain Git-ignored.

## Phase 6C: prepare compact current-event evidence offline

```sh
.venv/bin/python prepare_current_event.py output/current_event/2026caoec-team-7447.json --scouting-team 7447
```

This reads saved Phase 6B data and writes a separate `*-strategy.json` plus a
hashed audit snapshot under ignored `output/current_event/`. It preserves all
reports and metric objects, raw numeric autoPath codes, missing/null/zero values,
provenance, disagreements and partial errors. Scouter UUID/name and permissions
remain audit-only. Timeline derivation uses `defendingWindows`, not an inferred
contact-defense label. No fetch, source-setting write, OpenAI call, historical
blending or Phase 5 change occurs. Omit `--scouting-team` if the scouting source
team is unknown; it is never inferred from the robot number.

See [Phase 6C schema and derivation rules](discovery/PHASE6C_CURRENT_EVENT.md) for
counts, conservative timeline pairing, evidence traceability and the measured
60.1% minified size reduction on the saved 7447 sample. Playoff identity mapping
remains unresolved. No event-wide performance averages or AI integration exist.

## Offline Phase 6D payloads

Phase 6D adds a separate six-team historical/current-event package builder and
strict evidence resolver. It does not change the live Phase 5 workflow or make
API calls. Variant 1 retains all reports, raw metrics, explicit notes and named
timelines, while Python reconstructs omitted non-disagreement comparisons.

See [Phase 6D documentation](discovery/PHASE6D_LLM_PAYLOAD.md) for the package
schema, offline example, evidence boundaries, and approximate token measurements.
After creating a saved package with that example, measure it with:

```bash
.venv/bin/python measure_strategy_payload.py output/combined_llm_package.json
```

Token counting is optional and requires an already-installed tokenizer and cached
vocabulary. No tokenizer dependency or model-context limit has been added.

## Phase 6E combined strategy dry-run

Historical-only `python main.py` keeps its existing behavior. The new explicit
combined mode reads saved data and defaults to dry-run, with no API calls:

```bash
.venv/bin/python main.py --mode combined \
  --historical-input output/llm_payload.json \
  --current-event 7447=output/current_event/2026caoec-team-7447-strategy.json \
  --tournament 2026caoec --dry-run
```

It saves the exact request, instructions, schema, payload and measurements under
`output/combined/`. Repeat `--current-event TEAM=FILE` for additional prepared Phase
6C files; absent teams remain explicitly `notRequested`. The sample command is
Orange County context, not Beach Blitz current-event scouting.

Future paid execution requires `--generate`, a cached tokenizer, an explicit input
budget, successful preflight and a separate `y` consent. No paid validation has
occurred. See [Phase 6E workflow and limitations](discovery/PHASE6E_COMBINED_STRATEGY.md)
before attempting it; published model limits are now documented there, while live
request acceptance remains untested.

## Phase 6G combined semantic guardrails

Combined prompt version `6G.prompt.1` requires a recommendation that materially
uses a disputed current-event metric to acknowledge the same-match disagreement
in that section's reasoning or assignment, not only in general risk notes. Raw
report citations remain attributed observations. Accompany them with a separate
`currentEventMatchDerived` status citation, plus separate performance min/max
citations when available and relevant. Subjective ratings have disagreement
status but no derived performance range. Never imply consensus, choose a winning
scout, or average the conflicting observations. Carry uncertainty into dependent
quick-plan recommendations.

The combined glossary explicitly distinguishes total fuel output (scoring **and**
feeding), scoring-specific and feeding-specific rates, feeding quantities, and
subjective scout ratings. These meanings apply to reasoning and evidence rationales
as well as assignments and quick plans. Raw report units and unknown meanings must
not be inferred from field names.

`test_phase6g_semantics.py` uses synthetic conflicting reports to verify raw
citations, match-derived disagreement/range citations, their separate provenance,
and prompt requirements. These deterministic tests do not prove model compliance:
the existing verifier checks source facts and derivations, not whether free-text
reasoning acknowledges a conflict or labels a metric correctly. No new semantic
prose checker, aggregation, report selection, schema, or historical-only behavior
is introduced. Existing saved Phase 6F requests and results are not rewritten by
this prompt update; a future generation needs a newly reviewed preflight.

## Phase 7A competition output (offline)

Generate a short drive-team view from the saved Phase 6G QM70 result:

```bash
.venv/bin/python competition_strategy_report.py output/phase6g/qm70-rematch/combined
```

This writes `competition_strategy_report.txt` and `competition_strategy.json`
in that same ignored folder. It checks request identity and rechecks the saved
evidence annotations locally; it never calls Lovat or a model. The original
`combined_strategy_report.txt` and all Phase 6 artifacts remain unchanged.

The quick plan uses the detailed renderer's suppression dependencies. Roles and
threats come only from surviving annotated sections. At most two threats are
shown in their existing model order, without inventing a new ranking. At most two
verified autonomous manual checks are copied; endgame confirmation remains in the
final-phase quick plan. Unverified global risk prose and detailed provenance are
not copied. Cited, verified match-derived disagreements receive a compact warning.
Long or technical instructions are withheld with a pointer to the detailed report,
never cut in a way that could discard a qualification. This presentation does not
add semantic verification or repair model strategy.

Offline tests include synthetic suppression cases and the saved Phase 6G QM70
regression, including byte-for-byte preservation of the detailed audit report.
The two local live-fixture tests skip when the ignored Phase 6G files are absent;
live scouting outputs are never committed as test fixtures.

## Phase 7B local competition interface

Install dependencies and prepare the local tokenizer vocabulary once (internet
required for installation and this explicit resource download):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python setup_competition_tokenizer.py
```

Add `LOVAT_TOKEN` and `OPENAI_API_KEY` to the local `.env`, and use
`OPENAI_MODEL=gpt-5.6-terra`. Never paste keys into the browser. Start:

```bash
.venv/bin/python competition_web.py
```

Open **http://127.0.0.1:8765**. `--port` changes the port. The web layer uses
Python's built-in WSGI server with no web-framework dependencies. `tiktoken` is a
normal requirement; `o200k_base` vocabulary is cached in ignored
`.venv/tokenizer-cache/` (or an explicit `TIKTOKEN_CACHE_DIR`). There is no temporary
package environment. Once cached, preflight tokenization is offline and never
implicitly downloads resources. Missing resources block preparation before Lovat
retrieval and cannot lead to a paid request.

1. Enter a tournament key, load qualifications, select a match, and confirm red/blue.
2. Choose our alliance and an input-token budget. Prepare retrieves historical and
   current-event data through Phase 6 and runs its dry-run. Allow several minutes.
3. Review the match/alliance, six teams, current-event coverage/partial states,
   approximate input tokens, estimated cost allowance, and important warnings.
4. Explicitly approve the reviewed request, then press **Generate Strategy** once.
5. Read the Phase 7A quick plan, roles, opponent watch, checks and warnings. Expand
   Details for the full audit report, verification warnings and coverage counts.

The cost allowance uses published GPT-5.6 Terra standard rates: $2/M input,
$2.50/M cache-write input, and $12/M output. It conservatively prices all input as
cache writes and includes the 8,000-output-token ceiling; above 272,000 estimated
input tokens it applies long-context multipliers. Actual billing can differ due to
approximate tokenization, usage, cache behavior and pricing changes. Other models
are blocked rather than displaying a misleading Terra estimate.

Runs save under ignored `output/web/`. Approval is bound to the exact request hash
and consumed before the call. Refresh, double-submit or a stale form cannot retry
that paid request or approve a newer one. OpenAI failures require a deliberate new
preflight and approval. Evidence failures retain the existing suppression rules
and show a review notice; the UI does not repair model output. Missing schedules,
Lovat authorization failures, missing tokenizer resources and blocked preflights
produce operator messages. Partial/missing scouting is disclosed before payment.
Secrets stay server-side and scouting strings are HTML-escaped.

Completed matches are hypothetical rematches using data available at retrieval.
There is no historical cutoff or guarantee that aggregates exclude later matches.
Only qualifications are selectable; playoff identity behavior remains unchanged.
Lovat settings are never changed.

This single-operator tool binds to loopback only. Phones and other computers cannot
connect yet; responsive layout is prepared for future Phase 7C access. It has no
shared login, TLS, cloud deployment or persistent user sessions. Ctrl-C stops the
server. Do not expose this development server to the network. Restart it after
source changes. No live Lovat or paid OpenAI calls were made during implementation;
fixture tests prove local boundaries, not live end-to-end service availability.

### Development-only saved results preview (no API calls)

To inspect the redesigned Results screen using the existing Phase 6G QM70 fixture:

```bash
.venv/bin/python competition_web.py --preview-qm70 --port 8766
```

Open **http://127.0.0.1:8766/**. This separate development mode rechecks saved
verification locally and renders the same competition presentation. It never
retrieves scouting, calls OpenAI, or changes saved results. All POST requests are
rejected and setup/payment controls are hidden. Expanded audit details remain
available. The original ignored files under `output/phase6g/qm70-rematch/combined/`
must exist; missing/inconsistent fixtures stop startup without network fallback.
No tokenizer setup or real API credentials are needed for this preview. Normal
startup without `--preview-qm70` retains the actual competition workflow.

### Results modes

**Match Brief** keeps the drive-team quick plan, roles, threats and checks first.
**Analysis** shows shared-scale historical comparisons, robot profiles, opponent
candidates, literal scouting coverage, individual scout disagreements and separate
event-auto observations. Select a team number to highlight it across exhibits.
Metrics distinguish strategy citations from additional verified scouting context.
Missing evidence stays unavailable; no alliance totals, scout averages or confidence
scores are created. Full provenance remains in collapsed audit details. These
presentation modes do not change generation, verification or paid approval.

### Named event selection

The opening screen discovers event names, years and dates from Lovat’s verified
`GET /v1/manager/tournaments?filter=` request. This exact route and empty filter
were verified in the deployed dashboard frontend and a live read-only response.
The 2026-10-30 check returned 1,038 events, matching Lovat’s declared count.
That is the returned catalog, not a promise of every FRC event or scouting coverage.

The app refreshes metadata on startup when its local cache is absent or at least
24 hours old. **Refresh events** requests an update without restarting. Ordinary
page rendering makes no catalog calls. A failed update retains the last-good cache
and shows a recovery message; the original four project-confirmed events remain an
offline fallback. Cached metadata is stored under ignored `output/web/event_catalog.json`.

Current/upcoming project events, recently opened events and other project entries
are prioritized before the remaining catalog. Search by name/year/key and filter
by year. The catalog is not a complete Ronin participation timeline. The response’s
`isParticipant` field is not interpreted as Team 7447’s participation history.

Names and dates are metadata only: selecting or discovering an event does not change
Lovat tournament-source settings, establish report availability, or make a paid call.
Dates come from supplied `startDate`/`endDate` ranges when valid; a lone legacy `date`
is labeled **Listed date**, without inventing an end date or active event status.
Missing dates stay unknown. Midnight calendar dates are not shifted between zones.

Open an event, choose a match, then preview the six teams. Ronin’s alliance is
prefilled only when 7447 appears in the selected roster; it remains editable.
Unfinished, completed/rematch and unknown schedule states remain distinct.

An empty successful schedule response shows **Schedule not available yet** and
**Refresh schedule**. Connection/authentication errors use a separate error state
and do not claim that Lovat has not published a schedule. Verified qualification and elimination match types remain supported.
**Enter another event key** retains the manual fallback and recent-key suggestions.

To update the catalog, verify the Lovat key/name and add an entry to `EVENTS` in
`event_catalog.py`; record an authoritative source for any supplied dates. Do not
infer participation from scouting sources. Future dynamic history discovery must
first verify an appropriate read endpoint and its participation semantics. The
event picker reuses existing load/select actions; no paid request begins here.

### Six-robot Analysis workspace and brief language

Analysis pairs **Our plan** with **Opponent capabilities** and a coordinated
four-pane workspace: comparison metrics, robot focus, coverage, and disagreement.
Select any robot from either alliance to inspect its verified historical metrics,
individual current-event report observations, scout disagreements and surviving
strategy relevance. All three opponents remain inspectable even when the generated
strategy names only one threat. Additional context does not create an opponent
strategy, weakness or defensive assignment. On phones, Compare / Robot / Coverage /
Disputes controls show one evidence pane at a time. Full audit stays collapsed.

New combined requests use prompt version `7B.prompt.3`. Match Brief phases use
complete sentences naming who acts, the supported action and trigger/goal, with
concise reasoning where helpful. Short paragraphs may use 35–70 words when needed,
with a 90-word presentation ceiling; readability takes priority over minimum length.
Opponent threat labels remain within 14 words. Vague support/flexibility instructions
must explain the actual job, while uncertain assignments retain their limitations.
No unsupported trigger, target or capability may be added for specificity. These
are prompt-contract tests, not proof of model compliance. Existing saved QM70 output
is rendered unchanged; the new wording rules need a separately approved future
generation to assess actual model prose. The Phase 5 prompt and Phase 7A evidence
dependencies/suppression logic are unchanged; only the brief paragraph word ceiling
increases from 26 to 90. Overlong/technical text is still withheld, never truncated.

Results use a desktop workstation layout with five modes: **Match Brief**, **Our
Alliance**, **Opponent Alliance**, **Analysis**, and **Evidence**. The sticky header
retains event/match, both rosters and our-alliance marker. Each alliance has three
robot panels across the desktop; metric/coverage/disagreement inspection lives in
Analysis, and technical provenance/full audit lives only in Evidence. Mobile adapts
to stacked robot/phase panels and focused evidence controls without horizontal scroll.

### Match Atlas presentation

The event screen features the verified next event, a year-based catalog index, and
searchable event tiles. Year groups count catalog entries, not team participations.
The highlighted week uses only supplied verified event dates; it does not predict
match times. Schedule readiness says **Schedule not checked** until that event is
loaded, and distinguishes loaded qualifications, an empty successful response and
a failed check. Other events do not inherit that event's schedule state.

On desktop, the match browser shows qualification numbers and red/blue rosters
directly, highlights 7447, and filters by unfinished, completed/rematch or Ronin
matches. Selection uses the existing select action and collapses the browser behind
**Change selected match**. Mobile retains the native qualification selector and the
same six-team preview. These controls do not prepare or approve a paid request.

Body copy uses 16–18px text and helper labels have a 14px minimum. Comparison and
disagreement labels use fixed-size HTML beside responsive SVG marks, so their text
does not shrink with the chart. Values, evidence scope and verification are unchanged.
Offline visual checks use the existing saved schedule/result; they do not establish
live service readiness and do not contact Lovat or OpenAI.

### Selected-match preparation workspace

Selecting a qualification match opens a wide red-versus-blue hero and a dedicated
**Prepare match analysis** panel. Its teams, event and QM number come from the
selected match; the our-alliance marker follows the existing alliance control.
When 7447 is absent, the UI explicitly asks which alliance perspective to use.
Field-style background geometry and the actual QM watermark are decorative, not
a measured field map, planned route or telemetry.

The single **Prepare Strategy** action retains the existing input-token budget and
preflight workflow. Readiness stays unestablished until a prepared request exists.
Preparation fetches historical/current-event scouting, then reports coverage and
request checks for review. It does not make a paid OpenAI call. Generated-strategy
evidence is verified after generation, not before the model has produced it.
The loading notice describes waiting for the actual server response without fake
progress or completion. On mobile the matchup, preparation panel and planned-step
explanation appear in that order. Restart the local server after presentation edits.

### Role-led Results workspace

Results now opens on **Overview**, followed by Our Alliance, Opponent Alliance,
Analysis and Evidence. Overview uses surviving substantive strategy sections:
auto, alliance contributions, the default teleop plan, supported adjustments,
opponent response, endgame and critical checks. The Phase 7A text/JSON exports
and detailed audit renderer keep their existing formats.

The web presentation does not invent tactics from metrics. New combined prompt
`7B.prompt.4` requests fluent role explanations and optional explicit whole-line
`IF: <condition> THEN: <response>` instructions inside existing verified plan/reason
fields. Only those explicit lines become adjustment widgets; legacy unmarked
conditionals remain in their original prose. Absence of a widget does not imply
that the saved report has no conditional language. No schema or evidence-verifier
change is required. Existing saved QM70 model prose is not rewritten.

Analysis displays scoring, auto and feeding comparisons together on desktop,
with separate defense activity/rating context and linked six-team inspection.
Coverage bars show matches with reports / identified matches, never confidence.
Conflicting numeric observations have separate marks; subjective ratings remain
individual observations. Both alliance tabs use three profiles across desktop,
with observation histories and disputes collapsed. Technical audit stays in Evidence.

Preview saved results without retrieval or paid generation:

```bash
.venv/bin/python competition_web.py --preview-qm70 --port 8892
```

Open http://127.0.0.1:8892/. Stop any older process on that port first, or choose
another free port. Restart the server after changing presentation source files.

### Offline strategy calibration and capability summaries

`team_strength_summaries.build_team_strength_summaries(annotated_strategy, payload)`
creates six human-facing summaries from the existing verifier-annotated combined
result and its exact payload. It is a separate preparation layer for a future UI;
this change does not wire it into or redesign Results. The existing Phase 7A JSON,
text exports and detailed strategy/audit files are unchanged.

Each robot has `teamNumber`, `alliance`, `roleOrThreat`, `strengthSummary`,
`matchupContext`, `whyItMatters`, `tacticalResponse`, `keyMetrics`, and
`uncertainties`. Metric facts contain their units, historical source designation
and strategy-citation flag; raw paths and identifiers are excluded. All three
opponents receive context even when the strategy supplies no named threat.

Calibration rules:

- A highest supplied metric **on one alliance** does not establish globally strong
  capability. Comparisons name the metric, alliance and opposing comparator.
- Numeric gaps use exact decimal subtraction of supplied historical values; they
  are descriptive comparisons, not new scouting statistics, weighting or forecasts.
- There are no validated universal cutoffs for modest, moderate, strong or weak.
  The deterministic view uses explicit values and smaller/larger gaps instead of
  arbitrary tiers. Combined prompt `7B.prompt.5` permits qualitative magnitude only
  with explicit comparator evidence, never as a preset class. It still forbids
  copied numeric values in model prose; Python displays those supplied values.
- Missing comparators prevent a complete alliance-leading claim. Ties remain ties;
  zero remains a supplied value, not proof of absent capability. Historical sample
  coverage is unknown and historical/current-event sources may overlap.
- No role, defense target or counterplay is chosen from these comparisons. Existing
  surviving actions are attributed or withheld. An additional contextual metric
  is not labeled as model-cited tactical evidence.
- Material disagreement is checked through the existing verifier against the exact
  cited team/match/metric. Affected recommendations are qualified. Other event
  disagreements are disclosed separately, without averaging or selecting a scout.
- A conservative lexical screen withholds technical text and unsupported strength
  adjectives from the new summary surface; it does not rewrite the saved model text.
  This screen is not a general semantic verifier, and source verification does not
  prove tactical correctness or present capability.

Offline tests cover all six saved QM70 robots, exact local/cross-alliance gaps,
all-opponent coverage, missing/zero/tied values, disagreement scope, suppressed
prose, units, identifier exclusion and unchanged saved audit artifacts. Prompt
contract tests do not prove how a future model call will behave. No paid call is
needed to build or test these summaries.

### Interactive Ronin Results

The current Results presentation uses four main modes: **Overview**, **Our Alliance**,
**Opponent Alliance** and **Analysis**. **Source audit** is a secondary disclosure,
not a navigation mode. The existing detailed report and evidence verification
remain available without changing their content.

Overview includes a clickable six-robot matchup, a selectable Auto / Primary Teleop /
Endgame plan, role-linked contribution widgets, a shared robot inspector, critical
checks and a switchable scoring/auto/feeding exhibit. Selecting a team coordinates
focus and chart highlighting across modes. Hover and keyboard focus temporarily
highlight the same team; selection remains after leaving the control. Alliance
workspaces show one selected robot at a time and use the existing deterministic
calibrated summaries. Source labels and complete observations are secondary.

Graphics use shared-scale dot plots, nearest supplied same-alliance scoring pairs,
literal coverage segments and separate scout observations. A graphical pair is a
metric comparison, never a defensive assignment. There are no alliance totals,
capability composites, predicted outcomes or averaged scout reports. Conditional
IF/THEN diagrams display only the existing explicitly structured adjustments; saved
QM70 contains no such structured entries and keeps that state visible.

Presentation files: `competition_results_view.py`, `competition_results.css`, and
`competition_results.js`. Existing server orchestration and saved-preview loading
only attach the existing summary builder's output; they do not change generation,
paid consent, retrieval or verifier behavior. No new dependencies were introduced.

Use the read-only saved preview for design inspection without API calls:

```bash
.venv/bin/python competition_web.py --preview-qm70 --port 8893
```

Open http://127.0.0.1:8893/. Choose another free port if necessary; restart an older
preview process to load changed source. The saved strategy itself is not regenerated.

### Request review and local credentials

Preparation retrieves scouting and measures a request; it does not contact OpenAI
and does not require an OpenAI key. The review screen shows literal per-team
coverage, the estimated allowance, and whether an OpenAI key is configured in the
server process. Configured does not mean that the key, billing or account access
has been validated. The generation button also requires explicit consent for the
reviewed request. Existing request binding and no-retry protections still apply.

`competition_web.py` loads the project `.env` at startup. An already-set process
environment variable takes precedence (`load_dotenv` does not override it).
Generation reads `OPENAI_API_KEY` on the server; no key is sent to browser code.
After adding/changing a key, restart the server and prepare the match again.
Never paste keys into the browser or chat. `.env` and generated outputs remain
ignored by Git. A missing-key error means no OpenAI request was made.

While processing, an indeterminate bar and elapsed time identify the active
operation. The server does not stream substage progress, so the UI does not claim
a percentage or fabricate completed fetch/verification stages.

### Collection readiness and historical source snapshots

Request review distinguishes report listings from usable scouting content. It
shows reports with at least one valid known metric (including an explicit zero)
and reports with nonempty timelines. Empty objects/arrays, nulls, invalid metric
types, and unknown-only metric objects do not establish usable known metrics.
These are collection counts, not confidence scores. A populated timeline is not
proof of valid events or tactical meaning; the existing verifier still applies.
Raw reports and Phase 6 strategy/evidence transformations remain unchanged.

Preparation now GETs the verified tournament-source setting before and after
retrieval. If either read fails or the selections differ, no request becomes ready
for payment. Stable boundary checks do not prove that settings never changed in
between. No source-setting writes are made. The selection is saved in the ignored
request folder as `scouting_sources.json` and in `combined_preflight.json`, alongside
the request hash and deterministic `collectionReadiness` counts. This audit
metadata is not added to the LLM request. Older saved requests without a snapshot
remain labeled unrecorded; prepare again for current sources and readiness.

The selected tournaments are not necessarily every available tournament. The
review warns when the current event is outside the historical selection; source
filtering may affect report-detail access too. Playoff mapping and new-report
ingestion delay remain unverified. Freshness needs a supervised real scouting
submission check; no submission or freshness claim is simulated by these checks.

### Past runs

Use **Past runs** in the header to browse completed strategies saved under
`output/web/`. The newest runs appear first, with match, alliance, and saved time.
Opening a run reads local files, checks request/payload hashes, and repeats the
existing offline evidence verification before rendering the current Results UI.
It makes no Lovat/OpenAI request, writes no generated files, and does not create
or consume paid approval in the current session. A changed/inconsistent result
is refused rather than repaired. Existing suppression rules still apply.

Preparations without `combined_strategy.json` are not completed runs. Missing or
corrupt files cannot be reopened; they are not deleted. CLI Phase 6F/6G directories
outside `output/web/` are not indexed by this first history browser. No deletion,
regeneration, or import action is provided. Restarting the app preserves history.

### Available match data and plain strategy wording

New preparations include accessible qualification (`QM`) and elimination (`EM`)
scouting. Both identifiers are now verified in Lovat's deployed frontend, and both
match types can be selected. Qualification and elimination match numbers remain
distinct. Unknown future match types still require verification. No reports are
excluded because of match stage, completion flags, or external-report counters.
No stage weights, averaging of disagreements, or new robot scores are introduced.

A match returning no reports is recorded separately from a failed request. Usable
scouting from other matches is retained. If a team has neither usable known metrics
nor populated timelines, the review shows **No usable event data**; this does not mean
poor robot performance. Gaps in otherwise available scouting remain visible.
Older saved runs are not refetched or rewritten; prepare again for new coverage.

Combined prompt `7B.prompt.6` requires short, direct drive-team language: action,
reason, and any necessary confirmation. Technical evidence identifiers remain in
the structured audit. The historical-only Phase 5 prompt is unchanged. Offline
prompt-contract checks establish that the instructions are present; they do not
prove a model will always follow them. No new paid run is required for installation.


### Connected Results and starting another match

The normal local web app renders the verified strategy with clickable team bubbles,
phase-specific plans, shared robot/opponent explanation rows, and gold highlighting
only for a surviving assignment explicitly called primary scorer. Gold is a role
label, not an inferred ranking. The 2026 field reference is optional, labeled, and
contains no invented robot positions or routes. No prototype-specific team numbers,
metrics, or tactics are used in the live renderer.

Use **New match** in the header to return to event selection. This clears the active
selection, preflight and paid-approval eligibility; it does not delete saved runs.
**Past runs** reopens a completed result with the current presentation, without a
new scouting fetch or paid call. A new match still requires preparation, successful
preflight, and explicit approval before its single paid generation.


### Phase 8: local hardware profiles / pit scouting

Start without a startup API request:

```bash
.venv/bin/python competition_web.py --port 8773 --no-event-refresh
```

Open `http://127.0.0.1:8773/?view=hardware` or use **Robot Profiles** in the header.
Enter team, season and optional observed event key. Save one characteristic at a
time with its source, observation date and verification status. Independent entries
are retained; conflicting confirmed values are disputed. To correct a record, choose
it under **Correct an earlier observation** and keep the same field/event context.
Blank/Unknown is not No; hopper zero remains a real value. Hybrid is supported.

Data persists in ignored `local_data/hardware/profiles.sqlite3`, independently of
Lovat and generated outputs. Back up this directory before moving machines.
Our/Opponent Alliance panels link to these profiles and explicitly label them as
current pit scouting **not used in the generated strategy**. P2 model context,
hardware citations, photos and disconnected-phone synchronization are not implemented.
Phone layouts are provided, but the server remains loopback-only: no LAN exposure,
login or shared-device access is enabled. No hardware observations are sent to AI.

### Scout Hub and Strategy Center

The default page is now **Scout Hub**, for pit and match scouts. **Lead tools** links
to hardware review, profiles, coverage, link settings and the existing **Strategy Center**.
These are navigation choices, not authenticated roles. The app remains localhost-only.

```bash
.venv/bin/python competition_web.py --port 8773 --no-event-refresh
```

- Scout Hub: `http://127.0.0.1:8773/`
- Strategy Center: `http://127.0.0.1:8773/?view=strategy`
- Lead tools: `http://127.0.0.1:8773/?view=lead`

The actual Google Form responder link is configured locally; editor URLs are rejected.
Lovat scouting opens its verified Collection install/start page, with instructions for
using the installed app. Opening either destination never confirms submission.
CSV exports can be pasted, column-mapped and staged unverified for explicit review.
Valid pit answers save directly as attributed pit reports; public research approval remains separate. Private Sheets sync can
be enabled after IUSD Google sign-in and explicit mapping; it is not active by default.
Hardware-aware AI citations, LAN access and authenticated team permissions remain unfinished.
See [Scout Hub setup and review instructions](docs/SCOUT_HUB.md) for limits and workflow.


Robot Profiles now displays public TBA media inside the app. Open a team/year and
choose **Load robot media**. The app reads that public team's year-specific
Photos & Videos section once, then caches supported Imgur photo URLs and YouTube
embed IDs under ignored `local_data/hardware/research_media/`. Refresh is manual;
failed refreshes retain the previous cache. Images/videos still require access to
the media host. No TBA API key, paid model request, Lovat call, automatic mechanism
classification, or hardware-claim update occurs. Unknown/unsupported media formats
are not embedded. Other research sources remain links; their content is not yet
collected into profiles automatically.

### Connected hardware sources and pit responses

Lead Tools → **Pit data connection** configures private, read-only IUSD Google
Sheets imports. Automatic checks can save new form answers every minute while the
app runs, after school-approved Google sign-in and explicit column/date mapping.
It is not active until setup is completed. Pit answers update Robot Profiles
without per-answer lead approval; conflicts remain visible.

Robot Profiles can read explicit labelled hardware specifications from a supplied
Chief Delphi topic or raw GitHub technical document. Findings retain supporting
text and source URLs and enter the same review queue; they are never automatically
confirmed. General web discovery, visual hardware recognition and hardware-aware AI
strategy integration remain unfinished. See [hardware connection setup](docs/HARDWARE_CONNECTIONS.md).

### Lead password and source-backed robot profiles

Run `.venv/bin/python set_lead_password.py` to choose the local lead password.
The normal web app now enforces lead sign-in for strategy, settings, imports and
hardware edits; Scout Hub and read-only Robot Profiles remain available to members.
No password is configured automatically. See [lead access](docs/LEAD_ACCESS.md).

On a profile, signed-in leads can select **Find hardware research**. The first
live-verified source chain is 4414's 2026 TBA → Chief Delphi → team technical binder,
which supplies cited shooter, turret and swerve facts. Other teams need supported
technical source material; missing facts are not invented. These facts update the
hardware profile, not the AI strategy payload. See [source discovery](docs/HARDWARE_CONNECTIONS.md).

## Phase 9 — one responsive website and PWA foundation

The default page is Scout Hub. Regular scouts can open the configured pit responder
form, find the verified Lovat Collection destination and read Robot Profiles.
Lead sign-in opens Strategy Center, saved runs, coverage and hardware review.
Administrator sign-in separately controls external links and Sheet connection
settings. No real member accounts, invitations or production login provider exist.

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python set_lead_password.py
# Optional administrator setup, performed privately:
.venv/bin/python set_lead_password.py --role admin
.venv/bin/python competition_web.py --port 8773 --no-event-refresh
```

Open **http://127.0.0.1:8773/**. This stays on this computer. `--no-event-refresh`
uses cached event metadata at startup; manually opening/preparing an event still
uses the existing read-only Lovat pipeline. No strategy is generated until successful
preflight and explicit paid approval. The existing shared workflow is local-only;
it is not ready for simultaneous hosted users.

The manifest and public app icons support PWA installation where the browser offers
it. Chrome's **Install app** control appears only after its own install event.
Safari users can follow platform Add to Home Screen instructions after HTTPS
hosting is configured. Phones cannot reach a laptop's 127.0.0.1 address. Device
installation/standalone mode and cross-browser compatibility require separate
real-device validation; this phase does not claim them tested.

The worker caches only a small exact allowlist of public shell assets. Reports,
profiles, private strategy responses and credentials are never cached by it.
Offline submissions are not supported. New form/CSV imports wait as unverified
observations for lead review; previously accepted history is retained.

Read [local access](docs/LEAD_ACCESS.md), [PWA behavior](docs/PWA.md),
[storage/backup operations](docs/STORAGE_OPERATIONS.md),
[deployment blockers](docs/PHASE9_DEPLOYMENT.md) and
[validation results](docs/PHASE9_VALIDATION.md).
