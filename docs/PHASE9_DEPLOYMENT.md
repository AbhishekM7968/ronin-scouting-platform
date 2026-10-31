# Phase 9 deployment preparation — not deployed

The shipped server binds **only 127.0.0.1**. There is no public/LAN listener,
production login provider, named account system or team invitation flow. Do not
change the bind address or proxy this development process to the internet.

## Deployment architecture to implement after a host is selected

Use one Python application behind a managed HTTPS reverse proxy, a persistent
local volume for SQLite and private output files, and an established OpenID
Connect identity provider. Keep Scout Hub public or team-signed-in according to
team policy; strategy, output history and writes require server-verified roles.

Before enabling hosting, replace the local shared-passphrase boundary with named
identities. Validate provider signature, issuer, audience, expiry, state and nonce;
use authorization-code flow with PKCE. Map verified provider subjects to a
server-controlled role table. Never trust a query parameter, browser role switch,
unsigned identity header or email alone to grant access. Bootstrap the first
administrator through a protected operational procedure, not a public form.
User creation/invitations and provider configuration remain unimplemented.

The current backend has one shared active strategy workflow. The local gate
serializes it, so idle browser connections cannot block accepting other
connections while protected backend work stays serialized. **This is not
multi-user workflow isolation.** Implement user/workspace-bound prepared requests,
persistent paid-request idempotency and safe job status before hosting concurrent
leads. An in-process lock does not work across multiple worker processes.

## HTTPS and domain

Provision the chosen domain and TLS through the host only after approval. Enforce
HTTPS, Secure/HttpOnly/SameSite cookies, trusted host validation, no-store private
responses and a restrictive CSP. Configure the exact public origin; do not
blindly trust forwarded headers. The current loopback Origin/Host checks cannot
be reused unchanged behind a proxy. Add HSTS only when HTTPS/domain setup is
confirmed. Test OAuth redirects and service-worker scope on that actual origin.
No certificate, domain purchase, proxy exposure or deployment was performed.

## Persistence and migration

SQLite is suitable for one modest application instance sharing a local persistent
volume. All clients use the server; never copy a writable SQLite file onto each
phone. WAL/foreign keys/busy timeout and transactions are enabled. Do not place a
WAL database on an untested network filesystem. Use the explicit backed-up schema
migration and online backup procedures in [STORAGE_OPERATIONS.md](STORAGE_OPERATIONS.md).

If the host requires multiple instances or ephemeral disks, choose managed shared
storage (for example a relational database) only after defining/exporting the
existing claims, review items, revisions and conflicts. No cloud database or
untested data conversion is included. Existing profiles were not silently migrated.

## Configuration and secrets

- `LOVAT_TOKEN`: server-only API access. Do not change Lovat source settings.
- `OPENAI_API_KEY`, `OPENAI_MODEL`, reasoning/verbosity configuration: server-only.
- Google OAuth client path/token files: private server-side storage, read-only
  Sheets access, explicit account authorization; never publish response Sheets.
- Published pit responder URL and verified Lovat destination: administrator
  configuration, validated by the existing link module. No submission API is added.
- Local password hashes: ignored `local_data/lead_auth.json` and
  `local_data/admin_auth.json`. These are local test credentials, not production
  accounts, and must not be uploaded as hosted credentials.

Use host secret management with least privilege and rotation. Do not bake `.env`,
keys, SQLite, strategy artifacts or Google tokens into a public image/repository.
Keep hardware research and pit observations separate from performance/AI inputs.
New form/CSV imports remain unverified until reviewed; legacy accepted observations
are preserved with their original state. Installing the PWA does not grant a role.

## Logging, monitoring, recovery

Replace development access logging with structured, redacted events: request ID,
route category, duration, status, authorized identity/role and operation outcome.
Do not log request bodies, credentials, cookies, Authorization headers, CSV answers,
private strategy text or arbitrary query values. Retain audit changes separately
with access control. Monitor errors, failed sign-ins, storage space, backup age,
job latency, verifier failures and duplicate paid attempts.

Back up SQLite through its backup API and separately protect configuration and
private output files. Encrypt backups at rest, use restricted off-host retention
once approved, and test restore into a separate environment. Recovery: stop writes,
restore the verified snapshot to a new path, validate integrity and claim/revision
counts, restore appropriate secrets separately, invalidate sessions and run offline
checks before enabling traffic. Never overwrite the only live copy during recovery.

## Costs and launch gates

Budget separately for hosting, persistent volume, backups, identity provider,
monitoring and metered LLM usage. No hosting service has been purchased; no provider
costs are asserted. Existing preflight token/cost estimates remain approximate and
are not a spending cap. Retain explicit one-request approval, hash binding,
consumed approval, no automatic paid retries and evidence verification.

Launch gates: selected host/provider, named role management, isolated workflows,
HTTPS/trusted-origin tests, shared paid-request idempotency, backup restore drill,
secret/log review and real-device/browser installation tests. Phase 9 does not
claim these production gates are complete.

Security reference consulted: [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
