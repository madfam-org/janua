# API release 14: what a new account said about itself

Owner-approved private API release, 2026-12-30. This release uses the
production image for private release 13 as its parent and replaces three files
under `app/routers/v1/`. There is no migration.

| File | Change | Copy |
|---|---|---|
| `auth_signin.py` | #967, #969 | this repository's |
| `auth_schemas.py` | #969 | this repository's |
| `auth.py` | #967 | production's, with the renamed import only (this repository's also has #874) |

`user.created` carries `signup`: the app and the organization the account came
through, when the app named itself, and `adult_confirmed`, the person's own answer
to «I am 18 or older». Nothing new is required to open an account, and who
receives the event is unchanged. The
[webhook guide](../../../docs/guides/WEBHOOK_INTEGRATION_GUIDE.md) describes the fields.

This release goes before the dashboard that asks the question: an older API
ignores the answer.

The private build verified those files as the only difference, with identical
migrations and image settings. An independent job verified the signed receipt,
pulled the image by digest and compared the installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:36ffc3928dbeb21d9df2ec659f465cb7efe4c1eaeaa2c8b8f83e02893c1ec1a4` |
| Hotfix digest | `sha256:9c084f57aa3b2c98acb0b3e1cf9bad4c88830f77719d4e54a8e3c24583c1133d` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
