# Phase 9 implementation and validation

Validation date: October 30, 2026 (America/Los_Angeles).

## Implemented

- One existing Python WSGI app, public Scout Hub/Robot Profiles and server-protected
  lead workflow. No framework rewrite or native applications.
- Separate local lead/administrator credentials. Admin-only external link/Sheet
  configuration and Administration destination. No named user-account creation.
- Session-bound CSRF, rotated random sessions, logout/expiry/reset, rate limits,
  explicit Host/Origin validation, method restrictions and duplicate-parameter
  rejection. Both normal and explicitly requested saved-result servers use the gate.
- Threaded local HTTP connections with serialized backend access, fixing idle
  browser preconnections without concurrent paid workflow execution.
- Manifest, real-size PNG app icons, install event UI, safe public-shell worker,
  generic public reconnect page and honest browser connection banner.
- Phone/tablet CSS refinements retaining the desktop Results design. Mobile
  Results header scrolls instead of covering the plan; robot roster stays compact.
- WAL/busy timeout/foreign keys/private storage; explicit backed-up schema migration
  and online consistent backup tooling. Existing profiles were not migrated.
- New form/CSV answers stay unverified in review; legacy accepted records retain
  their original state and provenance. Reviewed conflicts/revisions remain visible.

## Offline suite

Final command: `.venv/bin/python -m unittest discover`.

**642 tests passed; 0 failures; 0 errors.** This is offline/fixture proof, not live
Lovat/OpenAI or real-provider authentication proof. No paid requests or external
scouting API calls were made during implementation/validation.

Coverage includes existing strategy/evidence/calibration/payment regressions,
request hash/approval consumption/no-retry behavior, missing credentials,
tokenizer/preflight failures, role/CSRF/session/access boundaries, URL/CSV/source
validation, saved Results compatibility, concurrent hardware updates, revision
conflicts, backup/restore and migration, imports remaining unverified, manifest
and PNG sizes, and executed shipped service-worker cache/navigation tests.

The gate tests also cover duplicate `view` parameters that previously could
make authorization and rendering interpret a URL differently; these now fail
closed. Client role parameters never upgrade a session. Lead credentials cannot
unlock administrator pages/actions; unauthorized direct mutation/paid requests
are rejected before backend work.

## Browser journeys (Chrome, local only)

Used disposable localhost8780/8782 fixture apps with synthetic team data and a
backend that raises instead of generating or requesting external scouting. The
preflight's 12,345-token/$0.127 values were **illustrative test fixtures**, not
measurements or quotes for a real match. Test accounts were temporary passphrase
fixtures, not created team identities.

Verified through visible UI:

1. Public Scout Hub, configured pit/Lovat links, return navigation and sign-in.
   Exact destinations and unconfigured states also covered offline. Did not submit
   an external form or report or validate Lovat/Google login on a physical phone.
2. Lead sign-in → Strategy Center → Orange County fixture event → six-team fixture
   match → alliance preview → Prepare Strategy → coverage/cost/approval preflight.
   Stopped before Generate; absent credentials left its control disabled.
3. Public profile lacks editor; authenticated test lead saved an unverified
   synthetic observation, opened its source, confirmed a separate observation,
   and saw retained history/confirmed state. Production profiles were not altered.
   Existing tests cover alliance hardware panels and separation from performance.
4. Logout returned to public Scout Hub. Separate administrator sign-in and
   Administration navigation worked. Direct unauthorized roles/writes/payments
   are covered by the offline gate suite rather than forced browser form tampering.
5. Protected saved Phase 6G QM70 preview required sign-in and rendered all Results
   modes without a model request. Data integrity/evidence verifier ran through the
   existing saved-preview loader.

## Responsive browser checks

Measured actual `window.innerWidth` and document scroll width at **390, 768, 1366
and 1920 CSS pixels**. No horizontal document overflow on Scout Hub, selected-match
preparation, preflight, hardware profile/editor, Overview, Our Alliance,
Opponent Alliance and Analysis. Inspected phone/laptop screenshots and native
controls; no physical-device touch or standalone runtime claim is made.

The first visual pass found a 632px sticky mobile context header. The corrected
header is static and the three robots of each alliance stay together. Checks do
not establish every expanded dialog/longest possible future data permutation.

## PWA browser proof and limits

Chrome fired its install event and displayed **Install app** on the local test
origin. Did not complete OS installation; no actual iOS/Android/standalone test.

The installed worker's generic public fallback appeared when the disposable
server was stopped. Its Try Scout Hub again link recovered after restart. It
showed no profiles, reports or strategy data. Private navigation is deliberately
not intercepted by the worker; a disconnected private URL uses browser-native
network failure. The browser online signal is not proof of external reachability.

A first worker version could mislabel canceled private navigation as offline.
Version2 limits fallback to unambiguous root/Scout Hub navigation, rejects aborted
fallback, and never handles paid POSTs or private responses. Fresh-origin browser
administrator navigation passed after this correction. Service-worker tests
execute its code and check the exact cache allowlist. Actual physical offline
Form/Lovat submission is neither supported nor claimed.

## Design scan

Impeccable detector: **0 anti-pattern failures**, 20 advisory type/radius notes
against the older design-system ramp. Preserved the requested robot bubbles and
existing desktop typography rather than redesigning them to silence advisories.
The design sidecar is older than DESIGN.md; it can be refreshed separately.

## Still partial / external configuration

- Production identity provider, named roles/member management and revocation UI.
- Independent per-user strategy workspaces/persistent paid-call idempotency across
  workers. Current backend intentionally remains one shared serialized workflow.
- Hosting/domain/HTTPS, production WSGI/proxy origin integration, monitoring and
  encrypted off-host backup schedule. No deployment or LAN exposure.
- Google OAuth authorization and a valid observation-date mapping before live
  Sheet reads; browser Google login alone does not grant Python access.
- Physical phone install/standalone, Safari/Firefox/cross-browser compatibility.
- Hardware-to-AI strategy integration remains separate/unimplemented as before;
  saving/confirming a profile does not silently change generated strategy evidence.
- Offline scouting submissions and private offline report storage are unsupported.

## Launch/review

```bash
.venv/bin/python competition_web.py --port 8773 --no-event-refresh --no-sheet-sync
```

Open http://127.0.0.1:8773/. These flags disable startup event refresh and background
Sheet polling; explicit event/preparation actions still use the existing read-only
Lovat client. The app was left running with these flags. No generation was made.
Lead sign-in uses the existing local password. Configure the separate administrator
password privately with `set_lead_password.py --role admin` if needed. No default
administrator secret was created.

## Files changed in this phase

Runtime: `lead_auth.py`, `set_lead_password.py`, `platform_admin_view.py`,
`app_navigation.py`, `competition_web.py`, `competition_web_view.py`,
`scout_hub_view.py`, `scout_admin_view.py`, `pit_connections_view.py`,
`hardware_store.py`, `hardware_db.py`, `scout_review.py`, `pit_sheet_sync.py`,
`pwa.py`; `web_assets/pwa/` manifest/worker/client/CSS/offline page/four PNG icons.

Presentation: `scout_hub.css`, `hardware_ui.css`, `competition_web.css`,
`competition_results.css`.

Tests: `test_lead_auth.py`, `test_phase9_journeys.py`, `test_pwa.py`,
`test_hardware_operations.py`, `test_pit_connections.py`, `test_scout_routes.py`,
`test_scout_hub_view.py`, `test_preview_connections.py`.

Documentation: `README.md`, `docs/LEAD_ACCESS.md`, `docs/PWA.md`,
`docs/STORAGE_OPERATIONS.md`, `docs/PHASE9_DEPLOYMENT.md`,
`docs/PHASE9_RESPONSIVE.md`, this report.

No dependency additions or strategy-engine changes in Phase9. The checkout
already had many unrelated modified/untracked files at the start; they were
preserved. Git remains dirty; nothing staged, committed or pushed. Generated
browser fixtures/screenshots/test logs stayed in temporary/ignored storage.
