# Phase 10 durable platform state

`platform_store.py` provides a separate private SQLite database for identities,
sessions, owned strategy workspaces, exact prepared requests, approval/generation
claims and redacted operational events. It does not alter or migrate the hardware
database. No real users, provider accounts or invitations are created by this
module or its tests.

## Storage and permissions

Place the platform file under ignored `local_data/` on one application's local
persistent disk. Files are created owner-only (0600), foreign keys and a five-second
busy timeout are enabled, and WAL supports readers during short writes. Use one
shared server/database, not a separate SQLite copy on each device. Do not put a WAL
database on an untested network filesystem. A multi-replica host needs a separately
chosen and tested shared database migration; that is not included here.

A new platform database is initialized at schema version1. Existing unversioned or
future platform databases fail closed; there is no silent conversion of an unknown
file. Future versions must add an explicit, backed-up forward migration before
changing this version. Existing hardware version0/1 migration remains independent.

## Identity and session boundary

User IDs are a deterministic hash of the provider issuer and subject. Roles and
paid-generation permission are server-controlled records; provider/browser role
claims are not automatically trusted. Store methods for editing users are an
internal trusted interface: the caller must require an administrator. Ordinary
workspace APIs always check the current enabled lead/admin role and ownership.
A scout cannot create or read a strategy workspace. Administrators do not gain
cross-owner workspace access merely by knowing its ID.

Only hashed random session tokens are stored. CSRF tokens and expirations live on
the server. Logout revokes a token, expiry rejects it, and changing/disabled members
invalidates existing sessions via their revision. OIDC state/nonce/PKCE flows are
short-lived and atomically consumed once, including failed/wrong-browser callbacks.
Login attempts use a durable bounded-window limiter keyed by a hashed caller key.
No identity provider calls occur in this module.

## Strategy lifecycle

- `create_workspace(owner,state)` creates an opaque ID owned by one enabled lead.
- `get_workspace(id,owner)` and `list_workspaces(owner)` enforce ownership.
- `save_workspace(...,expected_revision)` uses compare-and-swap and clears prior
  prepared requests/approval whenever input changes. It refuses changes while an
  attempt is claimed.
- `prepare_request(...,prepared,hardware_hash,expected_revision)` stores a frozen
  request whose canonical fingerprint matches the supplied hash. Unmeasured input
  or preflight blockers cannot become ready.
- `approve_request(id,owner,request_hash)` records an exact explicit approval.
- `claim_generation(...,consent=True)` may instead approve+claim atomically. At
  claim time it checks current role, enabled status, paid permission, owner,
  request identity and hardware fingerprint in one immediate transaction.

A unique request fingerprint across the platform guarantees that two workers or
users cannot issue the same exact request twice. This is deliberately conservative:
identical requests are not automatically retried after any attempted claim. A
provider call must happen only after the transaction returns the frozen prepared
request. Do not send a client-rebuilt request.

The claim is committed **before** the provider call. `finish_generation` records
`succeeded`, `failed` or `uncertain`, with result references/usage when available.
It can save the outcome of an already-authorized call even if its owner was
revoked while the call was in flight, but that owner can no longer read it.
A claimed/uncertain state after a crash is not evidence of zero cost; it remains
blocked. There is no lease timeout, automatic reset, startup reapproval or paid
retry. The application must show uncertainty and ask a lead to investigate
provider usage before preparing a genuinely different request.

The integration layer owns safe output paths scoped to the authenticated owner;
client-supplied filesystem paths or arbitrary workspace IDs are not authorization.
Keep private snapshots/results out of web static assets and the PWA cache.

## Backups and restoration

`PlatformStore.backup(new_path)` uses SQLite's online backup API and checks database
integrity/foreign keys. It includes users, private request data, review-independent
state and generation claims. Backups are sensitive, owner-only and never replace
an existing file. The hardware store and private output directories require their
own backups too.

`restore_platform_backup(snapshot,new_path)` restores to a **new** file, checks the
supported version/integrity, clears restored sessions and pending authentication
flows, and preserves generation claims and uncertain outcomes. It never overwrites
the running database or reissues a provider request. Stop the application, restore
to a new path, verify state, point configuration at the restored file, then require
users to sign in again. Keep the original until a recovery drill is complete.
Encrypt and restrict off-host backups once a host/retention policy is authorized.
No off-host backup or production recovery operation was performed in this phase.

## Verified offline

Synthetic tests cover durable/revoked/expired sessions, role changes, one-use OIDC
flows, throttling, independent owners, forged IDs, compare-and-swap races, exact
approval, hardware invalidation, two-worker one-call claiming, global duplicate
blocking, crash uncertainty, disabled-owner bookkeeping, backup and restoration,
private permissions and unsupported schema rejection. These are module/integration
primitives, not a claim that real provider login or deployment was exercised.
