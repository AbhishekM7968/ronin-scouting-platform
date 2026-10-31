# Local roles and protected access

The normal server and explicit saved-result preview both use the same server-side
access boundary. Anonymous scouts can use Scout Hub and read Robot Profiles.
Lead access unlocks Strategy Center, saved runs, coverage, review and hardware
edits. Administrator access includes lead tools and additionally protects external
link configuration, Google Sheet configuration and the Administration page.

This is a **safe local development/testing mode**, not named team authentication.
Shared passphrases do not identify individual members. Production accounts, role
management, invitations and a provider remain unconfigured. There is no role
selector that grants permissions without the matching server-side password check.

Choose/reset passwords privately in VS Code:

```bash
.venv/bin/python set_lead_password.py
.venv/bin/python set_lead_password.py --role admin
```

There is no default administrator password; the existing lead hash is preserved.
Use different passphrases. Each command stores only a salted scrypt hash in ignored
`local_data/lead_auth.json` or `local_data/admin_auth.json` (owner-only permissions).
Missing/corrupt configuration fails closed. Administrator setup is not required to
continue using existing lead strategy tools. Open Lead sign-in from Scout Hub;
Administrator sign-in is a separate link on that page.

Random server sessions expire after four hours, rotate on login and use
HttpOnly/SameSite=Strict cookies. HTTPS responses set Secure; the current local
server uses loopback HTTP. CSRF tokens are session-bound. Lock lead tools logs out;
server restart or a relevant password reset invalidates existing sessions. Five
failed attempts in five minutes temporarily block local sign-in. Password values
are not echoed by setup or included in URLs/logs/browser storage.

The server accepts only its exact loopback Host and expected Origin. Ambiguous
multiple page/action parameters are rejected. Direct private URLs and protected
POST actions are checked independently of visible navigation. Page rendering
resets request role/CSRF state after each request and serializes the existing shared
single-operator backend. See the deployment document before multi-user hosting.

Paid consent, request hashes, single-call behavior and evidence checks remain
unchanged. Signing in never approves a paid request. Form imports stay unverified
until a lead reviews them. Background Sheet reads, if separately configured, can
continue without a signed-in browser but cannot be reconfigured by scouts/leads.
Public hardware media refresh still loads only the existing allowlisted sources.

The gate cannot protect files from the laptop owner. No public or LAN exposure,
HTTPS hosting, account/invitation creation or provider connection was performed.
