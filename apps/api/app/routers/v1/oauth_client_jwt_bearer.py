"""Platform-admin routes for a jwt-bearer client's keys and principal.

`PUT    /api/v1/oauth/clients/{client_id}/jwt-bearer`            bind / replace keys
`GET    /api/v1/oauth/clients/{client_id}/jwt-bearer`            read
`DELETE /api/v1/oauth/clients/{client_id}/jwt-bearer/keys/{kid}` revoke one key

`{client_id}` is the client's database UUID, as on the sibling
`/oauth/clients/{client_id}` routes. Every route requires a signed-in HUMAN
platform admin (`require_human_platform_admin`): not an organization admin, not
the internal API key, not a machine token, and not a jwt-bearer token.

The first PUT creates the client's principal: a technical account
(`is_service_account`) with no password, an address nobody can receive mail at,
and ONE membership (`member`) in the client's organization. Janua creates it
here so that the account never existed as anything else: no earlier
memberships, sessions or credentials to audit. The same call registers the
public keys. Private key material is refused and never stored.

Contract and threat model: `docs/jwt-bearer-grant.md`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies import require_human_platform_admin
from app.models import OAuthClient, Organization, OrganizationMember, User, UserStatus
from app.models.oauth_client_jwt_bearer import OAuthClientJwtBearerBinding
from app.services import jwt_bearer_grant
from app.services.oauth_client_authority import client_registered_by_platform_admin

router = APIRouter(prefix="/oauth/clients", tags=["oauth-clients"])


class JwtBearerKeysRequest(BaseModel):
    """The complete set of PUBLIC keys the client may sign assertions with."""

    keys: List[dict[str, Any]] = Field(
        ...,
        min_length=1,
        max_length=jwt_bearer_grant.MAX_KEYS,
        description=(
            "1 or 2 public EC P-256 JWKs (kty, crv, x, y). Two only while rotating. "
            "A JWK carrying private material is refused."
        ),
    )


class JwtBearerKey(BaseModel):
    kid: str = Field(..., description="RFC 7638 SHA-256 thumbprint of the key")
    alg: str = jwt_bearer_grant.ASSERTION_ALGORITHM


class JwtBearerBindingResponse(BaseModel):
    """A jwt-bearer client's binding. Holds no secret: there is none."""

    id: str = Field(..., description="The client's database UUID")
    client_id: str
    organization_id: str
    principal_sub: str = Field(..., description="`sub` of every token this client receives")
    principal_created: bool = False
    keys: List[JwtBearerKey]
    token_lifetime_seconds: int = jwt_bearer_grant.ACCESS_TOKEN_TTL_SECONDS


def _response(
    client: OAuthClient, binding: OAuthClientJwtBearerBinding, *, created: bool = False
) -> JwtBearerBindingResponse:
    return JwtBearerBindingResponse(
        id=str(client.id),
        client_id=client.client_id,
        organization_id=str(client.organization_id),
        principal_sub=str(binding.principal_user_id),
        principal_created=created,
        keys=[JwtBearerKey(kid=key["kid"]) for key in jwt_bearer_grant.stored_keys(binding)],
    )


async def _client(db: AsyncSession, client_id: str) -> OAuthClient:
    try:
        client_uuid = uuid.UUID(client_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid client_id format") from None
    client = (
        await db.execute(select(OAuthClient).where(OAuthClient.id == client_uuid))
    ).scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=404, detail="OAuth client not found")
    try:
        jwt_bearer_grant.require_client_shape(client, settings.JWT_AUDIENCE)
    except jwt_bearer_grant.JwtBearerRefusal as refusal:
        raise HTTPException(
            status_code=409,
            detail=f"Not a usable jwt-bearer client: {refusal.reason}",
        ) from None
    if not await client_registered_by_platform_admin(db, client):
        raise HTTPException(
            status_code=409, detail="Not a usable jwt-bearer client: client_not_admin_registered"
        )
    return client


async def _binding(db: AsyncSession, client: OAuthClient):
    try:
        return await jwt_bearer_grant.get_binding(db, client)
    except SQLAlchemyError:
        await db.rollback()
        # Migration 023 has not been applied to this database.
        raise HTTPException(
            status_code=503, detail="jwt-bearer bindings are not available on this database"
        ) from None


async def _create_principal(db: AsyncSession, client: OAuthClient) -> User:
    organization = (
        await db.execute(select(Organization.id).where(Organization.id == client.organization_id))
    ).scalar_one_or_none()
    if organization is None:
        raise HTTPException(status_code=409, detail="The client's organization does not exist")
    email = jwt_bearer_grant.principal_email(client)
    taken = (await db.execute(select(User.id).where(User.email == email))).first()
    if taken is not None:
        # Never adopt an account that already exists under the principal's
        # address: its history is not this client's.
        raise HTTPException(
            status_code=409, detail="An account already holds this client's principal address"
        )
    principal = User(
        id=uuid.uuid4(),
        email=email,
        email_verified=False,
        status=UserStatus.ACTIVE,
        is_active=True,
        is_admin=False,
        is_service_account=True,
        first_name="jwt-bearer",
        last_name=(client.name or "")[:255],
    )
    db.add(principal)
    await db.flush()
    db.add(
        OrganizationMember(
            id=uuid.uuid4(),
            organization_id=client.organization_id,
            user_id=principal.id,
            role=jwt_bearer_grant.PRINCIPAL_ROLE,
            status="active",
        )
    )
    return principal


@router.put("/{client_id}/jwt-bearer", response_model=JwtBearerBindingResponse)
async def put_jwt_bearer_binding(
    client_id: str,
    data: JwtBearerKeysRequest,
    response: Response,
    current_user: User = Depends(require_human_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """Register the client's public keys; on the first call, create its principal.

    The submitted keys REPLACE the stored set, so a key left out is revoked by
    this call. To rotate: PUT the old and the new key together, switch the
    caller to the new key, then PUT the new key alone. Idempotent for an
    unchanged set. 201 when the binding (and principal) was created, else 200.

    **Required permissions**: human platform admin.
    """
    client = await _client(db, client_id)
    try:
        keys = jwt_bearer_grant.normalize_public_jwks(data.keys)
    except jwt_bearer_grant.InvalidPublicKey as exc:
        raise HTTPException(status_code=400, detail=f"Invalid public key: {exc}") from None

    binding = await _binding(db, client)
    created = binding is None
    now = datetime.utcnow()
    if binding is None:
        principal = await _create_principal(db, client)
        binding = OAuthClientJwtBearerBinding(
            client_id=client.id,
            principal_user_id=principal.id,
            jwks=keys,
            created_by=current_user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(binding)
        before: list[str] = []
    else:
        before = [key["kid"] for key in jwt_bearer_grant.stored_keys(binding)]
        binding.jwks = keys
        binding.updated_at = now
    after = [key["kid"] for key in keys]
    db.add(
        jwt_bearer_grant.audit_row(
            action="oauth_client_jwt_bearer_bound"
            if created
            else "oauth_client_jwt_bearer_keys_set",
            client=client,
            actor=current_user,
            details={
                "via": "oauth.clients.jwt_bearer",
                "principal": str(binding.principal_user_id),
                "kids_before": before,
                "kids_after": after,
            },
        )
    )
    await db.commit()
    response.status_code = 201 if created else 200
    return _response(client, binding, created=created)


@router.get("/{client_id}/jwt-bearer", response_model=JwtBearerBindingResponse)
async def get_jwt_bearer_binding(
    client_id: str,
    current_user: User = Depends(require_human_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """The client's principal and registered key ids. 404 when it has no binding yet.

    **Required permissions**: human platform admin.
    """
    client = await _client(db, client_id)
    binding = await _binding(db, client)
    if binding is None:
        raise HTTPException(status_code=404, detail="This client has no jwt-bearer binding")
    return _response(client, binding)


@router.delete("/{client_id}/jwt-bearer/keys/{kid}", response_model=JwtBearerBindingResponse)
async def revoke_jwt_bearer_key(
    client_id: str,
    kid: str,
    current_user: User = Depends(require_human_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """Revoke one key at once. The last key may be revoked: the client then receives no token.

    Tokens already issued live out their (at most 15-minute) lifetime; to end
    those too, disable the principal's membership or the consumer's switch.

    **Required permissions**: human platform admin.
    """
    client = await _client(db, client_id)
    binding = await _binding(db, client)
    if binding is None:
        raise HTTPException(status_code=404, detail="This client has no jwt-bearer binding")
    keys = jwt_bearer_grant.stored_keys(binding)
    remaining = [key for key in keys if key["kid"] != kid]
    if len(remaining) == len(keys):
        raise HTTPException(status_code=404, detail="No such key on this client")
    binding.jwks = remaining
    binding.updated_at = datetime.utcnow()
    db.add(
        jwt_bearer_grant.audit_row(
            action="oauth_client_jwt_bearer_key_revoked",
            client=client,
            actor=current_user,
            details={
                "via": "oauth.clients.jwt_bearer",
                "kid": kid,
                "kids_after": [key["kid"] for key in remaining],
            },
        )
    )
    await db.commit()
    return _response(client, binding)
