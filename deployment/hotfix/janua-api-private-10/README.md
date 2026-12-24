# API release 10: a member's role can be changed

Owner-approved private API release, 2026-12-24. This release uses the
production image for private release 09 as its parent and replaces one file,
`app/routers/v1/organization_members.py`, with this repository's copy from #941:
an organization's owner and active admins can change a member's role. There is no
migration. The private build verified that file as the only difference, with
identical migrations and image settings. An independent job verified the signed
receipt, pulled the image by digest and compared the installed files.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:d4c4539305b9bb7793efe3690e45fb7e3dd5ca32f086da5d012e270d0a130882` |
| Hotfix digest | `sha256:38d104d244b7189f3cba3cd78191273b6fda616a3ad63426ff43a378759f7c12` |

Check both API replicas and the synchronized revision through Enclii.
For an approved rollback, restore the previous digest from the same package
and verify both replicas again.
