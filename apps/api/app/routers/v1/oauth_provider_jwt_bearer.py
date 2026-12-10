"""Token grant handler: RFC 7523 jwt-bearer (`docs/jwt-bearer-grant.md`).

In its own module because `oauth_provider_grants.py` sits at the 800-line
pre-commit limit. Names tests patch live in `oauth_provider_shared` and are
called through it, as in the sibling grant modules.
"""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.magic_link_limits import trusted_client_ip
from app.core.jwt_manager import jwt_manager
from app.core.oauth_metadata import oauth_issuer
from app.core.redis import ResilientRedisClient
from app.models import OAuthClient
from app.routers.v1 import oauth_provider_shared as _oauth_provider_shared
from app.routers.v1.oauth_provider_schemas import TokenResponse
from app.services import jwt_bearer_grant
from app.services.entitlements_service import (
    entitlements_to_claim,
    get_product_tier_claims,
    get_user_entitlements,
)
from app.services.invite_only_clients import has_invited_access
from app.services.oauth_client_authority import client_registered_by_platform_admin
from app.services.org_claims_service import merge_app_roles_into_claims
from app.services.service_principal import service_principal_claims

#: One body for every refused jwt-bearer request: which check failed is in the
#: audit row and the log, never in the answer.
JWT_BEARER_REFUSED = "invalid_grant: assertion refused"


def _request_origin(request: Optional[Request]) -> tuple[Optional[str], Optional[str]]:
    if request is None:
        return None, None
    try:
        ip = trusted_client_ip(request) or None
    except Exception:
        ip = None
    return ip, request.headers.get("User-Agent")


async def _jwt_bearer_binding(db: AsyncSession, client: OAuthClient):
    """The client's binding, read in a SAVEPOINT.

    A database without migration 023 has no such table. PostgreSQL aborts the
    transaction on the failed read; the savepoint keeps it usable for the
    refusal's audit row. No table, no token.
    """
    try:
        async with db.begin_nested():
            return await jwt_bearer_grant.get_binding(db, client)
    except SQLAlchemyError as exc:
        raise jwt_bearer_grant.JwtBearerRefusal("binding_unavailable") from exc


async def _handle_jwt_bearer_grant(
    *,
    request: Optional[Request],
    assertion: Optional[str],
    client_id: Optional[str],
    client_secret: Optional[str],
    db: AsyncSession,
    redis: ResilientRedisClient,
) -> TokenResponse:
    """RFC 7523 jwt-bearer: a signed assertion for the client's ONE technical principal.

    The assertion authenticates the client (there is no secret) and names the
    principal. Rules, limits and the threat model: `docs/jwt-bearer-grant.md`,
    `services/jwt_bearer_grant.py`. Fail closed at every step; Redis down is a
    503 (the replay and rate checks cannot be skipped).
    """
    ip_address, user_agent = _request_origin(request)
    client: Optional[OAuthClient] = None
    key_id: Optional[str] = None
    try:
        if client_secret:
            # This grant has no secret. A request that sends one is not from
            # the one caller this client exists for.
            raise jwt_bearer_grant.JwtBearerRefusal("client_secret_presented")
        header, unverified = jwt_bearer_grant.unverified_assertion(assertion)
        key_id = header.get("kid") if isinstance(header.get("kid"), str) else None
        key_id = key_id[:64] if key_id else None
        if client_id and client_id != unverified["iss"]:
            raise jwt_bearer_grant.JwtBearerRefusal("client_mismatch")
        client = await _oauth_provider_shared._get_oauth_client(unverified["iss"], db)
        if client is None:
            raise jwt_bearer_grant.JwtBearerRefusal("client_unknown")

        # Counted before any signature work, refused requests included.
        attempts = await redis.strict_incr(jwt_bearer_grant.rate_limit_key(client), ex=3600)
        if attempts > jwt_bearer_grant.RATE_LIMIT_PER_HOUR:
            _oauth_provider_shared.logger.warning(
                "token.rejected", reason="jwt_bearer_rate_limited", client_id=client.client_id
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="slow_down: too many token requests for this client",
                headers={"Retry-After": "3600"},
            )

        jwt_bearer_grant.require_client_shape(client, _oauth_provider_shared.settings.JWT_AUDIENCE)
        if not await client_registered_by_platform_admin(db, client):
            raise jwt_bearer_grant.JwtBearerRefusal("client_not_admin_registered")
        binding = await _jwt_bearer_binding(db, client)
        if binding is None:
            raise jwt_bearer_grant.JwtBearerRefusal("binding_missing")
        keys = jwt_bearer_grant.stored_keys(binding)
        if not keys:
            raise jwt_bearer_grant.JwtBearerRefusal("no_registered_key")

        claims = jwt_bearer_grant.verify_assertion(
            assertion,
            keys=keys,
            client_id=client.client_id,
            principal_sub=str(binding.principal_user_id),
            token_endpoint=f"{oauth_issuer()}/api/v1/oauth/token",
        )
        # Single use, decided by Redis itself: of two concurrent presentations
        # of one assertion exactly one continues.
        if not await redis.strict_set_nx(
            jwt_bearer_grant.replay_key(client, claims["jti"]),
            "1",
            ex=jwt_bearer_grant.replay_ttl(claims),
        ):
            raise jwt_bearer_grant.JwtBearerRefusal("assertion_replayed")

        user = await jwt_bearer_grant.require_principal(db, client, binding)
        if not await has_invited_access(user, client.client_id, db):
            raise jwt_bearer_grant.JwtBearerRefusal("principal_not_invited")

        entitlements = await _oauth_provider_shared._get_user_entitlements(user, db)
        org_claims = merge_app_roles_into_claims(
            await _oauth_provider_shared._get_user_org_claims(user, db),
            existing_roles=entitlements["roles"],
        )
        orgs = org_claims.get("orgs")
        if (
            not isinstance(orgs, list)
            or len(orgs) != 1
            or orgs[0].get("id") != str(client.organization_id)
            or org_claims.get("org_id") != str(client.organization_id)
        ):
            raise jwt_bearer_grant.JwtBearerRefusal("claims_organization")
        tier_claims = await get_product_tier_claims(user, db, org_id=org_claims.get("org_id"))
        madfam_entitled_products = entitlements_to_claim(await get_user_entitlements(user, db))
    except jwt_bearer_grant.JwtBearerRefusal as refusal:
        _oauth_provider_shared.logger.warning(
            "token.rejected",
            reason=f"jwt_bearer_{refusal.reason}",
            client_id=getattr(client, "client_id", None),
        )
        if client is not None:
            # Only for a known client: its requests are rate limited above, so
            # an unauthenticated caller cannot fill the audit table.
            try:
                db.add(
                    jwt_bearer_grant.audit_row(
                        action="oauth.token.jwt_bearer.refused",
                        client=client,
                        details={"reason": refusal.reason, "kid": key_id},
                        ip_address=ip_address,
                        user_agent=user_agent,
                    )
                )
                await db.commit()
            except Exception:
                await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=JWT_BEARER_REFUSED
        ) from None

    expires_at = datetime.utcnow() + timedelta(seconds=jwt_bearer_grant.ACCESS_TOKEN_TTL_SECONDS)
    additional_claims = jwt_bearer_grant.strip_interactive_claims(
        {
            **tier_claims,
            "client_id": client.client_id,
            "azp": client.client_id,
            "aud": client.audience,
            "scope": jwt_bearer_grant.SCOPE,
            "tier": entitlements["tier"],
            "roles": entitlements["roles"],
            "sub_status": entitlements["sub_status"],
            "madfam_entitled_products": madfam_entitled_products,
            **org_claims,
            **service_principal_claims(user),
        }
    )
    # After the spreads, so nothing above can override them. How the token was
    # obtained, a lifetime of its own, and never platform authority.
    additional_claims.update(
        {"token_use": jwt_bearer_grant.TOKEN_USE, "is_admin": False, "exp": expires_at}
    )
    access_token, token_jti, _ = jwt_manager.create_access_token(
        user_id=str(user.id),
        email=user.email,
        additional_claims=additional_claims,
    )

    client.last_used_at = datetime.utcnow()
    db.add(
        jwt_bearer_grant.audit_row(
            action="oauth.token.jwt_bearer.issued",
            client=client,
            details={
                "kid": key_id,
                "principal": str(user.id),
                "organization_id": str(client.organization_id),
                "token_jti": token_jti,
                "expires_in": jwt_bearer_grant.ACCESS_TOKEN_TTL_SECONDS,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
    )
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        token_type="Bearer",
        expires_in=jwt_bearer_grant.ACCESS_TOKEN_TTL_SECONDS,
        refresh_token=None,
        id_token=None,
        scope=jwt_bearer_grant.SCOPE,
    )
