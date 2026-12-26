# Ronin Scouting Platform

A Python web application for FIRST Robotics Competition scouting and match preparation, developed for Team 7447. It brings pit scouting, robot profiles, match data, and strategy review into one place.

## What it does

- **Scout Hub** links scouts to pit and match scouting tools.
- **Robot Profiles** combine team-reported pit observations with available Lovat match statistics and publicly listed robot media. Sources and unverified observations are labeled.
- **Strategy Center** prepares a match from scouting data, checks readiness, and lets an authorized lead review a request before optional paid AI generation. Evidence references are checked against supplied data; a valid reference does not guarantee sound strategy.
- **Saved runs and lead tools** support reviewing previous work and managing scouting connections.

The application uses Python, a server-rendered web interface, and SQLite for local persistence. Lovat, Google Sheets, Google Sign-In, and OpenAI are optional integrations that require separate configuration and access. Data availability depends on the connected accounts.

## Screenshots

These screenshots show the application running locally without external services. The robot profile uses fictional team and scouting data; no actual responses are shown.

**Scout Hub** gives scouts a starting point for pit and match scouting.

![Scout Hub with pit and match scouting cards](docs/images/scout-hub.jpg)

**Robot Profiles** organize observations and their sources for a selected team.

![Example robot profile showing fictional hardware observations](docs/images/robot-profile.jpg)

## Run locally

Use Python 3.10 or newer and a virtual environment:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python set_lead_password.py
python competition_web.py --port 8773 --no-event-refresh --no-sheet-sync
```

Open <http://127.0.0.1:8773/> on the same computer. The last two flags avoid startup event refresh and background Sheet polling. Live Lovat data requires a working Lovat token. Optional AI generation requires a separate OpenAI API key and explicit approval. Copy `.env.example` to `.env` when configuring integrations, and never commit real credentials.

## Test

```sh
python -m unittest discover -q
```

The suite uses fixtures and mocks for external services. Some tests open local loopback sockets; they do not require paid AI calls. Passing offline tests does not establish that external credentials, live services, or mobile devices work.

## Data and deployment

Local databases, credentials, generated output, and backups belong in ignored locations such as `local_data/`, `output/`, and `.env`. They are not included in this repository. Protect backups and check data permissions before sharing or hosting the application.

The production entry point and Google Sign-In setup are documented in [Render launch preparation](docs/RENDER_LAUNCH_PREPARATION.md). That document describes a deployment procedure, not a claim that a service is currently live. Hosting requires secure configuration, persistent storage, backups, and a review of access and billing. See [storage operations](docs/STORAGE_OPERATIONS.md) and [lead access](docs/LEAD_ACCESS.md) for more details.

## Limitations

Scouting is incomplete and can conflict. Missing data is not evidence of a robot’s capability or inability, and historical aggregates may not represent a selected event. Verify current capabilities with the team and drive team before using a strategy in a match.

Built for Ronin Robotics (FRC Team 7447), with data from participating scouting teams and configured external services.
