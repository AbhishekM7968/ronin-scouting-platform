# Render launch preparation

**Prepared locally; not deployed.** Render terminates public TLS and redirects
public HTTP to HTTPS. Render mode uses the configured public HTTPS origin for
callbacks and cookie policy and discards forwarding headers. A matching Host is
required, but neither Host nor any forwarding header grants an identity. Google
sign-in, sessions, CSRF, current role and paid consent remain independently checked.
Other services in the same Render workspace and region may directly access the
app over the private network. They receive no privileges without a valid session;
they can replay stolen bearer cookies, as could any holder of those credentials.
Keep workspace services and logs trusted, restrict workspace membership, and use
private-network isolation where available. Direct private-network traffic to the
app is HTTP: do not send real credentials through that path. This architecture
depends on Render's public TLS edge; validate it in staging before real team use.

## Recommended setup after the blockers are resolved

- One paid Render Python web service, **one instance**, and one persistent local
  disk mounted at `/var/data`. Free web services cannot attach a disk.
- Set `RONIN_DATA_DIR=/var/data/ronin`; both SQLite databases and all strategy
  outputs must remain below this directory. The database lock relies on the
  same local filesystem; do not add replicas or mount a network filesystem.
- Build command: `python -m pip install -r requirements.txt && python setup_competition_tokenizer.py`. Start command:
  `python production_web.py --render`; this binds `0.0.0.0` on `PORT`.
  The tokenizer setup downloads the public vocabulary during build; strategy
  preparation only reads that local cache and makes no tokenizer download.
- Leave the HTTP health-check path unset to use Render's default TCP health
  check. Choose a service name first so the exact `onrender.com` origin is known.
  Creating the web service launches a deployment and requires user approval.
- `/healthz` and `/readyz` allow unauthenticated HTTP GET or HEAD requests with
  the configured Host header and return only a generic status. `/readyz` checks
  database integrity and write access; `/healthz` checks only the process. These
  exact paths do not reach the application router. Confirm Render's health-check
  behavior in an authorized staging environment before relying on it.
- Render's default TCP probe is the simpler initial health check and requires no
  forwarded headers. A successful TCP probe checks only that a socket accepts
  connections; it does not verify database readiness or application behavior.
- Render terminates HTTPS. Verify host validation, cookies, private-network
  access restrictions, and health checks in staging before using real team data.
- Persistent disks survive restarts, but are not a tested recovery plan. Use the
  SQLite online backup routines for both databases, protect copies of the outputs
  and configuration, store encrypted backups off-host, and test restoration.
  Do not roll back the platform database independently of generation claims:
  doing so can erase a consumed paid request and permit a duplicate. Recovery
  must reconcile claims against provider usage before generation is re-enabled.

References: https://render.com/docs/disks and https://render.com/docs/health-checks

## Server settings

Set secrets in Render's environment settings, never in Git or browser code:

| Variable | Purpose |
| --- | --- |
| `RONIN_PUBLIC_ORIGIN` | Exact HTTPS site origin, no trailing slash. |
| `RONIN_OIDC_ISSUER` | `https://accounts.google.com` for Google. |
| `RONIN_OIDC_CLIENT_ID` | Google OAuth web client ID. |
| `RONIN_OIDC_CLIENT_SECRET` | Server-only Google OAuth client secret. |
| `RONIN_OIDC_TRUSTED_ORIGINS` | `https://oauth2.googleapis.com,https://www.googleapis.com` (verify discovery metadata again before launch). |
| `RONIN_TRUSTED_PROXY_IPS` | Not used in Render mode; required only for the separate explicitly trusted local proxy mode. |
| `RONIN_BOOTSTRAP_GOOGLE_SUB` | One-time, verified numeric Google subject, used only by the operator command below; remove immediately afterward. |
| `RONIN_DATA_DIR` | `/var/data/ronin` on the persistent disk. |
| `RONIN_SHEETS_CREDENTIAL_FILE` | Absolute path of the server-only read-only Sheets OAuth credential, for example `/etc/secrets/google_sheets_token.json`. Do not commit or paste it in chat. |
| `LOVAT_TOKEN` | Server-only Lovat credential. |
| `OPENAI_API_KEY` | Server-only OpenAI credential. |
| `RONIN_DISABLE_PAID_AI` | Set to `true` for staging without an OpenAI key; server rejects generation. |
| `RONIN_PAID_GOOGLE_SUBJECT` | Numeric Google subject of the single approved paid strategy administrator. Missing or invalid values deny paid generation. Obtain and verify it privately using the existing subject-discovery process; do not use an email address. |
| `OPENAI_MODEL` | Approved model configured for the project. |
| `RONIN_ENCODING` | Optional tokenizer encoding; defaults to `o200k_base`. |

Use Render's Secret Files feature for the read-only Sheets authorization; keep the
file out of Git and only grant it access to the intended response spreadsheet.
The administrator can enter the sheet URL, tab, season and event in Pit data
connection and select **Sync pit responses**. Original responses are retained
separately, marked as team-reported, and exact repeated rows are deduplicated.
The import does not establish that submission time equals observation time and
does not convert reported statements into verified hardware claims.

Google's documented discovery example uses `https://oauth2.googleapis.com` for
token exchange and `https://www.googleapis.com` for signing keys, in addition to
the issuer. Verify current metadata before setting the comma-separated origins.
No secrets or account identifiers should be placed in this document.

## Google Sign-In setup

1. In Google Cloud, create or select the team's project and configure the OAuth
   consent screen. Choose the appropriate user audience; school policies may
   require administrator approval. Add permitted test users if applicable.
2. Create an **OAuth client ID** of type **Web application**. Once the approved
   Render hostname is known, register the exact HTTPS origin and callback
   `https://YOUR-HOST/auth/callback`. Use the exact hostname in `RONIN_PUBLIC_ORIGIN`.
3. Set the client ID and secret in the server environment. Do not paste either
   secret into chat. The app requests only the `openid` scope.
4. Create a **separate Desktop app** OAuth client in Google Cloud. Download its
   JSON file to the ignored local `local_data/` directory on your own computer.
   With project dependencies installed, run:

   ```sh
   .venv/bin/python discover_google_subject.py local_data/google-desktop-client.json
   ```

   Sign in with the Google account that will be admin. The helper verifies the
   signed Google identity token and intended OAuth client, then displays the
   verified account email and numeric `sub` on your computer. Confirm the email
   is yours. Do not share the OAuth JSON, tokens, screenshots, or the identifier
   in chat. The helper is tested with mocked Google responses; real Google login
   remains a staging test.
   On the authorized server, with `RONIN_DATA_DIR` configured and the verified
   subject temporarily set as `RONIN_BOOTSTRAP_GOOGLE_SUB` in the shell, run
   `python bootstrap_google_admin.py` once **in the running web service's
   dashboard shell**, which has the attached disk. Do not use a one-off job or
   pre-deploy command: those cannot access the service's persistent disk.
   It refuses to run if any membership
   or prior membership audit exists. Unset the shell variable afterward and close
   the shell. Avoid saving it as a persistent Render environment variable.
   The command never grants access to the first visitor.
5. After bootstrap, test sign-in, denial of an unapproved account, scout and
   scouting-lead restrictions, account disablement, and logout. Only an admin with
   paid permission may generate; a scouting lead's legacy paid flag is insufficient.

Google setup: https://developers.google.com/identity/openid-connect/openid-connect

## Device and team launch checks

- On iPhone Safari and Android Chrome: sign in, navigate Scout Hub, open and
  submit a test form in its own service, return to the app, and test installation.
- Confirm an ordinary scout cannot open private strategy or trigger generation.
  A scouting lead must not generate, even with a stale permission flag.
- As the admin, inspect match selection, scouting coverage, preflight, cost,
  explicit approval, and a saved result. Stop before payment unless approved.
- Test offline/reconnection and show that failed or uncertain requests do not
  automatically retry. Verify access revocation and sign-out on both devices.
- Give members the approved HTTPS link and their assigned role only after the
  staging checks, backup recovery drill, and launch authorization are complete.

Staging checklist: https://render.com/docs/ssh and https://render.com/docs/one-off-jobs
