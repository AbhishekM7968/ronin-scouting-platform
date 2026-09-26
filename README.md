# Lovat AI

Phase 1 and Phase 2 only: a small Python command-line client that retrieves
Team 7447 analysis from the confirmed Lovat endpoint:

`GET https://api.lovat.app/v1/analysis/category/team/7447`

The program prints the entire parsed JSON response, preserving all fields and
values without assuming a schema or adding missing statistics. It does not yet
save responses to disk. Six-team retrieval, cleaned strategy data, and LLM
integration are deferred until the live single-team request succeeds.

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

Run the Team 7447 test:

```sh
python main.py
```

Success prints Lovat's JSON. Failure prints a safe error and exits with status 1.
Requests use Bearer authentication, a 5-second connection timeout and 30-second
read timeout. HTTP errors, network failures, redirects and invalid JSON are
handled without printing credentials or server error bodies.

Beach Blitz 2026 has tournament key `2026cabl`. This initial request does not add
an unverified tournament filter. Before adding event-specific retrieval, inspect
the actual Lovat network request (method, URL, query parameters and response
shape, with authentication redacted). No additional endpoints are assumed.

## Files

- `main.py`: loads the local `.env`, fetches Team 7447, and pretty-prints JSON.
- `lovat_client.py`: reusable authenticated client and readable API errors.
- `requirements.txt`: the two runtime dependencies.
- `.env.example`: token placeholder for local setup.
- `.gitignore`: excludes local credentials, environments, and Python caches.
- `test_lovat_client.py`: offline checks using fake responses, never live tokens.

Run offline checks after installing dependencies:

```sh
python -m unittest -v
```

Offline checks do not establish that a real Lovat request succeeds. Run
`python main.py` with your token before proceeding to Phase 3.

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
