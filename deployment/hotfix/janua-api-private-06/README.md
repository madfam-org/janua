# API maintenance release 06

Owner-approved private API release, 2026-12-22. This release uses the
production image for private release 05 as its parent. The private build
verified a single file change and identical migrations and image settings.
An independent job verified the signed receipt, pulled the image by digest
and compared the installed files. The review and build records stay private.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:4aa39fd828f84ebdb79a9c97e04fdc1ef80f27d6d32d73217a427eef209bfaa4` |
| Hotfix digest | `sha256:8c17e0c01c2094b78dad026bb9a409dad641720f9f9270dde36552785f3d8aa4` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
