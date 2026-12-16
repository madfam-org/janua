"""
OAuth2 Client Management API

Endpoints for managing OAuth2 clients that use Janua as an OAuth Provider.
This enables external applications to authenticate users via Janua's OIDC endpoints.
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.reserved_oauth_boundaries import client_is_reserved, reserved_fields
from app.core.reserved_oauth_grants import (
    JWT_BEARER_GRANT,
    client_grants_reserved,
    reserved_grant_fields,
)
from app.database import get_db
from app.dependencies import get_current_user, require_admin, verify_internal_api_key
from app.models import AuditLog, OAuthClient, User
from app.schemas.oauth_client import (
    OAuthClientCreate,
    OAuthClientDetailResponse,
    OAuthClientListItemResponse,
    OAuthClientListResponse,
    OAuthClientSecretInfo,
    OAuthClientSecretRevokeRequest,
    OAuthClientSecretRotateRequest,
    OAuthClientSecretRotateResponse,
    OAuthClientSecretStatusResponse,
    OAuthClientUpdate,
)
from app.services.credential_rotation_service import CredentialRotationService
from app.services.oauth_client_authority import (
    authorize_reserved_client_management,
    client_registered_by_platform_admin,
)
from app.services.oauth_client_service import OAuthClientService, refuse_secret_for_jwt_bearer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/oauth/clients", tags=["oauth-clients"])


def _safe_oauth_client_name(name: Optional[str]) -> str:
    """Sanitize user-provided OAuth client names before logging."""
    return "".join(ch for ch in (name or "")[:128] if ch.isprintable() and ch not in "\r\n")


async def get_oauth_client_service(
    db: AsyncSession = Depends(get_db),
) -> OAuthClientService:
    """Dependency to get OAuth client service"""
    return OAuthClientService(db)


# Actor recorded for registrations authenticated by the shared INTERNAL_API_KEY.
# The key authenticates a *machine* caller, not a person: there is no user
# behind it, so `user_id` stays NULL (the column is nullable) and the principal
# is named in `details.actor` rather than faked onto a human's id. Attributing
# these to the bootstrap admin would be worse than leaving it null — it would
# read as that admin having provisioned credentials they never touched.
INTERNAL_API_KEY_PRINCIPAL = "internal-api-key"


def _record_internal_registration_audit(
    db: AsyncSession,
    *,
    action: str,
    client: OAuthClient,
) -> None:
    """Stage an audit_logs row for an internal-key OAuth client registration.

    Internal-key registrations previously wrote NO audit row at all: machine
    credentials could be minted or reconfigured through
    ``POST /oauth/clients/register`` and the only trace was an application log
    line, which is not queryable as an audit record and does not survive log
    rotation.

    Follows the same direct-``AuditLog`` construction used by
    ``OAuthClientService`` (create/update/delete/rotate). Never records secret
    material — only the client name, public client_id, and audience.

    Staged on the session; the caller commits alongside the client write so the
    audit row and the registration land in one transaction.
    """
    db.add(
        AuditLog(
            user_id=None,
            action=action,
            resource_type="oauth_client",
            resource_id=client.id,
            details={
                "actor": INTERNAL_API_KEY_PRINCIPAL,
                "actor_type": "service",
                "client_id": client.client_id,
                "name": _safe_oauth_client_name(client.name),
                "audience": client.audience,
            },
        )
    )


# What the internal key may do on its own, without a signed-in platform admin.
#
# The key is a service credential, not a person: it may create an ordinary
# client and re-register a client it already knows with the same security
# values. Anything that changes who a client trusts or what it is trusted for
# (where its codes go, which audience its tokens name, whether it needs a
# secret, a reserved scope or grant, an organization binding) is a platform
# admin's act, through POST /oauth/clients and its update route.
KEY_REGISTRATION_NEEDS_ADMIN = (
    "This change requires a signed-in platform admin: POST /oauth/clients or its "
    "update route, or a new client registered by an admin for a confidentiality "
    "or organization change. The internal key may only re-register a client with "
    "its current security values. Fields: "
)
CLIENT_CREDENTIALS_GRANT = "client_credentials"


def _as_set(values) -> set:
    return set(values or [])


def _key_converge_admin_fields(existing: OAuthClient, data: OAuthClientCreate) -> list[str]:
    """Security fields a key converge would change; empty when it may proceed.

    Computed exactly as the converge below would write them, so a caller that
    re-submits its own manifest unchanged is never refused. On a client that
    already holds a reserved value, the scope and grant sets are fixed for the
    key; on every client, the key may not add ``client_credentials``. The key
    may still reconcile description and links and drop scopes or grants: none
    of those widens what the client is trusted for.
    """
    fields: list[str] = []
    if _as_set(existing.redirect_uris) != _as_set(data.redirect_uris):
        fields.append("redirect_uris")
    if (existing.audience or None) != ((data.audience or data.client_key) or None):
        fields.append("audience")
    if data.is_confidential is not None and bool(data.is_confidential) != bool(
        existing.is_confidential
    ):
        fields.append("is_confidential")
    reserved_client = client_is_reserved(existing) or client_grants_reserved(existing)
    new_scopes = data.allowed_scopes or ["openid", "profile", "email"]
    added_scopes = _as_set(new_scopes) - _as_set(existing.allowed_scopes)
    scopes_changed = _as_set(new_scopes) != _as_set(existing.allowed_scopes)
    if reserved_fields(scopes=sorted(added_scopes)) or (reserved_client and scopes_changed):
        fields.append("allowed_scopes")
    new_grants = data.grant_types or ["authorization_code", "refresh_token"]
    added_grants = _as_set(new_grants) - _as_set(existing.grant_types)
    grants_changed = _as_set(new_grants) != _as_set(existing.grant_types)
    if (
        reserved_grant_fields(sorted(added_grants))
        or CLIENT_CREDENTIALS_GRANT in added_grants
        or (reserved_client and grants_changed)
    ):
        fields.append("grant_types")
    return fields


def _key_create_admin_fields(data: OAuthClientCreate) -> list[str]:
    """Values a key-created client may not carry; empty when it may proceed."""
    fields = reserved_fields(
        name=data.name,
        audience=data.audience or data.client_key,
        scopes=data.allowed_scopes,
    ) + reserved_grant_fields(list(data.grant_types or []))
    if data.organization_id:
        fields.append("organization_id")
    if data.client_id:
        # Pinning an id is an operator act: a freed id may still be named in
        # other services' allowlists.
        fields.append("client_id")
    return fields


def _refuse_for_key(fields: list[str]) -> None:
    if fields:
        raise HTTPException(
            status_code=403,
            detail=KEY_REGISTRATION_NEEDS_ADMIN + ", ".join(fields),
        )


@router.post("/register", response_model=OAuthClientDetailResponse)
async def register_oauth_client(
    data: OAuthClientCreate,
    response: Response,
    _auth: bool = Depends(verify_internal_api_key),
    service: OAuthClientService = Depends(get_oauth_client_service),
    db: AsyncSession = Depends(get_db),
):
    """
    Register an OAuth2 client via internal API key (service-to-service).

    This is the zero-touch onboarding endpoint for MADFAM ecosystem services.
    Consumer services call this from their own bootstrap scripts using the
    shared INTERNAL_API_KEY, without needing a human login.

    **Idempotent and convergent, keyed by CONSUMER EDGE**: the stable identity of
    a registration is the client **`name`**. Re-registering the same name
    reconciles non-secret fields and returns the existing client (HTTP 200, no
    secret). A *new* name creates a new client (HTTP 201 + `client_secret`, shown
    exactly once) **even when it shares an `audience` with an existing client**.

    Several consumer edges legitimately target one audience — `zavlo-cfdi-emitter`
    and `nauta-legal-drafts` both call `karafiel-api` — and per ADR-006 each edge
    gets its own client scoped to exactly what it calls.

    **What the key may do**: create an ordinary client, and re-register a
    client with its current security values (description and links still
    reconcile; adding ordinary scopes still converges). Changing an existing
    client's redirect URIs, audience or confidentiality, adding a reserved scope
    or grant, and creating a client with a reserved name, audience, scope or
    grant, bound to an organization or with a pinned ``client_id``, answer 403
    naming the fields. On a client that already holds a reserved value the key
    may not change its scopes or grants, and on any client it may not add
    ``client_credentials``. A signed-in platform admin does those through
    ``POST /oauth/clients`` and its update route; a confidentiality or
    organization change means a new client registered by an admin.

    **Auth**: X-Internal-API-Key header (shared secret from K8s).
    """
    if JWT_BEARER_GRANT in (data.grant_types or []):
        # The internal key is shared by many services; a client whose tokens
        # are taken for an account is registered by a signed-in platform admin
        # only (POST /oauth/clients).
        raise HTTPException(
            status_code=400,
            detail="jwt-bearer clients cannot be registered with the internal API key",
        )

    if data.client_key and data.audience and data.client_key != data.audience:
        raise HTTPException(
            status_code=400,
            detail="client_key must match audience until a separate client key column exists",
        )

    # Upsert identity is the NAME — the stable consumer-edge identifier.
    #
    # This used to try `client_key || audience` FIRST and fall back to name.
    # Audience is not an identity: it names the API being *called*, and many
    # consumer edges call the same API. Registering a second same-audience
    # client therefore reached into the first client's row and renamed it,
    # rewrote its scopes and description, and returned 200 with no secret — a
    # silent hijack that left the original consumer holding a client_id whose
    # scopes now belonged to somebody else, with no new credential issued to
    # either party. The token path already supported N clients per audience
    # (tests/unit/routers/test_service_token_clients.py mints independently for
    # two karafiel-api clients); only this registration key disagreed.
    #
    # Names are stable by construction — they are declared in each consumer's
    # checked-in manifest (examples/consumer-bootstrap/janua.client.yaml) and in
    # scripts/seed_service_clients.py — so every existing caller keeps
    # converging onto its own row exactly as before. See the PR body for the
    # old-vs-new semantics table.
    #
    # A pinned `client_id` still takes precedence when supplied: it is a
    # stronger identity claim than the name, and honoring it first keeps
    # re-registration idempotent for consumers that rename their edge while
    # pinning the id.
    existing_client = None

    if data.client_id:
        existing_client = await service.get_client_by_client_id(data.client_id)

    if not existing_client:
        existing_client = await service.get_client_by_name(data.name)

    if existing_client:
        # Converge only onto rows this path (or a platform admin) provisioned.
        # A row registered by anyone else keeps its secret with that person, so
        # reconfiguring it here would hand them the consumer's grant.
        if not await client_registered_by_platform_admin(db, existing_client):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Client name is held by a client not registered by a platform "
                    "admin; choose another name or have an admin resolve it"
                ),
            )
        if data.client_id and existing_client.client_id != data.client_id:
            raise HTTPException(
                status_code=409,
                detail="Client name already registered with a different client_id",
            )
        if existing_client.name != data.name:
            # Reached only via a pinned client_id: the id is the stronger claim,
            # so a rename under a pinned id is an update, not a hijack.
            raise HTTPException(
                status_code=409,
                detail="client_id already registered to a different client",
            )
        _refuse_for_key(_key_converge_admin_fields(existing_client, data))
        existing_client.description = data.description
        # redirect_uris: the guard above refuses any change to the set, so the
        # stored list (and its order, which the first entry depends on) is kept.
        existing_client.allowed_scopes = data.allowed_scopes or [
            "openid",
            "profile",
            "email",
        ]
        existing_client.grant_types = data.grant_types or [
            "authorization_code",
            "refresh_token",
        ]
        existing_client.audience = data.audience or data.client_key
        existing_client.logo_url = data.logo_url
        existing_client.website_url = data.website_url
        if data.is_confidential is not None:
            existing_client.is_confidential = data.is_confidential
        existing_client.updated_at = datetime.utcnow()
        _record_internal_registration_audit(
            db,
            action="oauth_client_registered_internal_updated",
            client=existing_client,
        )
        await db.commit()
        await db.refresh(existing_client)

        response.status_code = 200
        return _client_detail_response(existing_client)

    _refuse_for_key(_key_create_admin_fields(data))

    # Resolve bootstrap admin user (first admin by creation date)
    admin_result = await db.execute(
        select(User).where(User.is_admin == True).order_by(User.created_at).limit(1)
    )
    admin_user = admin_result.scalar_one_or_none()

    if not admin_user:
        raise HTTPException(
            status_code=503,
            detail="No admin user found. Run ADMIN_BOOTSTRAP_PASSWORD to create one.",
        )

    org_uuid = None
    if data.organization_id:
        try:
            org_uuid = uuid.UUID(data.organization_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid organization_id format")

    client, plain_secret = await service.create_client(
        data=data,
        created_by=admin_user,
        organization_id=org_uuid,
    )

    safe_name = _safe_oauth_client_name(data.name)
    logger.info("OAuth client registered via bootstrap: %s (client_id=%s)", safe_name, client.client_id)

    # create_client() writes an `oauth_client_created` row attributed to the
    # bootstrap admin. That row cannot distinguish a human dashboard create from
    # an unattended internal-key registration, so record the registration itself
    # as well — otherwise the internal-key path leaves no trace of who provisioned
    # a machine credential.
    _record_internal_registration_audit(
        db,
        action="oauth_client_registered_internal_created",
        client=client,
    )
    await db.commit()

    response.status_code = 201
    return OAuthClientDetailResponse(
        id=str(client.id),
        client_id=client.client_id,
        client_secret=plain_secret if client.is_confidential else None,
        name=client.name,
        description=client.description,
        redirect_uris=client.redirect_uris or [],
        allowed_scopes=client.allowed_scopes or [],
        grant_types=client.grant_types or [],
        audience=client.audience,
        logo_url=client.logo_url,
        website_url=client.website_url,
        is_active=client.is_active,
        is_confidential=client.is_confidential,
        last_used_at=client.last_used_at,
        organization_id=str(client.organization_id) if client.organization_id else None,
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


def _client_detail_response(client: OAuthClient, *, include_secret: Optional[str] = None) -> OAuthClientDetailResponse:
    """Build a detail response from a stored OAuth client row."""
    return OAuthClientDetailResponse(
        id=str(client.id),
        client_id=client.client_id,
        client_secret=include_secret,
        name=client.name,
        description=client.description,
        redirect_uris=client.redirect_uris or [],
        allowed_scopes=client.allowed_scopes or [],
        grant_types=client.grant_types or [],
        audience=getattr(client, "audience", None),
        logo_url=client.logo_url,
        website_url=client.website_url,
        is_active=client.is_active,
        is_confidential=client.is_confidential,
        last_used_at=client.last_used_at,
        organization_id=str(client.organization_id) if client.organization_id else None,
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


@router.get(
    "/internal/by-name/{name}",
    response_model=OAuthClientDetailResponse,
    tags=["oauth-clients"],
)
async def get_oauth_client_by_name_internal(
    name: str,
    _auth: bool = Depends(verify_internal_api_key),
    service: OAuthClientService = Depends(get_oauth_client_service),
):
    """
    Fetch an OAuth client by application name (service-to-service).

    Used by ``@janua/cli provision plan|verify`` for idempotent drift detection
    without creating clients.
    """
    client = await service.get_client_by_name(name)
    if not client:
        raise HTTPException(status_code=404, detail="OAuth client not found")
    return _client_detail_response(client)


@router.post("", response_model=OAuthClientDetailResponse, status_code=201)
async def create_oauth_client(
    data: OAuthClientCreate,
    organization_id: Optional[str] = Query(None, description="Organization to scope client to"),
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
):
    """
    Create a new OAuth2 client.

    This registers an application to use Janua as an OAuth2/OIDC provider.
    Confidential clients receive their client_secret once on creation. Public
    clients use PKCE and receive no client_secret.

    **Duplicate-resistant**: a create whose ``name`` matches an existing ACTIVE
    client is rejected with 409 and the existing ``client_id``. Pass
    ``allow_duplicate: true`` to override deliberately.

    **Required permissions**: Authenticated user. Binding the client to an
    organization requires owning it or an active ``admin``/``owner`` membership
    in it. Platform admin is required for reserved names, audiences and scopes
    (``core/reserved_oauth_boundaries.py``), for a pinned ``client_id``, and for
    a ``client_credentials`` client with no organization.
    """
    effective_organization_id = organization_id or data.organization_id
    try:
        org_uuid = uuid.UUID(effective_organization_id) if effective_organization_id else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid organization_id format")

    # Authorize before anything else, including the duplicate lookup below, so
    # an unauthorized request learns nothing and writes nothing.
    await service.authorize_create(data, current_user, org_uuid)

    # Unlike /register, this path had no duplicate check at all, and it is the
    # one the dashboard uses. On 2026-06-07/08 it produced 13 clients named
    # "Voxa" with byte-identical redirect_uris and scopes — the active one 34
    # seconds after the first — each with its own secret. Twelve were later
    # deactivated rather than deleted.
    #
    # The dashboard made that easy to do: when its list request failed it
    # rendered "No OAuth clients yet — create your first" (fixed separately),
    # so the honest response to a broken screen was to press Create again.
    #
    # A name collision is rejected rather than silently reconciled because this
    # is the human-facing path: the caller chose a name, and quietly returning
    # someone else's client would be its own surprise. Secret rotation does NOT
    # need a second client — POST /{client_id}/rotate rotates with a grace
    # period — so refusing duplicates costs no legitimate flow.
    if not data.allow_duplicate:
        existing = await service.get_client_by_name(data.name)
        if existing is not None and existing.is_active:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"An active OAuth client named {data.name!r} already exists "
                    f"(client_id={existing.client_id}). To rotate its secret use "
                    f"POST /api/v1/oauth/clients/{existing.client_id}/rotate. "
                    f"To create a second client with this name anyway, resend "
                    f"with allow_duplicate=true."
                ),
            )

    client, plain_secret = await service.create_client(
        data=data,
        created_by=current_user,
        organization_id=org_uuid,
    )

    return OAuthClientDetailResponse(
        id=str(client.id),
        client_id=client.client_id,
        client_secret=plain_secret,
        name=client.name,
        description=client.description,
        redirect_uris=client.redirect_uris or [],
        allowed_scopes=client.allowed_scopes or [],
        grant_types=client.grant_types or [],
        audience=client.audience,
        logo_url=client.logo_url,
        website_url=client.website_url,
        is_active=client.is_active,
        is_confidential=client.is_confidential,
        last_used_at=client.last_used_at,
        organization_id=str(client.organization_id) if client.organization_id else None,
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


@router.get("", response_model=OAuthClientListResponse)
async def list_oauth_clients(
    organization_id: Optional[str] = Query(None, description="Filter by organization"),
    page: int = Query(1, ge=1, description="Page number"),
    per_page: int = Query(20, ge=1, le=100, description="Items per page"),
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
):
    """
    List OAuth2 clients accessible to the current user.

    Returns clients created by the user or within organizations they admin.
    System admins can see all clients.

    **Required permissions**: Authenticated user
    """
    try:
        org_uuid = uuid.UUID(organization_id) if organization_id else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid organization_id format")

    clients, total = await service.list_clients(
        user=current_user,
        organization_id=org_uuid,
        page=page,
        per_page=per_page,
    )

    return OAuthClientListResponse(
        clients=[
            OAuthClientListItemResponse(
                id=str(c.id),
                client_id=c.client_id,
                name=c.name,
                description=c.description,
                redirect_uris=c.redirect_uris or [],
                allowed_scopes=c.allowed_scopes or [],
                grant_types=c.grant_types or [],
                audience=getattr(c, "audience", None),
                logo_url=c.logo_url,
                website_url=getattr(c, "website_url", None),
                is_active=c.is_active,
                is_confidential=c.is_confidential,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in clients
        ],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get("/{client_id}", response_model=OAuthClientDetailResponse)
async def get_oauth_client(
    client_id: str,
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
):
    """
    Get details of an OAuth2 client.

    Note: The client_secret is never returned after creation.

    **Required permissions**: Client owner, org admin, or system admin
    """
    try:
        client_uuid = uuid.UUID(client_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid client_id format")

    client = await service.get_client(
        client_db_id=client_uuid,
        user=current_user,
        require_ownership=True,
    )

    if not client:
        raise HTTPException(status_code=404, detail="OAuth client not found")

    return OAuthClientDetailResponse(
        id=str(client.id),
        client_id=client.client_id,
        client_secret=None,  # Never return secret after creation
        name=client.name,
        description=client.description,
        redirect_uris=client.redirect_uris or [],
        allowed_scopes=client.allowed_scopes or [],
        grant_types=client.grant_types or [],
        audience=client.audience,
        logo_url=client.logo_url,
        website_url=client.website_url,
        is_active=client.is_active,
        is_confidential=client.is_confidential,
        last_used_at=client.last_used_at,
        organization_id=str(client.organization_id) if client.organization_id else None,
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


@router.patch("/{client_id}", response_model=OAuthClientDetailResponse)
async def update_oauth_client(
    client_id: str,
    data: OAuthClientUpdate,
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
):
    """
    Update an OAuth2 client.

    **Required permissions**: Client owner, org admin, or system admin. Changing
    ``audience``, ``allowed_scopes`` or ``grant_types`` of an organization-bound
    client requires admin of that organization; reserved values, and any edit of
    a client that already holds one, require platform admin.
    """
    try:
        client_uuid = uuid.UUID(client_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid client_id format")

    client = await service.update_client(
        client_db_id=client_uuid,
        data=data,
        user=current_user,
    )

    if not client:
        raise HTTPException(status_code=404, detail="OAuth client not found")

    return OAuthClientDetailResponse(
        id=str(client.id),
        client_id=client.client_id,
        client_secret=None,
        name=client.name,
        description=client.description,
        redirect_uris=client.redirect_uris or [],
        allowed_scopes=client.allowed_scopes or [],
        grant_types=client.grant_types or [],
        audience=client.audience,
        logo_url=client.logo_url,
        website_url=client.website_url,
        is_active=client.is_active,
        is_confidential=client.is_confidential,
        last_used_at=client.last_used_at,
        organization_id=str(client.organization_id) if client.organization_id else None,
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


@router.delete("/{client_id}", status_code=204)
async def delete_oauth_client(
    client_id: str,
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
):
    """
    Delete an OAuth2 client.

    This will immediately invalidate all tokens issued to this client.

    **Required permissions**: Client owner, org admin, or system admin
    """
    try:
        client_uuid = uuid.UUID(client_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid client_id format")

    deleted = await service.delete_client(
        client_db_id=client_uuid,
        user=current_user,
    )

    if not deleted:
        raise HTTPException(status_code=404, detail="OAuth client not found")

    return None


@router.post("/{client_id}/rotate", response_model=OAuthClientSecretRotateResponse)
async def rotate_oauth_client_secret(
    client_id: str,
    request: Optional[OAuthClientSecretRotateRequest] = None,
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
    db: AsyncSession = Depends(get_db),
):
    """
    Rotate the client secret for an OAuth2 client with graceful transition.

    This generates a new secret while keeping old secrets valid for a grace period.
    During the grace period, both old and new secrets will work, allowing for
    zero-downtime credential updates.

    **Features**:
    - New secret becomes primary immediately
    - Old secrets remain valid for the grace period (default: 24 hours)
    - Customizable grace period via request body

    **Required permissions**: Client owner, org admin, or system admin
    """
    try:
        client_uuid = uuid.UUID(client_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid client_id format")

    # Get the client
    client = await service.get_client(
        client_db_id=client_uuid,
        user=current_user,
        require_ownership=True,
    )

    if not client:
        raise HTTPException(status_code=404, detail="OAuth client not found")
    authorize_reserved_client_management(current_user, client)
    refuse_secret_for_jwt_bearer(client)

    # Perform rotation with credential rotation service
    rotation_service = CredentialRotationService(db)
    grace_hours = request.grace_period_hours if request else None

    new_secret_record, plain_secret = await rotation_service.rotate_secret(
        client=client,
        user=current_user,
        grace_hours=grace_hours,
    )

    grace_hours_used = (
        grace_hours if grace_hours is not None else settings.CLIENT_SECRET_ROTATION_GRACE_HOURS
    )
    expires_at = datetime.utcnow() + timedelta(hours=grace_hours_used)

    return OAuthClientSecretRotateResponse(
        client_id=client.client_id,
        client_secret=plain_secret,
        rotated_at=datetime.utcnow(),
        grace_period_hours=grace_hours_used,
        old_secrets_expire_at=expires_at,
    )


@router.get("/{client_id}/secrets", response_model=OAuthClientSecretStatusResponse)
async def get_oauth_client_secret_status(
    client_id: str,
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
    db: AsyncSession = Depends(get_db),
):
    """
    Get the status of all secrets for an OAuth2 client.

    Shows active secrets, their expiration times, and rotation recommendations.

    **Required permissions**: Client owner, org admin, or system admin
    """
    try:
        client_uuid = uuid.UUID(client_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid client_id format")

    client = await service.get_client(
        client_db_id=client_uuid,
        user=current_user,
        require_ownership=True,
    )

    if not client:
        raise HTTPException(status_code=404, detail="OAuth client not found")

    rotation_service = CredentialRotationService(db)
    status = await rotation_service.get_secret_status(client)

    return OAuthClientSecretStatusResponse(
        client_id=client.client_id,
        active_count=status["active_count"],
        total_count=status["total_count"],
        has_primary=status["has_primary"],
        primary_created_at=datetime.fromisoformat(status["primary_created_at"])
        if status["primary_created_at"]
        else None,
        primary_age_days=status["primary_age_days"],
        rotation_recommended=status["rotation_recommended"],
        max_age_days=status["max_age_days"],
        secrets=[
            OAuthClientSecretInfo(
                id=s["id"],
                prefix=s["prefix"],
                is_primary=s["is_primary"],
                created_at=datetime.fromisoformat(s["created_at"]),
                expires_at=datetime.fromisoformat(s["expires_at"]) if s["expires_at"] else None,
                revoked_at=datetime.fromisoformat(s["revoked_at"]) if s["revoked_at"] else None,
                last_used_at=datetime.fromisoformat(s["last_used_at"])
                if s["last_used_at"]
                else None,
                is_valid=s["is_valid"],
            )
            for s in status["secrets"]
        ],
    )


@router.post("/{client_id}/secrets/revoke")
async def revoke_oauth_client_secret(
    client_id: str,
    request: OAuthClientSecretRevokeRequest,
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
    db: AsyncSession = Depends(get_db),
):
    """
    Revoke a specific secret for an OAuth2 client.

    The secret will be immediately invalidated. Use with caution during rotation
    as this may break client applications still using the old secret.

    **Required permissions**: Client owner, org admin, or system admin
    """
    try:
        client_uuid = uuid.UUID(client_id)
        secret_uuid = uuid.UUID(request.secret_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ID format")

    client = await service.get_client(
        client_db_id=client_uuid,
        user=current_user,
        require_ownership=True,
    )

    if not client:
        raise HTTPException(status_code=404, detail="OAuth client not found")

    rotation_service = CredentialRotationService(db)
    revoked = await rotation_service.revoke_secret(secret_uuid, current_user)

    if not revoked:
        raise HTTPException(status_code=404, detail="Secret not found")

    return {"message": "Secret revoked successfully", "secret_id": request.secret_id}


@router.post("/{client_id}/secrets/revoke-all-old")
async def revoke_all_old_secrets(
    client_id: str,
    current_user: User = Depends(get_current_user),
    service: OAuthClientService = Depends(get_oauth_client_service),
    db: AsyncSession = Depends(get_db),
):
    """
    Revoke all non-primary secrets for an OAuth2 client.

    This immediately invalidates all secrets except the current primary.
    Useful for emergency situations where old secrets may be compromised.

    **Warning**: This may break client applications still using old secrets
    during a rotation grace period.

    **Required permissions**: Client owner, org admin, or system admin
    """
    try:
        client_uuid = uuid.UUID(client_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid client_id format")

    client = await service.get_client(
        client_db_id=client_uuid,
        user=current_user,
        require_ownership=True,
    )

    if not client:
        raise HTTPException(status_code=404, detail="OAuth client not found")

    rotation_service = CredentialRotationService(db)
    revoked_count = await rotation_service.revoke_all_except_primary(client, current_user)

    return {
        "message": f"Revoked {revoked_count} old secret(s)",
        "revoked_count": revoked_count,
    }


# Admin-only endpoints
@router.get("/admin/all", response_model=OAuthClientListResponse)
async def admin_list_all_oauth_clients(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    current_user: User = Depends(require_admin),
    service: OAuthClientService = Depends(get_oauth_client_service),
):
    """
    List all OAuth2 clients in the system (admin only).

    **Required permissions**: System admin
    """
    clients, total = await service.list_clients(
        user=current_user,
        page=page,
        per_page=per_page,
    )

    return OAuthClientListResponse(
        clients=[
            OAuthClientListItemResponse(
                id=str(c.id),
                client_id=c.client_id,
                name=c.name,
                description=c.description,
                redirect_uris=c.redirect_uris or [],
                allowed_scopes=c.allowed_scopes or [],
                grant_types=c.grant_types or [],
                audience=getattr(c, "audience", None),
                logo_url=c.logo_url,
                website_url=getattr(c, "website_url", None),
                is_active=c.is_active,
                is_confidential=c.is_confidential,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in clients
        ],
        total=total,
        page=page,
        per_page=per_page,
    )
