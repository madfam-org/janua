# API maintenance release 02

This private image starts from private release 01. The build verifies its
signed parent, checks the reviewed application file changes and unchanged
migrations, and verifies the signed result. A separate read-only job
retrieved the signed digest receipt, checked the signer and source revision,
pulled the exact image and compared the shipped files. The private release
record contains the review, source, build run and detailed checks.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:616a4f23cf282437b6061020de228104fa2f50d451989898daf24c6e3636052e` |
| Hotfix digest | `sha256:4fc3b6777cf5211bc934b12b1aa8818e67cf6de8f01bf09b9144d5529b60ddb1` |

Verify the deployed revision and running image through Enclii. Review any
rollback with the release owner and preserve the active behavior when
replacing this image. The previous image is private release 01, in the same
package.
