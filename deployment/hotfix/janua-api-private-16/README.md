# API release 16: the recovery pages lead back to the app

Owner-approved private API release, 2026-12-31 (UTC). This release uses the
production image for private release 15 as its parent and lays four files
under `app/`. There is no migration and no new required setting.

| File | Copy | Change |
|---|---|---|
| `routers/v1/auth_recovery.py` | this repository's | #979 |
| `auth/hosted_locale.py` | this repository's | #979 |
| `routers/v1/auth_shared.py` | production's, with the new change only | #979 |
| `config.py` | production's, with the new change only | #979 |

When the dashboard or the admin app sent the person, the recovery page links
back to its sign-in page and the last page has a button to it. The app gives
its name only: the address comes from settings (`FRONTEND_URL`, and the new
`ADMIN_URL` with its default), and any other name gives no link. Every page is
unchanged for someone who names no app or comes from an OAuth client.

The links appear once the dashboard and the admin app name themselves, so their
pins follow this one.

`routers/v1/auth_shared.py` and `config.py` in this repository also hold
changes this release does not include. Build a successor's copies of those two
from the installed ones.

The private build verified those files as the only difference, with identical
migrations and image settings. An independent job verified the signed receipt,
pulled the image by digest and compared the installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:f483f28ad39cf4f59e68332910b3a81a1313a6a87f93480869b42e899bde1d8c` |
| Hotfix digest | `sha256:b9d1f54fb9327dad5d7a9b91da594f362b144abd746fd9cb28ff75020b284ca2` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
