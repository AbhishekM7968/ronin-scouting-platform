# Phase 10 local integration — validation

## Status

The implementation remains local and is not approved for deployment. Google
identity provider configuration and real team memberships are absent. No real
accounts, invitations, paid API requests, Lovat requests, deployment or Git
commits were made during the Phase 10 continuation.

- Google-compatible OIDC/PKCE implementation uses Authlib and joserfc. A trusted
  provider's verified identity is checked against the server-side member table;
  the provider does not assign roles or paid permissions. Local tests use mock
  tokens/provider fixtures. No real Google sign-in was tested.
- Owner-bound workspaces and session records use SQLite transactions and revision
  checks. Tests cover two separate fixture identities, persistence after rebuilding
  the router, forbidden foreign workspaces and saved-run paths.
- Exact prepared request hashes, authorization, explicit consent and a durable
  atomic claim guard paid generation. Tests simulate two workers and verify one
  mocked provider invocation, followed by the actual evidence verifier and saved
  result reopening. An uncertain result is not retried automatically.
- Confirmed, applicable, undisputed hardware is frozen into an optional versioned
  request snapshot with scalar evidence references. Unknown, unverified and
  conflicting values are excluded. Existing saved-result tests remain green.
- Deterministic readiness checks distinguish empty/zero-only aggregates from
  usable scouting and report missing sources, partial coverage and retrieval time.
- Google Sheet/CSV responses remain unverified until lead review. Actual Sheet
  authorization and end-to-end response synchronization are unconfigured.
- Automatically discovered hardware source claims are newly stored unverified;
  previously recorded claims remain preserved.

## Test result

`.venv/bin/python -m unittest discover`: **747 passed, 0 failures, 0 errors**.
Tests use synthetic fixtures and mocked provider calls. They include local HTTP,
OIDC tokens, permissions, CSRF, migrations/backups, concurrency, request hashes,
PWA caching, saved-result compatibility and evidence verification.

A new interactive browser end-to-end pass was not possible in this continuation:
browser-control tooling was unavailable. Previous Phase 9 browser evidence is
not proof that the new Phase 10 UI was tested. Physical iPhone and Android checks
remain pending. The current local app was restarted with event refresh and Sheet
polling disabled; startup is not proof that live Lovat credentials work.

## Launch blockers

See PHASE10_LAUNCH.md. Most importantly, hardware snapshot freshness and paid
claim are checked in separate SQLite transactions/databases, leaving a concurrent
hardware-edit race that must be closed before hosting. The selected host's HTTPS
proxy, Google Cloud OAuth/allowlist bootstrap, backups and real-device testing
must also be validated. Existing local runs were not automatically migrated to
individual member ownership. Hardware evidence verifies source references and
values, not the correctness of every tactical inference.

## Main Phase 10 files

Added: `team_auth.py`, `platform_store.py`, `workspace_web.py`,
`durable_strategy.py`, `production_web.py`, `hardware_strategy.py`,
`match_readiness.py`, and their `test_*.py` suites.

Integrated: `competition_web.py`, `competition_web_backend.py`,
`competition_review_view.py`, `combined_ai_workflow.py`,
`combined_evidence_schema.py`, `combined_evidence_verifier.py`,
`combined_strategy_llm.py`, `combined_strategy_prompt.py`,
`combined_strategy_report.py`, `hardware_store.py`,
`robot_research_discovery.py`, `platform_admin_view.py`, `requirements.txt`,
and relevant existing regression tests.

Documentation: `docs/PHASE10_AUTH.md`, `docs/PHASE10_STORAGE.md`,
`docs/PHASE10_LAUNCH.md`, and this file. The workspace already contained many
uncommitted files before this phase; they were preserved. Nothing was committed
or pushed.
