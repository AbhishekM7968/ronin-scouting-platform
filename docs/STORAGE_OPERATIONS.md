# Hardware storage and shared use

The website keeps hardware claims, revisions, import originals and review history
in `local_data/hardware/profiles.sqlite3`. A server deployment must place this
directory on a persistent disk, owned by the application user. It must not be
served as static content or committed to Git.

## What is implemented

- Append-only claims and same-field revision references; earlier records survive.
- Confirmed, unverified, disputed, reported and source-supported status preserved.
- Conflicting independently confirmed/source-supported records stay disputed.
- Google Sheet/CSV imports now remain unverified in the review queue. Only a
  lead's explicit source review creates a confirmed hardware claim. A value such
  as Unknown never establishes capability or incapability.
- Existing automatically accepted pit reports remain readable for audit. They
  are not silently rewritten as newly confirmed or deleted. The legacy automatic
  acceptance function fails closed for new imports.
- SQLite foreign-key checks, a five-second busy timeout, WAL reader concurrency
  and short `BEGIN IMMEDIATE` write transactions. Concurrent edits cannot both
  supersede the same old claim.
- New databases use schema version 1. Existing compatible version-0 databases
  continue working and retain their version marker until explicit migration.
- Private database and backup file permissions. No database records are printed
  by the maintenance commands.

This is shared storage only when clients use **one server and its local disk**.
Do not share the database file through Google Drive, Dropbox, NFS, SMB or multiple
uncoordinated application replicas. WAL does not make a network filesystem safe.
Application-level request state still needs a separate production multi-user
review before concurrent lead operation or deployment; a database test is not
proof that the entire strategy engine is multi-user safe.

## Back up

Choose a new destination every time; existing files are never overwritten:

```bash
.venv/bin/python hardware_db.py backup local_data/backups/hardware-before-phase9.sqlite3
```

The command uses SQLite's online backup API, includes committed WAL data, checks
database integrity and foreign-key references, and creates a complete independent
snapshot. Copying just a live `.sqlite3` file can omit WAL transactions; do not do
that. A hardware backup includes the review queue and original imported answers,
but not uploaded media, OAuth credentials, source caches or strategy output.
Back those directories up separately with appropriate privacy controls.

Run backups on the future host's scheduler, encrypt off-host copies, restrict
access and set a retention policy. Scheduling and off-host backup storage have
not been configured or exercised in this phase.

## Explicit migration

No existing hardware profile was migrated or rewritten during Phase 9. For a
compatible legacy database, an operator can run:

```bash
.venv/bin/python hardware_db.py migrate --backup local_data/backups/hardware-schema0.sqlite3
```

This validates the old claim schema, creates and checks a fresh backup, then
marks version 1 in a short transaction. Version 1 does not change claim columns
or values. Unknown/future schemas are rejected. Re-running a completed migration
is a no-op. A migration failure never overwrites an existing backup.

Future migrations must increment the version, define a tested forward path and
recovery procedure, and take a consistent backup before touching data. Moving
to PostgreSQL is not implemented and should wait for the hosting decision and a
tested row-for-row migration tool.

## Restore / recovery

1. Stop the application and ensure no background Sheet import is running.
2. Keep the failed database, its WAL/SHM companions and a new incident backup for
   investigation. Do not delete or overwrite them.
3. Copy the selected validated snapshot to a **new local database path**.
4. Check `PRAGMA integrity_check` and `PRAGMA foreign_key_check` using SQLite;
   read representative profiles and review records from the restored copy.
5. Configure the application to use that restored path only after checking
   permissions and available disk space. Keep the original store for rollback.
6. Reconcile any submissions received after the chosen snapshot; do not fabricate
   missing records or automatically mark them reviewed.

Automated restore switching is intentionally not provided. Tests restore a backup
into a temporary store and compare profiles, revisions, conflicts and review
items; production recovery and off-host storage remain operator responsibilities.
