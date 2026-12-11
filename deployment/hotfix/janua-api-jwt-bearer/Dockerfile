# Owner-exception hotfix image: production's janua-api (row 18) plus janua#902,
# the RFC 7523 jwt-bearer grant. See README.md in this folder.
# Ten layers. The repository copies are janua#902's (content pinned by
# files.sha256); dependencies.py is janua#883's, whose additive
# require_human_platform_admin janua#902 imports. Production's copies of
# oauth_clients.py, oauth_provider_shared.py and oauth_client_service.py are not
# main's, so they come from this folder: production's copy plus only janua#902's
# hunks (the .diff next to each). Migration 023 ships as a file only: promote
# runs no alembic, and the schema change is the operator SQL applied by hand.
FROM ghcr.io/madfam-org/janua-api@sha256:81187bcccd25d83606bf34f485d472726f8924f3b0fd704c417f0829af744e41
COPY --chown=janua:python apps/api/app/core/oauth_metadata.py apps/api/app/core/redis_circuit_breaker.py apps/api/app/core/reserved_oauth_grants.py /app/app/core/
COPY --chown=janua:python apps/api/app/dependencies.py apps/api/app/main_routers.py /app/app/
COPY --chown=janua:python apps/api/app/models/oauth_client_jwt_bearer.py /app/app/models/
COPY --chown=janua:python apps/api/app/routers/v1/oauth_client_jwt_bearer.py apps/api/app/routers/v1/oauth_provider_jwt_bearer.py apps/api/app/routers/v1/oauth_provider_token.py /app/app/routers/v1/
COPY --chown=janua:python apps/api/app/schemas/oauth_client.py /app/app/schemas/
COPY --chown=janua:python apps/api/app/services/jwt_bearer_grant.py apps/api/app/services/oauth_client_authority.py /app/app/services/
COPY --chown=janua:python deployment/hotfix/janua-api-jwt-bearer/oauth_clients.py.shipped /app/app/routers/v1/oauth_clients.py
COPY --chown=janua:python deployment/hotfix/janua-api-jwt-bearer/oauth_provider_shared.py.shipped /app/app/routers/v1/oauth_provider_shared.py
COPY --chown=janua:python deployment/hotfix/janua-api-jwt-bearer/oauth_client_service.py.shipped /app/app/services/oauth_client_service.py
COPY --chown=janua:python apps/api/alembic/versions/023_oauth_client_jwt_bearer.py /app/alembic/versions/
