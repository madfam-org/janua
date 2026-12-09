"""Current human membership for a Depot Data API's own bearer."""

from uuid import UUID

import jwt
from fastapi import Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.jwt_manager import jwt_manager
from app.core.redis_circuit_breaker import RedisUnavailableError
from app.models import OAuthClient, OrganizationMember, User, UserStatus
from app.routers.v1.oauth_provider_scopes import DATA_API_ROLE, DATA_API_SCOPE
from app.routers.v1.oauth_provider_shared import router

DEPOT_AUDIENCE_PREFIX = "urn:enclii:depot:"
NO_STORE = {"Cache-Control": "no-store"}


def _canonical_id(value: object) -> UUID | None:
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        parsed = UUID(value)
    except ValueError:
        return None
    return parsed if str(parsed) == value else None


def _reject(status: int, message: str) -> JSONResponse:
    headers = dict(NO_STORE)
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if status == 503:
        headers["Retry-After"] = "5"
    return JSONResponse(status_code=status, content={"detail": message}, headers=headers)


@router.get("/data-api/membership", tags=["OAuth Provider"])
async def data_api_membership(
    request: Request, response: Response, db: AsyncSession = Depends(get_db)
):
    """Verify the caller and its registered resource and tenant again for each request."""
    if request.query_params:
        return _reject(400, "This endpoint accepts no parameters")
    credentials = request.headers.getlist("authorization")
    if len(credentials) != 1:
        return _reject(401, "Invalid access token")
    scheme, _, token = credentials[0].partition(" ")
    if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
        return _reject(401, "Invalid access token")

    # An exact, single Depot resource is required. The signed value below must
    # also equal the live client's registered audience in the database query.
    try:
        hints = jwt_manager.get_unverified_claims(token)
    except (jwt.InvalidTokenError, TypeError, ValueError):
        return _reject(401, "Invalid access token")
    aud = hints.get("aud") if isinstance(hints, dict) else None
    if not isinstance(aud, str) or not aud.startswith(DEPOT_AUDIENCE_PREFIX):
        return _reject(401, "Invalid access token")
    if not _canonical_id(aud[len(DEPOT_AUDIENCE_PREFIX) :]):
        return _reject(401, "Invalid access token")
    try:
        claims = await jwt_manager.verify_unrevoked_token(token, token_type="access", audience=aud)
    except RedisUnavailableError:
        return _reject(503, "Admission unavailable")
    if not claims or claims.get("aud") != aud:
        return _reject(401, "Invalid access token")
    sub = _canonical_id(claims.get("sub"))
    tenant = _canonical_id(claims.get("tenant_id"))
    client_id = claims.get("client_id")
    scope = claims.get("scope")
    jti = claims.get("jti")
    if (
        not sub
        or not tenant
        or not isinstance(client_id, str)
        or not 0 < len(client_id) <= 255
        or not isinstance(jti, str)
        or not jti.strip()
        or type(claims.get("exp")) is not int
        or not isinstance(scope, str)
        or DATA_API_SCOPE not in scope.split()
        or claims.get("role") != DATA_API_ROLE
        or claims.get("is_service_account", False) is not False
        or claims.get("token_use") is not None
        or claims.get("actor_type") is not None
    ):
        return _reject(401, "Invalid access token")

    # One consistent query rechecks a real membership and the client that
    # authorized it. A user's primary organization or client binding alone
    # cannot satisfy this join.
    query = (
        select(OAuthClient.allowed_scopes, OAuthClient.grant_types)
        .select_from(OAuthClient)
        .join(OrganizationMember, OrganizationMember.organization_id == OAuthClient.organization_id)
        .join(User, User.id == OrganizationMember.user_id)
        .where(
            OAuthClient.client_id == client_id,
            OAuthClient.is_active.is_(True),
            OAuthClient.organization_id == tenant,
            OAuthClient.audience == aud,
            User.id == sub,
            User.is_active.is_(True),
            User.status == UserStatus.ACTIVE,
            User.is_service_account.is_(False),
            OrganizationMember.status == "active",
        )
    )
    try:
        grant = (await db.execute(query)).first()
    except SQLAlchemyError:
        return _reject(503, "Admission unavailable")
    if (
        not grant
        or not isinstance(grant.allowed_scopes, list)
        or DATA_API_SCOPE not in grant.allowed_scopes
        or not isinstance(grant.grant_types, list)
        or "authorization_code" not in grant.grant_types
    ):
        return _reject(403, "Admission denied")

    response.headers.update(NO_STORE)
    return {
        "active": True,
        "sub": str(sub),
        "tenant_id": str(tenant),
        "client_id": client_id,
        "aud": aud,
    }
