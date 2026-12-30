# API maintenance release 12

Owner-approved private API release, 2026-12-30. This release uses the
production image for private release 10 as its parent and changes two files:
`services/webhooks.py` and `routers/v1/webhooks.py`, the same as the copies on
`main`. Each webhook event now goes only to the endpoints it is meant for. The
private build verified those two file changes and identical migrations and image
settings. An independent job verified the signed receipt, pulled the image by
digest and compared the installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:38d104d244b7189f3cba3cd78191273b6fda616a3ad63426ff43a378759f7c12` |
| Hotfix digest | `sha256:725cea00e7fff2983f5bd9c9885ca2cc24751672b586b1855efd28854e08b5dc` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
