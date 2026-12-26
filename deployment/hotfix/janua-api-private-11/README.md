# API release 11: what the dashboard's screens ask of the API

Owner-approved private API release, 2026-12-25. This release uses the
production image for private release 10 as its parent and replaces six files
under `app/routers/v1/`. There is no migration.

| File | Change | Copy |
|---|---|---|
| `roles.py` | #955 | this repository's |
| `passkeys.py` | #956 | this repository's |
| `checkout_dhanam.py`, `organizations/schemas.py` | #960 | this repository's |
| `admin.py` | #957 | production's, with #957's change only (this repository's also registers #883's route) |
| `organizations/core.py` | #960 | production's, with #960's change only (this repository's also has #874) |

The private build verified those files as the only difference, with identical
migrations and image settings. An independent job verified the signed receipt,
pulled the image by digest and compared the installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:38d104d244b7189f3cba3cd78191273b6fda616a3ad63426ff43a378759f7c12` |
| Hotfix digest | `sha256:f6c2961b2501f636ebd6c9d6222cda82b4f1631c99122529ca888a393fc871ec` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
