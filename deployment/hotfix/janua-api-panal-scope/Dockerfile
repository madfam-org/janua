# Owner-exception hotfix image: production's janua-api (row 16) plus janua#882,
# which reserves the OAuth scope `nauta-plinth-alerts:publish`.
# See README.md in this folder.
# Base: the exact image production runs (row 16, the expires_in hotfix). One
# layer: apps/api/app/core/reserved_oauth_boundaries.py at SOURCE, replacing
# production's copy (the same file at ae191e86).
FROM ghcr.io/madfam-org/janua-api@sha256:a56710072741383901904b79d35ac08367e7afaf3e94337b5d86d9a21ac00337
COPY --chown=janua:python apps/api/app/core/reserved_oauth_boundaries.py /app/app/core/reserved_oauth_boundaries.py
