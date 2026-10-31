# Phase 10 team identity integration

## What is implemented

`team_auth.py` supplies an OpenID Connect authentication boundary using Authlib
OAuth2Session and joserfc signature verification. It is **not configured against a
real identity provider**. No real account, invitation or provider login was made.
The existing shared passphrases are a local-development mode, not team identities.

The integration requires authorization-code flow with S256 PKCE, one-use durable
state, a browser-bound correlation cookie, nonce, HTTPS and signed RS256 ID tokens.
It verifies signature, exact issuer, client audience, expiry/issued-at, subject,
nonce and applicable OIDC authorized-party/access-token-hash rules. Provider role,
group or email claims never grant local roles. Unrecognized subjects cannot sign
in; no member record is created automatically.

The server-controlled membership record supplies Scout / Lead / Administrator and
an independent `can_generate` permission. PlatformStore resolves the current
member record for each session, and member changes invalidate old sessions.
No query parameter or proxy header grants identity or permissions.

## Configuration required before provider testing

```text
RONIN_PUBLIC_ORIGIN=https://your-approved-host
RONIN_OIDC_ISSUER=https://your-approved-issuer
RONIN_OIDC_CLIENT_ID=provider-client-id
RONIN_OIDC_CLIENT_SECRET=server-only-secret
RONIN_OIDC_TRUSTED_ORIGINS=optional,explicit,https-origins
```

These are names/placeholders only; never put actual secrets into public files.
Register the exact callback `<RONIN_PUBLIC_ORIGIN>/auth/callback` with the chosen
provider. Requested scope is only `openid`; the application's member list controls
access. Exact metadata issuer and HTTPS endpoint origins are pinned. If an actual
provider's endpoints use different origins, an administrator must explicitly
configure those trusted origins. Redirects from metadata/JWKS/token endpoints are
not followed. Responses are bounded; no provider error bodies are shown/logged.

Dependencies: Authlib 1.9 API and joserfc 1.7 API (version bounds belong in the main
requirements file). No framework replacement is needed.

## WSGI integration contract

Wrap the protected application router with:

```python
TeamAuth(router, platform_store, OIDCConfig.from_env())
```

Keep PWA static serving outside this wrapper. TeamAuth handles `/auth/login`,
`/auth/callback` and `/auth/logout`; it authenticates rather than authorizes normal
application routes. The inner router **must enforce route/action permissions**,
CSRF, paid permissions and workspace ownership.

On a valid session it sets:

- `environ['ronin.user']`: current PlatformStore user dict (`id`, `issuer`,
  `subject`, `role`, `can_generate`, `active`, `revision`).
- `environ['ronin.session']`: durable session (`csrf`, `expiresAt`, `user`).

Compatibility aliases `ronin.identity` and `ronin.csrf` are also supplied. All four
keys are cleared before authentication so upstream data cannot assert them.
The raw session token is an opaque HttpOnly/Secure/SameSite=Lax `__Host-` cookie;
only its hash is stored server-side. Sessions last four hours; login rotates them.
Logout is POST-only with exact Origin and session CSRF. Auth flows expire after ten
minutes and are consumed once, including failed completion. Login initiation has
a durable global limit of 20 attempts per five minutes; the provider also needs
its own sign-in-abuse policies before launch.

Missing configuration returns an explicit unconfigured response for auth routes;
normal routes have no authenticated principal and must remain locked as needed.
Do not trust forwarded scheme/host from arbitrary clients. The production server
must provide the exact configured HTTPS origin through an explicitly trusted proxy.

**Logging:** Authorization codes appear in the callback query by the OIDC protocol.
Do not log raw request URLs/query strings for auth routes. Redact cookies, tokens,
provider credentials and response bodies. Do not persist access or ID tokens after
validating the identity. Never expose this unconfigured integration publicly.

## Verified locally

16 focused offline tests passed when initially delivered, including real RSA
signature validation with synthetic keys and mocked provider transport. Cases cover
PKCE, browser/state binding, replay/expiry, issuer/audience/nonce/time checks,
signature rejection, denied unknown members, separate roles/paid permission,
logout/CSRF/Origin, disabled memberships, throttling, host/scheme checks and generic
provider errors. They do not prove real provider configuration or production HTTPS.

Official references consulted:

- [Authlib HTTP/OIDC client](https://docs.authlib.org/en/stable/oauth2/client/http/index.html)
- [Authlib OpenID Connect claims](https://docs.authlib.org/en/latest/oauth2/specs/oidc.html)

## Launch acceptance still required

Choose/configure a provider, explicitly authorize the initial administrator and
members, test callback/error/logout/revocation with authorized test identities,
verify trusted proxy HTTPS/cookie behavior, and run two independent lead sessions.
Do not count synthetic offline users as real team account provisioning.

## Preferred Google provider

Google is the preferred future provider, subject to team approval and configuration.
Use its documented discovery metadata and explicit trusted endpoint origins; configure
an exact HTTPS callback and the team-controlled identity allowlist. No real Google
sign-in or member provisioning was performed. See [Google's OpenID Connect documentation](https://developers.google.com/identity/openid-connect/openid-connect).
