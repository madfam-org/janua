# Owner-exception hotfix image: production's janua-api (row 19) plus janua#908,
# which reserves Dhanam's brand directory scopes `dhanam-brands:read` and
# `dhanam-brands:propose` (RFC 0083, owner ruling LG-13 of 2026-12-12).
# See README.md in this folder.
# Base: the exact image production runs (row 19, the jwt-bearer hotfix). One
# layer: apps/api/app/core/reserved_oauth_boundaries.py at SOURCE, replacing
# production's copy (the same file at cd7c54fa, row 17's source; rows 18 and 19
# did not touch it).
FROM ghcr.io/madfam-org/janua-api@sha256:7273f462f035b8aaa0010d414e813fb969dee742af46fa97203614a1d0d96a8f
COPY --chown=janua:python apps/api/app/core/reserved_oauth_boundaries.py /app/app/core/reserved_oauth_boundaries.py
