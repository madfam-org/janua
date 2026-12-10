"""
OAuth2 Client Management Schemas

Pydantic models for OAuth2 client registration and management.
These schemas support Janua acting as an OAuth2 Provider (IdP).
"""

import re
from datetime import datetime
from typing import List, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.reserved_oauth_grants import JWT_BEARER_GRANT

#: Grant types a client row may name. ``jwt-bearer`` (RFC 7523) is reserved to
#: platform admins (`core/reserved_oauth_grants.py`) and never mixes with
#: another grant.
VALID_GRANT_TYPES = frozenset(
    {"authorization_code", "refresh_token", "client_credentials", "implicit", JWT_BEARER_GRANT}
)


def _validated_grant_types(grant_types: List[str]) -> List[str]:
    for grant_type in grant_types:
        if grant_type not in VALID_GRANT_TYPES:
            raise ValueError(f"Invalid grant type: {grant_type}")
    if JWT_BEARER_GRANT in grant_types and grant_types != [JWT_BEARER_GRANT]:
        raise ValueError("The jwt-bearer grant cannot be combined with any other grant")
    return grant_types


class OAuthClientCreate(BaseModel):
    """Schema for creating a new OAuth2 client"""

    name: str = Field(..., min_length=1, max_length=255, description="Client application name")
    description: Optional[str] = Field(None, max_length=1000, description="Client description")
    redirect_uris: List[str] = Field(
        default_factory=list,
        description=(
            "Allowed redirect URIs for interactive OAuth flows. "
            "Machine-only client_credentials clients may leave this empty."
        ),
    )
    allowed_scopes: Optional[List[str]] = Field(
        default=["openid", "profile", "email"],
        description="Allowed OAuth scopes for this client",
    )
    grant_types: Optional[List[str]] = Field(
        default=["authorization_code", "refresh_token"],
        description="Allowed OAuth grant types",
    )
    audience: Optional[str] = Field(
        None,
        max_length=255,
        description="Per-client JWT audience claim. Falls back to global JWT_AUDIENCE if not set.",
    )
    organization_id: Optional[str] = Field(
        None,
        description=(
            "Optional organization UUID to scope machine tokens and downstream org_id claims. "
            "Register routes may accept this in the body; user-authenticated routes may also "
            "use their organization_id query parameter."
        ),
    )
    client_key: Optional[str] = Field(
        None,
        max_length=255,
        description=(
            "Stable logical key for internal /register reconciliation. "
            "When no separate storage exists, this should match audience."
        ),
    )
    logo_url: Optional[str] = Field(None, max_length=500, description="Client logo URL")
    website_url: Optional[str] = Field(None, max_length=500, description="Client website URL")
    is_confidential: Optional[bool] = Field(
        default=True,
        description="True for server-side apps (require secret), False for SPAs/mobile",
    )
    client_id: Optional[str] = Field(
        None,
        max_length=64,
        description=(
            "Optional pre-assigned public client identifier (must start with jnc_). "
            "Use when a consumer requires a fixed client_id across environments."
        ),
    )
    allow_duplicate: bool = Field(
        default=False,
        description=(
            "Deliberately create a second client sharing an existing ACTIVE client's "
            "name. Defaults to False, so an accidental repeat create is rejected with "
            "409 rather than silently minting another secret. Secret rotation does not "
            "need this — use POST /oauth/clients/{client_id}/rotate."
        ),
    )

    @field_validator("client_id")
    @classmethod
    def validate_client_id(cls, v: Optional[str]) -> Optional[str]:
        """Validate optional pinned client_id format."""
        if v is None:
            return v
        if not re.match(r"^jnc_[A-Za-z0-9_-]{8,56}$", v):
            raise ValueError("client_id must start with jnc_ and use URL-safe characters")
        return v

    @field_validator("redirect_uris")
    @classmethod
    def validate_redirect_uris(cls, v: List[str]) -> List[str]:
        """Validate redirect URIs are valid URLs or localhost"""
        validated = []
        for uri in v:
            parsed = urlparse(uri)
            # Allow localhost for development
            if parsed.netloc.startswith("localhost") or parsed.netloc.startswith("127.0.0.1"):
                validated.append(uri)
                continue
            # Require HTTPS for production
            if parsed.scheme != "https":
                raise ValueError(f"Redirect URI must use HTTPS: {uri}")
            if not parsed.netloc:
                raise ValueError(f"Invalid redirect URI: {uri}")
            validated.append(uri)
        return validated

    @field_validator("allowed_scopes")
    @classmethod
    def validate_scopes(cls, v: Optional[List[str]]) -> List[str]:
        """Validate OAuth scopes.

        Accepts standard OIDC/Janua scopes plus namespaced scopes in
        ``namespace:action`` format (e.g. ``billing:read``, ``cards:write``).
        """
        base_scopes = {"openid", "profile", "email", "offline_access", "api", "admin"}
        if v is None:
            return ["openid", "profile", "email"]
        for scope in v:
            if scope in base_scopes:
                continue
            # Dotted namespaces match protected-resource scopes such as map.sim:read.
            # Hyphens are allowed on both sides, matching the app-role shape the
            # token endpoint already emits (oauth_provider.APP_ROLE_SCOPE_PATTERN)
            # and the scope #635's payment-notice boundary requires
            # (``crea-map:payment-mail``). Without this, Janua's own client
            # registration refused the only scope that endpoint accepts.
            if not re.match(r"^[a-z][a-z0-9._-]*:[a-z][a-z0-9_-]*$", scope):
                raise ValueError(
                    f"Invalid scope: {scope}. "
                    f"Use base scopes ({', '.join(sorted(base_scopes))}) "
                    f"or namespace:action format (e.g. billing:read)"
                )
        return v

    @field_validator("grant_types")
    @classmethod
    def validate_grant_types(cls, v: Optional[List[str]]) -> List[str]:
        """Validate OAuth grant types"""
        if v is None:
            return ["authorization_code", "refresh_token"]
        return _validated_grant_types(v)

    @model_validator(mode="after")
    def validate_redirects_for_grants(self) -> "OAuthClientCreate":
        """Require redirect URIs only for interactive OAuth grants."""
        grant_types = self.grant_types or []
        interactive_grants = {"authorization_code", "implicit"}
        if interactive_grants.intersection(grant_types) and not self.redirect_uris:
            raise ValueError(
                "redirect_uris are required for authorization_code or implicit clients"
            )
        if JWT_BEARER_GRANT in grant_types:
            # The shape the token endpoint re-checks at every request
            # (`services/jwt_bearer_grant.require_client_shape`).
            if self.redirect_uris:
                raise ValueError("A jwt-bearer client has no redirect URIs")
            if self.is_confidential is False:
                raise ValueError("A jwt-bearer client must be confidential")
            if not (self.audience or self.client_key):
                raise ValueError("A jwt-bearer client requires an audience of its own")
            if self.allowed_scopes != ["openid"]:
                raise ValueError("A jwt-bearer client's allowed_scopes must be exactly ['openid']")
        return self


class OAuthClientUpdate(BaseModel):
    """Schema for updating an OAuth2 client"""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=1000)
    redirect_uris: Optional[List[str]] = None
    allowed_scopes: Optional[List[str]] = None
    grant_types: Optional[List[str]] = None
    audience: Optional[str] = Field(None, max_length=255)
    logo_url: Optional[str] = Field(None, max_length=500)
    website_url: Optional[str] = Field(None, max_length=500)
    is_active: Optional[bool] = None

    @field_validator("grant_types")
    @classmethod
    def validate_grant_types(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        """Only known grant types; jwt-bearer never mixed with another."""
        return None if v is None else _validated_grant_types(v)

    @field_validator("redirect_uris")
    @classmethod
    def validate_redirect_uris(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        """Validate redirect URIs if provided"""
        if v is None:
            return None
        validated = []
        for uri in v:
            parsed = urlparse(uri)
            if parsed.netloc.startswith("localhost") or parsed.netloc.startswith("127.0.0.1"):
                validated.append(uri)
                continue
            if parsed.scheme != "https":
                raise ValueError(f"Redirect URI must use HTTPS: {uri}")
            if not parsed.netloc:
                raise ValueError(f"Invalid redirect URI: {uri}")
            validated.append(uri)
        return validated


class OAuthClientResponse(BaseModel):
    """Basic OAuth2 client response (list view)"""

    id: str
    client_id: str
    name: str
    description: Optional[str] = None
    is_active: bool
    is_confidential: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class OAuthClientListItemResponse(OAuthClientResponse):
    """Enriched OAuth2 client for list views (no secret, no last_used_at)"""

    redirect_uris: List[str] = Field(default_factory=list)
    allowed_scopes: List[str] = Field(default_factory=list)
    grant_types: List[str] = Field(default_factory=list)
    audience: Optional[str] = None
    logo_url: Optional[str] = None
    website_url: Optional[str] = None


class OAuthClientDetailResponse(OAuthClientResponse):
    """Detailed OAuth2 client response"""

    client_secret: Optional[str] = Field(
        None, description="Only returned on creation, never stored in plain text"
    )
    redirect_uris: List[str]
    allowed_scopes: List[str]
    grant_types: List[str]
    audience: Optional[str] = None
    logo_url: Optional[str] = None
    website_url: Optional[str] = None
    last_used_at: Optional[datetime] = None
    organization_id: Optional[str] = None


class OAuthClientListResponse(BaseModel):
    """Paginated list of OAuth2 clients"""

    clients: List[OAuthClientListItemResponse]
    total: int
    page: int
    per_page: int


class OAuthClientSecretRotateResponse(BaseModel):
    """Response after rotating client secret"""

    client_id: str
    client_secret: str = Field(..., description="New client secret (save immediately)")
    rotated_at: datetime
    grace_period_hours: int = Field(..., description="Hours before old secrets expire")
    old_secrets_expire_at: datetime = Field(..., description="When old secrets become invalid")
    message: str = "Client secret rotated successfully. Save the new secret immediately."


class OAuthClientSecretInfo(BaseModel):
    """Information about a single client secret"""

    id: str
    prefix: str = Field(..., description="Display prefix (e.g., jns_abc...)")
    is_primary: bool
    created_at: datetime
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    is_valid: bool


class OAuthClientSecretStatusResponse(BaseModel):
    """Status of client secret rotation"""

    client_id: str
    active_count: int = Field(..., description="Number of currently active secrets")
    total_count: int = Field(..., description="Total secrets (including expired/revoked)")
    has_primary: bool
    primary_created_at: Optional[datetime] = None
    primary_age_days: Optional[int] = None
    rotation_recommended: bool = Field(
        ..., description="True if rotation is recommended based on age"
    )
    max_age_days: int = Field(..., description="Maximum recommended age for secrets")
    secrets: List[OAuthClientSecretInfo]


class OAuthClientSecretRevokeRequest(BaseModel):
    """Request to revoke a specific secret"""

    secret_id: str = Field(..., description="ID of the secret to revoke")


class OAuthClientSecretRotateRequest(BaseModel):
    """Optional parameters for secret rotation"""

    grace_period_hours: Optional[int] = Field(
        None,
        ge=0,
        le=168,
        description="Hours before old secrets expire (0-168, default from config)",
    )
