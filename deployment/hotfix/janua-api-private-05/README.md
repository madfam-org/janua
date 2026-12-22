# API release 05: the organization member list read

This private image is private release 04 plus one file:
`apps/api/app/routers/v1/organization_members.py` as merged in janua#925
(`6d37d1a7`). Its member list read, `GET /api/v1/organizations/{id}/members`,
runs on the request's session and answers its readers; before, it raised on
every call. The router's six other routes are unchanged.

The build verified its signed parent and the parent's copy of the file. It
also checked that the result is the parent plus exactly one layer, and that
the parent's tree with the new file applied equals the result's tree. A
negative control ran too: the parent fails the two new checks and passes the
one that shows nothing else changed, and the result passes all of them. A
separate read-only job retrieved the signed digest receipt, checked the
signer and source revision, pulled the exact image and compared the shipped
files. The build and the read-back ran on 2026-12-22 on the owner's word.
The private release record contains the review, source, build run and
detailed checks.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:2d235690a76fffc962822061cdbde0cd08f6a62e9fda928a7d2147e8f8f2f8cd` |
| Hotfix digest | `sha256:4aa39fd828f84ebdb79a9c97e04fdc1ef80f27d6d32d73217a427eef209bfaa4` |

Verify the deployed revision and running image through Enclii. Review any
rollback with the release owner, and preserve the active behavior when
replacing this image. The previous image is private release 04, in the same
package.
