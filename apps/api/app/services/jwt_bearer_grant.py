"""The RFC 7523 jwt-bearer grant: one machine key, one technical account.

``grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer`` lets ONE machine
that holds a P-256 private key obtain, with no browser and no secret, a
short-lived access token for the ONE technical account bound to its client.
The token is person-shaped (``type: access``, ``orgs``, ``is_service_account:
true``) because the resource servers it is for accept a technical account and
refuse ``client_credentials`` tokens. ``docs/jwt-bearer-grant.md`` is the
contract; this module is every rule in it.

What is pure here (no database): JWK validation, the RFC 7638 thumbprint, and
assertion verification. What reads the database: the binding, the principal
checks, and the audit rows.

Every refusal is ``JwtBearerRefusal(reason)``. The token endpoint answers all
of them with the same ``invalid_grant`` body; the reason goes to the audit row
and the log, never to the caller.
"""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from datetime import datetime
from typing import Any, Optional

import jwt
from jwt.algorithms import ECAlgorithm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.reserved_oauth_grants import JWT_BEARER_GRANT
from app.models import AuditLog, OAuthClient, OrganizationMember, User, UserStatus
from app.models.oauth_client_jwt_bearer import OAuthClientJwtBearerBinding
from app.services.oauth_client_authority import ORG_ADMIN_ROLES

#: The only assertion algorithm. P-256 keys, ECDSA with SHA-256.
ASSERTION_ALGORITHM = "ES256"
#: Longest an assertion may live (``exp - iat``). One exchange needs seconds.
ASSERTION_MAX_LIFETIME_SECONDS = 120
#: Clock difference tolerated on ``iat`` and ``exp``.
ASSERTION_LEEWAY_SECONDS = 30
#: An assertion larger than this is not read.
ASSERTION_MAX_BYTES = 4096
#: Access-token lifetime. A caller that renews every 10 minutes keeps 5 minutes
#: of margin for a retry; a stolen token is useless after 15. No refresh token.
ACCESS_TOKEN_TTL_SECONDS = 900
#: ``token_use`` of every token this grant issues: how it was obtained.
TOKEN_USE = "jwt_bearer"
#: Two keys at most, so a rotation can overlap; never a pile of old keys.
MAX_KEYS = 2
#: Token requests (accepted or refused) per client per hour, counted once the
#: client is known. Above it the endpoint answers 429 until the hour turns.
RATE_LIMIT_PER_HOUR = 60
#: The scope every token carries. A jwt-bearer client holds no other.
SCOPE = "openid"
#: Claims that say "a person typed credentials". A jwt-bearer token never
#: carries one, so it can never satisfy a consumer's interactive sign-in check.
INTERACTIVE_CLAIMS = ("auth_time", "amr", "acr", "mfa_time", "sid", "nonce")
#: Membership role of a principal this module creates. Never an admin role.
PRINCIPAL_ROLE = "member"
#: RFC 2606: mail to ``.invalid`` is never delivered, so no sign-in link or
#: reset mail for a principal can reach anyone.
PRINCIPAL_EMAIL_DOMAIN = "jwt-bearer.janua.invalid"

_FORBIDDEN_HEADERS = ("jwk", "jku", "x5u", "x5c", "x5t", "x5t#S256", "crit")
_PUBLIC_JWK_MEMBERS = {"kty", "crv", "x", "y", "kid", "use", "alg"}


class JwtBearerRefusal(Exception):
    """A refused token request. ``reason`` is for the audit row, never the caller."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class InvalidPublicKey(ValueError):
    """A submitted JWK is not a public P-256 key this grant accepts."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def jwk_thumbprint(jwk: dict) -> str:
    """RFC 7638 SHA-256 thumbprint of an EC public JWK."""
    canonical = json.dumps(
        {"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"], "y": jwk["y"]},
        separators=(",", ":"),
        sort_keys=True,
    )
    return _b64url(hashlib.sha256(canonical.encode("ascii")).digest())


def normalize_public_jwk(jwk: Any) -> dict:
    """One submitted JWK as it is stored, or ``InvalidPublicKey``.

    Accepts only a PUBLIC P-256 signature key. Any private member (``d``), any
    unknown member, another curve or key type, a point not on the curve, and a
    ``kid`` that is not the key's own RFC 7638 thumbprint are refused. The
    stored form is exactly ``kty, crv, x, y, kid, use, alg``.
    """
    if not isinstance(jwk, dict):
        raise InvalidPublicKey("each key must be a JSON object")
    if "d" in jwk:
        raise InvalidPublicKey("private key material is never accepted")
    unknown = set(jwk) - _PUBLIC_JWK_MEMBERS
    if unknown:
        raise InvalidPublicKey("unsupported JWK members")
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        raise InvalidPublicKey("only EC P-256 keys are accepted")
    if jwk.get("use", "sig") != "sig" or jwk.get("alg", ASSERTION_ALGORITHM) != ASSERTION_ALGORITHM:
        raise InvalidPublicKey("the key must be an ES256 signature key")
    x, y = jwk.get("x"), jwk.get("y")
    if not isinstance(x, str) or not isinstance(y, str):
        raise InvalidPublicKey("the key has no public point")
    try:
        if len(_b64url_decode(x)) != 32 or len(_b64url_decode(y)) != 32:
            raise InvalidPublicKey("the public point is not a P-256 point")
        # Loads the point: refuses one that is not on the curve.
        ECAlgorithm.from_jwk(json.dumps({"kty": "EC", "crv": "P-256", "x": x, "y": y}))
    except InvalidPublicKey:
        raise
    except Exception as exc:
        raise InvalidPublicKey("the public point is not a P-256 point") from exc
    public = {"kty": "EC", "crv": "P-256", "x": x, "y": y}
    kid = jwk_thumbprint(public)
    if jwk.get("kid") not in (None, kid):
        raise InvalidPublicKey("kid must be the key's RFC 7638 thumbprint")
    return {**public, "kid": kid, "use": "sig", "alg": ASSERTION_ALGORITHM}


def normalize_public_jwks(keys: Any) -> list[dict]:
    """A submitted key set as it is stored: 1 or 2 distinct public keys."""
    if not isinstance(keys, list) or not 1 <= len(keys) <= MAX_KEYS:
        raise InvalidPublicKey(f"between 1 and {MAX_KEYS} keys are required")
    normalized = [normalize_public_jwk(key) for key in keys]
    if len({key["kid"] for key in normalized}) != len(normalized):
        raise InvalidPublicKey("keys must be distinct")
    return normalized


def stored_keys(binding: Optional[OAuthClientJwtBearerBinding]) -> list[dict]:
    """The usable keys of a binding. Anything not shaped like a stored key is dropped."""
    value = getattr(binding, "jwks", None)
    if not isinstance(value, list):
        return []
    return [
        key
        for key in value[:MAX_KEYS]
        if isinstance(key, dict) and isinstance(key.get("kid"), str) and "d" not in key
    ]


def is_jwt_bearer_client(client: Any) -> bool:
    """True when the client row's grants are exactly ``[jwt-bearer]``."""
    grants = getattr(client, "grant_types", None)
    return isinstance(grants, list) and grants == [JWT_BEARER_GRANT]


def client_names_jwt_bearer(client: Any) -> bool:
    """True when the row names the grant at all, alone or mixed with others."""
    grants = getattr(client, "grant_types", None)
    return isinstance(grants, (list, tuple)) and JWT_BEARER_GRANT in grants


def unverified_assertion(assertion: Any) -> tuple[dict, dict]:
    """Header and claims of an assertion, before any check of what they say.

    Only for finding the client to verify against (``iss``). Refuses anything
    that is not a compact JWS of bounded size naming an issuer.
    """
    if (
        not isinstance(assertion, str)
        or len(assertion) > ASSERTION_MAX_BYTES
        or assertion.count(".") != 2
    ):
        raise JwtBearerRefusal("assertion_malformed")
    try:
        header = jwt.get_unverified_header(assertion)
        claims = jwt.decode(assertion, options={"verify_signature": False})
    except Exception as exc:
        raise JwtBearerRefusal("assertion_malformed") from exc
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise JwtBearerRefusal("assertion_malformed")
    if not isinstance(claims.get("iss"), str) or not claims["iss"]:
        raise JwtBearerRefusal("assertion_issuer")
    return header, claims


def require_assertion_header(header: dict) -> str:
    """The ``kid`` of an acceptable header, or ``JwtBearerRefusal``.

    ES256 only, and none of the header members that would let an assertion
    choose its own verification key.
    """
    if header.get("alg") != ASSERTION_ALGORITHM:
        raise JwtBearerRefusal("assertion_algorithm")
    if header.get("typ", "JWT") != "JWT" or any(name in header for name in _FORBIDDEN_HEADERS):
        raise JwtBearerRefusal("assertion_header")
    if not isinstance(header.get("kid"), str) or not header["kid"]:
        raise JwtBearerRefusal("assertion_kid")
    return header["kid"]


def verify_assertion(
    assertion: str,
    *,
    keys: list[dict],
    client_id: str,
    principal_sub: str,
    token_endpoint: str,
    now: Optional[datetime] = None,
) -> dict:
    """The verified claims of an assertion, or ``JwtBearerRefusal``.

    RFC 7523 §3: ``iss`` is the client, ``sub`` the principal the token is for,
    ``aud`` this server's token endpoint. Signed ES256 by a key registered on
    the client and named by ``kid``. ``exp - iat`` at most
    ``ASSERTION_MAX_LIFETIME_SECONDS``. ``jti`` present (single use is the
    caller's job: it needs Redis).
    """
    header, _ = unverified_assertion(assertion)
    kid = require_assertion_header(header)
    key = next((k for k in keys if k.get("kid") == kid), None)
    if key is None:
        raise JwtBearerRefusal("assertion_key_unknown")
    try:
        public_key = ECAlgorithm.from_jwk(
            json.dumps({"kty": "EC", "crv": "P-256", "x": key["x"], "y": key["y"]})
        )
    except Exception as exc:
        raise JwtBearerRefusal("assertion_key_unusable") from exc
    try:
        claims = jwt.decode(
            assertion,
            public_key,
            algorithms=[ASSERTION_ALGORITHM],
            # Checked by hand below: PyJWT accepts an `aud` LIST that merely
            # contains the endpoint, and has no rule for the lifetime.
            options={
                "verify_aud": False,
                "verify_exp": False,
                "verify_iat": False,
                "verify_nbf": False,
                "require": ["iss", "sub", "aud", "exp", "iat", "jti"],
            },
        )
    except jwt.InvalidSignatureError as exc:
        raise JwtBearerRefusal("assertion_signature") from exc
    except jwt.MissingRequiredClaimError as exc:
        raise JwtBearerRefusal("assertion_claims") from exc
    except Exception as exc:
        raise JwtBearerRefusal("assertion_invalid") from exc

    if claims.get("iss") != client_id:
        raise JwtBearerRefusal("assertion_issuer")
    if claims.get("sub") != principal_sub:
        raise JwtBearerRefusal("assertion_subject")
    aud = claims.get("aud")
    if aud != token_endpoint and aud != [token_endpoint]:
        raise JwtBearerRefusal("assertion_audience")
    iat, exp = claims.get("iat"), claims.get("exp")
    if type(iat) is not int or type(exp) is not int:
        raise JwtBearerRefusal("assertion_claims")
    current = int(((now or datetime.utcnow()) - datetime(1970, 1, 1)).total_seconds())
    if exp <= iat or exp - iat > ASSERTION_MAX_LIFETIME_SECONDS:
        raise JwtBearerRefusal("assertion_lifetime")
    if exp <= current - ASSERTION_LEEWAY_SECONDS:
        raise JwtBearerRefusal("assertion_expired")
    if iat > current + ASSERTION_LEEWAY_SECONDS:
        raise JwtBearerRefusal("assertion_not_yet_valid")
    if "nbf" in claims and (
        type(claims["nbf"]) is not int or claims["nbf"] > current + ASSERTION_LEEWAY_SECONDS
    ):
        raise JwtBearerRefusal("assertion_not_yet_valid")
    jti = claims.get("jti")
    if not isinstance(jti, str) or not 16 <= len(jti) <= 128:
        raise JwtBearerRefusal("assertion_jti")
    return claims


def replay_key(client: OAuthClient, jti: str) -> str:
    """Redis key that makes one ``jti`` usable once per client."""
    digest = hashlib.sha256(jti.encode("utf-8")).hexdigest()
    return f"oauth:jwt_bearer:jti:{client.id}:{digest}"


def replay_ttl(claims: dict, now: Optional[datetime] = None) -> int:
    """How long a used ``jti`` is remembered: until the assertion cannot verify."""
    current = int(((now or datetime.utcnow()) - datetime(1970, 1, 1)).total_seconds())
    return max(1, int(claims["exp"]) - current + ASSERTION_LEEWAY_SECONDS + 1)


def rate_limit_key(client: OAuthClient, now: Optional[datetime] = None) -> str:
    window = (now or datetime.utcnow()).strftime("%Y%m%d%H")
    return f"oauth:jwt_bearer:rate:{client.id}:{window}"


def require_client_shape(client: OAuthClient, platform_audience: str) -> None:
    """The client row itself must be a well-formed jwt-bearer client.

    Checked at every token request, not only at registration: a row edited
    behind the API (or written before a rule existed) issues nothing.
    """
    if not client.is_active:
        raise JwtBearerRefusal("client_disabled")
    if not is_jwt_bearer_client(client):
        raise JwtBearerRefusal("client_grant")
    if not client.is_confidential:
        raise JwtBearerRefusal("client_public")
    if client.organization_id is None:
        raise JwtBearerRefusal("client_unbound")
    if client.redirect_uris:
        raise JwtBearerRefusal("client_has_callbacks")
    audience = (client.audience or "").strip()
    if not audience or audience == platform_audience:
        # A token on the platform audience would be accepted by Janua's own
        # API as the principal's session. This grant never issues one.
        raise JwtBearerRefusal("client_audience")
    if list(client.allowed_scopes or []) != [SCOPE]:
        raise JwtBearerRefusal("client_scopes")


async def get_binding(
    db: AsyncSession, client: OAuthClient
) -> Optional[OAuthClientJwtBearerBinding]:
    return (
        await db.execute(
            select(OAuthClientJwtBearerBinding).where(
                OAuthClientJwtBearerBinding.client_id == client.id
            )
        )
    ).scalar_one_or_none()


async def require_principal(
    db: AsyncSession, client: OAuthClient, binding: OAuthClientJwtBearerBinding
) -> User:
    """The bound principal, only while it is exactly what the binding promised.

    A technical account (``is_service_account``), active, with no password, no
    MFA enrolment and no platform authority, whose ONLY membership is an active
    non-admin membership in the client's organization. One membership more,
    one less, or any other state refuses the token (fail closed): the token
    would otherwise carry authority nobody reviewed for this key.
    """
    user = (
        await db.execute(select(User).where(User.id == binding.principal_user_id))
    ).scalar_one_or_none()
    if user is None:
        raise JwtBearerRefusal("principal_missing")
    if user.status != UserStatus.ACTIVE or not user.is_active:
        raise JwtBearerRefusal("principal_inactive")
    if not user.is_service_account:
        raise JwtBearerRefusal("principal_not_technical")
    if user.is_admin:
        raise JwtBearerRefusal("principal_is_admin")
    if user.password_hash or user.mfa_enabled:
        raise JwtBearerRefusal("principal_has_credentials")
    if user.tenant_id is not None:
        raise JwtBearerRefusal("principal_in_tenant_pool")
    memberships = (
        (await db.execute(select(OrganizationMember).where(OrganizationMember.user_id == user.id)))
        .scalars()
        .all()
    )
    if len(memberships) != 1:
        raise JwtBearerRefusal("principal_memberships")
    membership = memberships[0]
    if (
        str(membership.organization_id) != str(client.organization_id)
        or membership.status != "active"
    ):
        raise JwtBearerRefusal("principal_memberships")
    if (membership.role or PRINCIPAL_ROLE) in ORG_ADMIN_ROLES:
        raise JwtBearerRefusal("principal_org_admin")
    return user


def strip_interactive_claims(claims: dict) -> dict:
    """Remove every claim that would say a person typed credentials."""
    for name in INTERACTIVE_CLAIMS:
        claims.pop(name, None)
    return claims


def principal_email(client: OAuthClient) -> str:
    return f"{client.client_id.lower()}@{PRINCIPAL_EMAIL_DOMAIN}"


def audit_row(
    *,
    action: str,
    client: Optional[OAuthClient],
    actor: Optional[User] = None,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
) -> AuditLog:
    """An ``audit_logs`` row for an issuance, a refusal or an admin change.

    Never holds an assertion, a token or key material: the public ``client_id``,
    a key's ``kid`` (a hash of a public key), a reason code and ids only.
    """
    body = {"via": "oauth.token.jwt_bearer", **(details or {})}
    if client is not None:
        body["client_id"] = client.client_id
    return AuditLog(
        id=uuid.uuid4(),
        user_id=getattr(actor, "id", None),
        action=action,
        resource_type="oauth_client",
        resource_id=getattr(client, "id", None),
        details=body,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:512] or None,
    )


__all__ = [
    "ACCESS_TOKEN_TTL_SECONDS",
    "ASSERTION_ALGORITHM",
    "ASSERTION_LEEWAY_SECONDS",
    "ASSERTION_MAX_LIFETIME_SECONDS",
    "INTERACTIVE_CLAIMS",
    "InvalidPublicKey",
    "JwtBearerRefusal",
    "MAX_KEYS",
    "PRINCIPAL_EMAIL_DOMAIN",
    "PRINCIPAL_ROLE",
    "RATE_LIMIT_PER_HOUR",
    "SCOPE",
    "TOKEN_USE",
    "audit_row",
    "client_names_jwt_bearer",
    "get_binding",
    "is_jwt_bearer_client",
    "jwk_thumbprint",
    "normalize_public_jwk",
    "normalize_public_jwks",
    "principal_email",
    "rate_limit_key",
    "replay_key",
    "replay_ttl",
    "require_assertion_header",
    "require_client_shape",
    "require_principal",
    "stored_keys",
    "strip_interactive_claims",
    "unverified_assertion",
    "verify_assertion",
]
