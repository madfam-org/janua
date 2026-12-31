# API release 15: audit lines stay, and a session purge that is off

Owner-approved private API release, 2026-12-31 (UTC). This release uses the
production image for private release 14 as its parent and lays three files
under `app/`, all of them this repository's copies. There is no migration.

| File | Change |
|---|---|
| `routers/v1/audit_logs.py` | #974 |
| `services/session_purge.py` (new) | #972 |
| `services/token_revocation.py` | #972, one comment |

The audit log clean-up route is removed and its path answers 405. Listing,
reading, counting and exporting are unchanged. Retention will be a separate job.

The session purge is **off**. Nothing calls or schedules it, and it refuses to
delete unless `SESSION_PURGE_ENABLED` is `true`, which no manifest sets.
Switching it on is a separate decision, after a count: see the
[runbook](../../../docs/runbooks/session-purge.md).

The private build verified those files as the only difference, with identical
migrations and image settings. An independent job verified the signed receipt,
pulled the image by digest and compared the installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:9c084f57aa3b2c98acb0b3e1cf9bad4c88830f77719d4e54a8e3c24583c1133d` |
| Hotfix digest | `sha256:f483f28ad39cf4f59e68332910b3a81a1313a6a87f93480869b42e899bde1d8c` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
