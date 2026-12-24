# API maintenance release 08

Owner-approved private API release, 2026-12-23. This release uses the
production image for private release 07 as its parent and adds the five files
of #933: an expired session is not treated as a current one. Four files are
the ones merged at `c5de0189`. `routers/v1/admin.py` is production's own copy
with #933's change only, because `main`'s copy also registers the route of
#883, which production does not run. The private build verified those five
file changes and identical migrations and image settings. An independent job
verified the signed receipt, pulled the image by digest and compared the
installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:566e6310ee02e4fc0d9d227083142c8cdf88ada90c1b03c92dc2de3c70866ebb` |
| Hotfix digest | `sha256:6a02da29c054b985484e38e690ba65f1fb5b85caefcc74795c303a9ce97b5e21` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
