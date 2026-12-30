# API release 13: what the dashboard's screens ask of the API

Owner-approved private API release, 2026-12-30. This release uses the
production image for private release 12 as its parent and replaces six files
under `app/routers/v1/`. There is no migration. They are the six files of
private release 11, which was built on release 10 and never pinned.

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
| Replaces | `sha256:725cea00e7fff2983f5bd9c9885ca2cc24751672b586b1855efd28854e08b5dc` |
| Hotfix digest | `sha256:36ffc3928dbeb21d9df2ec659f465cb7efe4c1eaeaa2c8b8f83e02893c1ec1a4` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
