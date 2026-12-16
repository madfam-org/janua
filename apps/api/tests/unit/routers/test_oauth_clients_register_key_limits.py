"""What POST /api/v1/oauth/clients/register may do with the internal key alone.

The key may create an ordinary client and re-register a client with its current
security values. Changing where a client's codes go, which audience its tokens
name, whether it needs a secret, or adding a reserved scope or grant, and creating
a reserved or organization-bound client, are a signed-in platform admin's acts.
Refusals are 403, name fields only, and write nothing.
"""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.core.redis import get_redis
from app.database import get_db
from app.main import app
from app.models import Base, OAuthClient, Organization, User, UserStatus

INTERNAL_KEY = "test-internal-api-key-key-limits"
REGISTER_URL = "/api/v1/oauth/clients/register"
SCOPES_URL = "/api/v1/internal/oauth-clients/{client_id}/scopes"
HEADERS = {"X-Internal-API-Key": INTERNAL_KEY}


@pytest_asyncio.fixture
async def env():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    from unittest.mock import AsyncMock

    redis = AsyncMock()
    redis.ping.return_value = True
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = lambda: redis
    previous_key = settings.INTERNAL_API_KEY
    settings.INTERNAL_API_KEY = INTERNAL_KEY

    admin = User(
        id=uuid.uuid4(),
        email="admin-key-limits@janua.test",
        email_verified=True,
        status=UserStatus.ACTIVE,
        is_admin=True,
        is_active=True,
    )
    async with session_factory() as session:
        session.add(admin)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, session_factory, admin

    app.dependency_overrides.clear()
    settings.INTERNAL_API_KEY = previous_key
    await engine.dispose()


def _login(name: str = "acme-portal-login") -> dict:
    return {
        "name": name,
        "redirect_uris": ["https://portal.acme.test/api/auth/callback"],
        "audience": "acme-portal",
        "allowed_scopes": ["openid", "profile", "email"],
        "grant_types": ["authorization_code", "refresh_token"],
        "is_confidential": True,
    }


def _admin_row(created_by: uuid.UUID, payload: dict, client_id: str | None = None) -> OAuthClient:
    """A row as a platform admin registers it, written directly (no secret is used)."""
    return OAuthClient(
        id=uuid.uuid4(),
        created_by=created_by,
        client_id=client_id or f"jnc_{uuid.uuid4().hex[:24]}",
        client_secret_hash="fixture-hash-not-a-credential",
        client_secret_prefix="jns_fixt",
        name=payload["name"],
        redirect_uris=payload.get("redirect_uris") or [],
        audience=payload.get("audience"),
        allowed_scopes=payload.get("allowed_scopes") or [],
        grant_types=payload.get("grant_types") or [],
        is_active=True,
        is_confidential=payload.get("is_confidential", True),
    )


async def _register(client: AsyncClient, payload: dict):
    return await client.post(REGISTER_URL, json=payload, headers=HEADERS)


def _message(response) -> str:
    """The refusal text, from Janua's error envelope."""
    body = response.json()
    return body.get("detail") or body.get("error", {}).get("message", "")


async def _row(session_factory, name: str) -> OAuthClient:
    async with session_factory() as session:
        return (
            await session.execute(select(OAuthClient).where(OAuthClient.name == name))
        ).scalar_one()


# ------------------------------------------------------------------ converge


@pytest.mark.asyncio
async def test_unchanged_reregistration_still_converges(env):
    client, _, _ = env
    assert (await _register(client, _login())).status_code == 201
    again = await _register(client, _login())
    assert again.status_code == 200, again.text
    assert again.json()["client_secret"] is None


@pytest.mark.asyncio
async def test_list_order_alone_is_not_a_change(env):
    client, _, _ = env
    assert (await _register(client, _login())).status_code == 201
    reordered = _login()
    reordered["allowed_scopes"] = ["email", "openid", "profile"]
    reordered["grant_types"] = ["refresh_token", "authorization_code"]
    assert (await _register(client, reordered)).status_code == 200


@pytest.mark.asyncio
async def test_description_and_links_still_reconcile(env):
    client, session_factory, _ = env
    assert (await _register(client, _login())).status_code == 201
    updated = {**_login(), "description": "Acme portal", "website_url": "https://acme.test"}
    assert (await _register(client, updated)).status_code == 200
    assert (await _row(session_factory, "acme-portal-login")).description == "Acme portal"


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"redirect_uris": ["https://elsewhere.test/callback"]}, "redirect_uris"),
        ({"audience": "acme-portal-v2"}, "audience"),
        ({"is_confidential": False}, "is_confidential"),
        (
            {"allowed_scopes": ["openid", "profile", "email", "crea-map:payment-mail"]},
            "allowed_scopes",
        ),
    ],
)
@pytest.mark.asyncio
async def test_security_changes_are_refused_and_nothing_is_written(env, change, field):
    client, session_factory, _ = env
    assert (await _register(client, _login())).status_code == 201
    before = await _row(session_factory, "acme-portal-login")

    refused = await _register(client, {**_login(), **change})
    assert refused.status_code == 403, refused.text
    assert field in _message(refused)

    after = await _row(session_factory, "acme-portal-login")
    assert after.redirect_uris == before.redirect_uris
    assert after.audience == before.audience
    assert after.is_confidential == before.is_confidential
    assert after.allowed_scopes == before.allowed_scopes


@pytest.mark.asyncio
async def test_adding_an_ordinary_scope_still_converges(env):
    client, session_factory, _ = env
    assert (await _register(client, _login())).status_code == 201
    widened = {**_login(), "allowed_scopes": ["openid", "profile", "email", "offline_access"]}
    assert (await _register(client, widened)).status_code == 200
    assert "offline_access" in (await _row(session_factory, "acme-portal-login")).allowed_scopes


@pytest.mark.asyncio
async def test_admin_registered_reserved_client_converges_unchanged(env):
    """A client a platform admin registered for a reserved audience (Karafiel's
    shape) keeps converging when its caller re-submits the same values."""
    client, session_factory, admin = env
    payload = {
        "name": "nauta-legal-drafts",
        "redirect_uris": [],
        "audience": "karafiel-api",
        "allowed_scopes": ["legal:draft"],
        "grant_types": ["client_credentials"],
        "is_confidential": True,
    }
    async with session_factory() as session:
        session.add(_admin_row(admin.id, payload))
        await session.commit()
    again = await _register(client, payload)
    assert again.status_code == 200, again.text

    moved = await _register(client, {**payload, "audience": "dhanam-api"})
    assert moved.status_code == 403
    assert (await _row(session_factory, "nauta-legal-drafts")).audience == "karafiel-api"


# -------------------------------------------------------------------- create


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (
            {
                "audience": "karafiel-api",
                "grant_types": ["client_credentials"],
                "redirect_uris": [],
            },
            "audience",
        ),
        ({"allowed_scopes": ["openid", "crea-map:payment-mail"]}, "allowed_scopes"),
    ],
)
@pytest.mark.asyncio
async def test_reserved_values_cannot_be_created_with_the_key(env, change, field):
    client, session_factory, _ = env
    refused = await _register(client, {**_login("acme-reserved"), **change})
    assert refused.status_code == 403, refused.text
    assert field in _message(refused)
    async with session_factory() as session:
        rows = (
            (await session.execute(select(OAuthClient).where(OAuthClient.name == "acme-reserved")))
            .scalars()
            .all()
        )
    assert rows == []


@pytest.mark.asyncio
async def test_organization_bound_client_cannot_be_created_with_the_key(env):
    client, session_factory, admin = env
    org_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Organization(id=org_id, name="Acme", slug="acme", owner_id=admin.id))
        await session.commit()
    refused = await _register(client, {**_login("acme-bound"), "organization_id": str(org_id)})
    assert refused.status_code == 403, refused.text
    assert "organization_id" in _message(refused)


@pytest.mark.asyncio
async def test_ordinary_client_is_still_created_with_the_key(env):
    client, _, _ = env
    created = await _register(client, _login("acme-ordinary"))
    assert created.status_code == 201
    assert created.json()["client_secret"] is not None


# ------------------------------------------------------------- scope grants


@pytest.mark.asyncio
async def test_scope_grant_refuses_a_reserved_scope(env):
    client, session_factory, _ = env
    created = await _register(client, _login("acme-scoped"))
    client_id = created.json()["client_id"]
    refused = await client.post(
        SCOPES_URL.format(client_id=client_id),
        json={"scope": "crea-map:payment-mail"},
        headers=HEADERS,
    )
    assert refused.status_code == 403, refused.text
    assert (
        "crea-map:payment-mail" not in (await _row(session_factory, "acme-scoped")).allowed_scopes
    )

    ordinary = await client.post(
        SCOPES_URL.format(client_id=client_id),
        json={"scope": "hcm:hr"},
        headers=HEADERS,
    )
    assert ordinary.status_code in (200, 201), ordinary.text


# ------------------------------------------------------- review additions


@pytest.mark.asyncio
async def test_reserved_name_cannot_be_created_with_the_key(env):
    client, _, _ = env
    refused = await _register(client, _login("madfam-console"))
    assert refused.status_code == 403, refused.text
    assert "name" in _message(refused)


@pytest.mark.asyncio
async def test_client_key_alias_counts_as_the_audience(env):
    client, _, _ = env
    payload = {**_login("acme-alias"), "audience": None, "client_key": "karafiel-api"}
    refused = await _register(client, payload)
    assert refused.status_code == 403, refused.text
    assert "audience" in _message(refused)


@pytest.mark.asyncio
async def test_pinned_client_id_cannot_be_created_with_the_key(env):
    client, _, _ = env
    refused = await _register(
        client, {**_login("acme-pinned"), "client_id": "jnc_acmePinnedClient0123456789AB"}
    )
    assert refused.status_code == 403, refused.text
    assert "client_id" in _message(refused)


@pytest.mark.asyncio
async def test_key_may_not_add_client_credentials_to_any_client(env):
    client, session_factory, _ = env
    assert (await _register(client, _login())).status_code == 201
    widened = {
        **_login(),
        "grant_types": ["authorization_code", "refresh_token", "client_credentials"],
    }
    refused = await _register(client, widened)
    assert refused.status_code == 403, refused.text
    assert "grant_types" in _message(refused)
    assert (
        "client_credentials" not in (await _row(session_factory, "acme-portal-login")).grant_types
    )


@pytest.mark.asyncio
async def test_scopes_of_a_reserved_client_are_fixed_for_the_key(env):
    client, session_factory, admin = env
    payload = {
        "name": "acme-karafiel-login",
        "redirect_uris": ["https://acme.test/callback"],
        "audience": "karafiel-api",
        "allowed_scopes": ["openid", "profile", "email"],
        "grant_types": ["authorization_code", "refresh_token"],
        "is_confidential": True,
    }
    async with session_factory() as session:
        session.add(_admin_row(admin.id, payload))
        await session.commit()
    widened = {**payload, "allowed_scopes": ["openid", "profile", "email", "offline_access"]}
    refused = await _register(client, widened)
    assert refused.status_code == 403, refused.text
    assert "allowed_scopes" in _message(refused)
    assert (await _register(client, payload)).status_code == 200


@pytest.mark.asyncio
async def test_converge_keeps_the_stored_redirect_order(env):
    client, session_factory, _ = env
    first = {
        **_login(),
        "redirect_uris": ["https://portal.acme.test/callback", "http://localhost:3000/callback"],
    }
    assert (await _register(client, first)).status_code == 201
    reordered = {**first, "redirect_uris": list(reversed(first["redirect_uris"]))}
    assert (await _register(client, reordered)).status_code == 200
    stored = (await _row(session_factory, "acme-portal-login")).redirect_uris
    assert stored == first["redirect_uris"]
