# API release 03: Nauta's protected resources

This private image is private release 02 plus one file:
`apps/api/app/core/protected_resources.py` as merged in janua#919
(`e3bf38b2`). It registers two protected resources for Nauta's people MCP:
`https://erp.creatumundo.mx/api/mcp` and `https://app.nauta.quest/api/mcp`.
Both grant only `nauta.slice:read`. The MAP and simulator resources are
unchanged.

The build verified its signed parent and the parent's copy of the file. It
also checked that the result is the parent plus exactly one layer, and that
the parent's tree with the new file applied equals the result's tree. A
negative control ran too: the parent fails the new resource checks and
passes the ones that show nothing else changed, and the result passes all of
them. A separate read-only job retrieved the signed digest receipt, checked
the signer and source revision, pulled the exact image and compared the
shipped files. The private release record contains the review, source, build
run and detailed checks.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:4fc3b6777cf5211bc934b12b1aa8818e67cf6de8f01bf09b9144d5529b60ddb1` |
| Hotfix digest | `sha256:a44646f490f1a7520b7ae121eec3c6e84fbe7bddec29a82cdf860948004f7ab1` |

Verify the deployed revision and running image through Enclii. Review any
rollback with the release owner, and preserve the active behavior when
replacing this image. The previous image is private release 02, in the same
package.
