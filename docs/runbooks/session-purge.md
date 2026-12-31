# Removing sessions that ended long ago

Janua keeps a `sessions` row, with its address and browser, for every sign-in.
`apps/api/app/services/session_purge.py` removes the ones that ended long ago
(owner ruling, 2026-12-31). It is **off by default and nothing schedules it**.

| Setting (environment of the process that runs it) | Default | Meaning |
|---|---|---|
| `SESSION_PURGE_ENABLED` | `false` | Without `true`, `--apply` is refused (exit 2) and deletes nothing |
| `SESSION_PURGE_AFTER_DAYS` | `90` | How long an ended session is kept. A term shorter than one token lifetime is refused |

A row is removed only when its expiry **and** its revocation, if any, are both
older than the term. So these stay: every live session, however old its sign-in;
a session that ended recently; and a revoked one until its own expiry plus the
term, because until then that row is what refuses its tokens. The reasoning,
including reuse detection, is in the module's docstring.

It does not touch `activity_logs` or `audit_logs`.

## Before switching it on

1. Count, with the dry run inside an API container:

   ```bash
   python -m app.services.session_purge
   ```

   or with SQL, which gives the same figure at the default term:

   ```sql
   SELECT count(*) AS sessions,
          count(*) FILTER (
            WHERE expires_at < (now() AT TIME ZONE 'UTC') - interval '90 days'
              AND (revoked_at IS NULL
                   OR revoked_at < (now() AT TIME ZONE 'UTC') - interval '90 days')
          ) AS removable
   FROM sessions;
   ```

2. The owner rules the term and reads the count. Deleted rows come back only
   from a backup.
3. Run once with `SESSION_PURGE_ENABLED=true` and `--apply`. It is one `DELETE`
   in one transaction: it removes everything it counted or nothing.

Scheduling is a separate decision. The pattern to follow is
`infra/k8s/production/rotation-monitor-cronjob.yaml`: a `CronJob` that runs the
command in the API image, where any exit other than 0 fails the job.

## What people see afterwards

- «Recent activity» of an account, and a person's data export, no longer list
  the removed sessions.
- The total of sessions in the administrators' statistics goes down. The number
  of active sessions does not change.
