# Phase 10: launch planning and current limitations

This project remains local and has not been deployed. Do not expose the development
server to the internet. Production startup is fail-closed until HTTPS, a persistent
data directory, server credentials and an identity provider are configured.

## Preferred sign-in

Use Google OpenID Connect, with administrator-approved identities in the server
membership database. Server roles and paid-generation permission are independent
of Google profile claims. Unknown Google identities are denied; nobody is
implicitly registered. Google requires a Cloud project, OAuth web client, consent
screen and exact HTTPS callback. See [Google's OpenID Connect documentation](https://developers.google.com/identity/openid-connect/openid-connect).
Provider access has not been configured or tested live. School-account policies
may require IUSD administrator approval. A secure, approved procedure is still
needed to bootstrap the first administrator and allowlist members.

## Hosting comparison (review pricing before purchase)

- **Render:** predictable instance sizing; paid services can attach a persistent
  disk. Render reports disks at $0.25/GB/month and gives an illustrative roughly
  $13/month Starter + small Postgres scenario as of July 2026, before growth and
  bandwidth. Free services cannot attach persistent disks. [Pricing](https://render.com/pricing)
  and [disk limitations](https://render.com/docs/disks).
- **Railway:** usage-based billing with a $5/month Hobby minimum including $5
  usage credit; extra resource usage is billed. Persistent volumes are available.
  Check current plan collaboration, storage, backup and usage charges before
  selecting. [Plans](https://docs.railway.com/pricing/plans),
  [volumes](https://docs.railway.com/volumes/reference).

For the first small team deployment, a single paid service with a persistent local
volume is the simpler candidate; choose Render for more predictable instance sizing
or Railway if its usage billing and workspace limits suit the team. Neither is
configured or purchased. API usage, Google Cloud, backups and outbound traffic
can add costs. The current server binds to loopback; each host's networking/proxy
model requires a reviewed adapter and staging tests before public launch. SQLite
must remain on one supported persistent local filesystem; multi-instance hosting
requires a tested shared relational-store migration.

## Remaining launch gates

1. Configure and validate Google OAuth, team allowlist, administrator bootstrap,
   role revocation and scoped paid permission against a staging account.
2. Test production proxy/host/origin handling on the selected host. Do not expose
   the current loopback development server directly.
3. Verify backup and restoration of BOTH SQLite databases, owner run directories,
   Google connection state and server secrets. Existing local outputs have not been
   automatically assigned to users or migrated.
4. Keep the hardware and platform databases on the same single-instance local
   persistent disk. The snapshot check and paid claim now hold a hardware write
   lock across the claim; do not use multiple replicas or a network filesystem.
5. Authorize the private Google Sheet connection and verify actual response
   mappings, dates, idempotence and review with a consented test submission.
6. Complete real iPhone Safari, Android Chrome and tablet tests: Scout Hub, external
   forms, lead sign-in, strategy preflight, Results, install/standalone and connection
   loss. External submissions must be confirmed in their respective apps.
7. Exercise monitored, consented staging end-to-end; do not make a paid call
   without explicit approval. Establish spending limits, alerts and recovery owners.

Hardware observations do not establish performance. Confirmed applicable,
undisputed claims can be added to the versioned strategy snapshot; the evidence
verifier checks references, not tactical truth. If paid request outcome is uncertain,
do not retry automatically. No Lovat source settings are changed.
