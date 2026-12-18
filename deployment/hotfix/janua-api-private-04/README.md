# API maintenance release 04

Owner-approved private API release, 2026-12-18. This release uses the
production image for private release 03 as its parent. The private build
verified a single file change and identical migrations and image settings.
An independent job verified the signed receipt, pulled the image by digest
and compared the installed files. The review and build records stay private.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:a44646f490f1a7520b7ae121eec3c6e84fbe7bddec29a82cdf860948004f7ab1` |
| Hotfix digest | `sha256:2d235690a76fffc962822061cdbde0cd08f6a62e9fda928a7d2147e8f8f2f8cd` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
