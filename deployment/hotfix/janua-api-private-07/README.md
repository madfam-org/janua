# API maintenance release 07

Owner-approved private API release, 2026-12-23. This release uses the
production image for private release 06 as its parent and adds the four files
of #931, as merged at `c0a913e8`: at the session limit, the session that ends
is the one unused longest. The private build verified those four file changes
and identical migrations and image settings. An independent job verified the
signed receipt, pulled the image by digest and compared the installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:8c17e0c01c2094b78dad026bb9a409dad641720f9f9270dde36552785f3d8aa4` |
| Hotfix digest | `sha256:566e6310ee02e4fc0d9d227083142c8cdf88ada90c1b03c92dc2de3c70866ebb` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
