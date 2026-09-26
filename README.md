# Lovat AI

Phase 4: enter three Red Alliance teams and three Blue Alliance teams to retrieve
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
fields. Missing fields stay absent and nulls stay null. Data is held in memory
and printed, not saved to disk.

Both single-team endpoints and six-team retrieval have been verified live by the
user. Phase 4 adds a separate strategy data representation. There are no AI
recommendations, rankings, overall scores, alliance comparisons, or frontend.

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
The program exits with status 0 once both representations are printed, even if
they contain team errors. Missing credentials or cancelled input exit with status 1.
Prompts go to stderr. Two labeled JSON sections go to stdout: `RAW LOVAT DATA`
and `STRATEGY DATA`. The full terminal output is therefore not one JSON document.

Requests use Bearer authentication, a 5-second connection timeout and 30-second
read timeout. HTTP errors, network failures, redirects and invalid JSON are
handled without printing credentials or server error bodies.

## Raw data and strategy data

`raw_match_data` keeps the complete parsed Lovat JSON returned by successful
complete-team requests, including unknown fields. It is never overwritten or
modified by normalization. The existing client still records an error instead
of partial data if either endpoint fails. Raw data is printed and retained in
memory for this run; it is not automatically saved to disk.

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
climb values. No live Phase 4 response shape has been verified here.

## Files

- `main.py`: loads `.env`, prompts for teams, retrieves the match, and prints both representations.
- `strategy_data.py`: pure normalization functions and interpretation notes; no API requests.
- `lovat_client.py`: reusable authenticated client and readable API errors.
- `requirements.txt`: the two runtime dependencies.
- `.env.example`: token placeholder for local setup.
- `.gitignore`: excludes local credentials, environments, and Python caches.
- `test_lovat_client.py`: offline checks using fake responses, never live tokens.
- `test_main.py`: offline input, six-team retrieval, failure-continuation, and output checks.
- `test_strategy_data.py`: offline normalization, missing data, tendencies, and raw-preservation checks.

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
