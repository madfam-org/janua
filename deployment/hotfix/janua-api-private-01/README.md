# API maintenance release 01

This private image starts from row 19. The build verifies its signed
parent, checks a single application file change and unchanged migrations,
and verifies the signed result. The private release record contains the
review, source, build run and detailed checks.

| Field | Value |
|---|---|
| Package | `ghcr.io/madfam-org/janua-release` |
| Replaces | `sha256:7273f462f035b8aaa0010d414e813fb969dee742af46fa97203614a1d0d96a8f` |
| Hotfix digest | `sha256:616a4f23cf282437b6061020de228104fa2f50d451989898daf24c6e3636052e` |

Verify the deployed revision and running image through Enclii. Review any
rollback with the release owner and preserve the active behavior when
replacing this image. The previous package is `ghcr.io/madfam-org/janua-api`.
