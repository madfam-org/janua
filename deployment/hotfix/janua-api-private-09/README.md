# API maintenance release 09

Owner-approved private API release, 2026-12-24. This release uses the
production image for private release 08 as its parent. The private build
verified two file changes and identical migrations and image settings. An
independent job verified the signed receipt, pulled the image by digest and
compared the installed files. The review and build records stay private.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:6a02da29c054b985484e38e690ba65f1fb5b85caefcc74795c303a9ce97b5e21` |
| Hotfix digest | `sha256:d4c4539305b9bb7793efe3690e45fb7e3dd5ca32f086da5d012e270d0a130882` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
