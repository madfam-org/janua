"""
Unit tests for POST /api/v1/oauth/clients/register and internal name lookup.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.core.redis import get_redis
from app.database import get_db
from app.main import app
from app.models import Base, User, UserStatus

INTERNAL_KEY = "test-internal-api-key-register"
REGISTER_URL = "/api/v1/oauth/clients/register"
LOOKUP_URL = "/api/v1/oauth/clients/internal/by-name"


@pytest_asyncio.fixture
async def oauth_register_client():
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

    settings.INTERNAL_API_KEY = INTERNAL_KEY

    admin = User(
        id=uuid.uuid4(),
        email="admin-bootstrap@janua.test",
        email_verified=True,
        status=UserStatus.ACTIVE,
        is_admin=True,
        is_active=True,
    )
    async with session_factory() as session:
        session.add(admin)
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Tests that need a pinned row seed it as the platform admin would.
        client.session_factory = session_factory
        client.admin_id = admin.id
        yield client

    app.dependency_overrides.clear()
    settings.INTERNAL_API_KEY = None
    await engine.dispose()


def _client_payload(name: str = "test-consumer-app") -> dict:
    return {
        "name": name,
        "redirect_uris": [
            "https://app.example.com/api/auth/callback",
            "http://localhost:3000/api/auth/callback",
        ],
        "audience": "test-consumer-api",
        "allowed_scopes": ["openid", "profile", "email"],
        "grant_types": ["authorization_code", "refresh_token"],
        "is_confidential": True,
    }


@pytest.mark.asyncio
async def test_register_creates_client_with_secret(oauth_register_client: AsyncClient):
    payload = _client_payload("register-create-once")
    response = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == payload["name"]
    assert body["client_id"].startswith("jnc_")
    assert body["client_secret"] is not None
    assert body["client_secret"].startswith("jns_")


@pytest.mark.parametrize("kind", ["ui", "mcp"])
@pytest.mark.asyncio
async def test_training_declarations_register_separate_generated_clients(
    oauth_register_client: AsyncClient, kind: str
):
    path = Path(__file__).resolve().parents[5] / "examples" / "crea-sim"
    manifest = yaml.safe_load((path / f"janua.{kind}.client.yaml").read_text())
    assert manifest["apiVersion"] == "janua.dev/v1"
    assert manifest["kind"] == "OAuthClient"
    payload = {"name": manifest["metadata"]["name"], **manifest["spec"]}
    assert "client_id" not in payload and "client_secret" not in payload
    assert payload["grant_types"] == ["authorization_code", "refresh_token"]
    assert payload["is_confidential"] is True
    expected_callback = (
        "https://sim.creatumundo.mx/auth/callback"
        if kind == "ui"
        else "https://sim.creatumundo.mx/auth/mcp/callback"
    )
    assert payload["redirect_uris"] == [expected_callback]
    expected_scopes = (
        ["openid", "profile", "email", "offline_access"]
        if kind == "ui"
        else ["map.sim:read", "map.sim:write", "offline_access"]
    )
    assert payload["allowed_scopes"] == expected_scopes

    first = await oauth_register_client.post(
        REGISTER_URL, json=payload, headers={"X-Internal-API-Key": INTERNAL_KEY}
    )
    assert first.status_code == 201
    created = first.json()
    assert created["client_id"].startswith("jnc_")
    assert created["client_id"] != payload["name"]
    assert created["audience"] == payload["audience"] == payload["name"]
    assert created["allowed_scopes"] == expected_scopes
    assert created["client_secret"] is not None

    repeated = await oauth_register_client.post(
        REGISTER_URL, json=payload, headers={"X-Internal-API-Key": INTERNAL_KEY}
    )
    assert repeated.status_code == 200
    assert repeated.json()["client_id"] == created["client_id"]
    assert repeated.json()["client_secret"] is None


@pytest.mark.parametrize("scope", ["map.sim read", "map.sim/read", "map.sim:", ":read"])
@pytest.mark.asyncio
async def test_register_still_rejects_malformed_resource_scopes(
    oauth_register_client: AsyncClient, scope: str
):
    payload = _client_payload("malformed-resource-scope")
    payload["allowed_scopes"] = [scope]
    response = await oauth_register_client.post(
        REGISTER_URL, json=payload, headers={"X-Internal-API-Key": INTERNAL_KEY}
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_is_idempotent_without_secret(oauth_register_client: AsyncClient):
    payload = _client_payload("register-idempotent")
    first = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert first.status_code == 201
    created_id = first.json()["client_id"]

    second = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert second.status_code == 200
    body = second.json()
    assert body["client_id"] == created_id
    assert body["client_secret"] is None


async def _seed_pinned(client: AsyncClient, payload: dict) -> None:
    """A pinned-id row as a platform admin registers it (pinning is an operator act)."""
    from app.models import OAuthClient

    async with client.session_factory() as session:
        session.add(
            OAuthClient(
                id=uuid.uuid4(),
                created_by=client.admin_id,
                client_id=payload["client_id"],
                client_secret_hash="fixture-hash-not-a-credential",
                client_secret_prefix="jns_fixt",
                name=payload["name"],
                redirect_uris=payload["redirect_uris"],
                audience=payload["audience"],
                allowed_scopes=payload["allowed_scopes"],
                grant_types=payload["grant_types"],
                is_active=True,
                is_confidential=payload["is_confidential"],
            )
        )
        await session.commit()


@pytest.mark.asyncio
async def test_register_refuses_pinned_client_id_on_create(oauth_register_client: AsyncClient):
    payload = _client_payload("register-pinned-id")
    payload["client_id"] = "jnc_pinnedTestClientId0123456789AB"
    response = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_register_pinned_client_id_is_idempotent(oauth_register_client: AsyncClient):
    pinned = "jnc_pinnedIdempotentClient0123456"
    payload = _client_payload("register-pinned-idempotent")
    payload["client_id"] = pinned
    await _seed_pinned(oauth_register_client, payload)

    second = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert second.status_code == 200
    assert second.json()["client_id"] == pinned
    assert second.json()["client_secret"] is None


@pytest.mark.asyncio
async def test_register_rejects_client_id_name_mismatch(oauth_register_client: AsyncClient):
    """An existing registration must NOT be silently rebound to a *different*
    pinned client_id: that is a 409."""
    payload = _client_payload("register-conflict-a")
    payload["client_id"] = "jnc_conflictClientId0123456789012"
    await _seed_pinned(oauth_register_client, payload)

    payload["client_id"] = "jnc_conflictClientId9876543210987"
    second = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_register_rejects_invalid_internal_key(oauth_register_client: AsyncClient):
    response = await oauth_register_client.post(
        REGISTER_URL,
        json=_client_payload("register-bad-key"),
        headers={"X-Internal-API-Key": "wrong-key"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_register_requires_internal_key_header(oauth_register_client: AsyncClient):
    response = await oauth_register_client.post(
        REGISTER_URL,
        json=_client_payload("register-missing-key"),
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_validates_redirect_uri_https(oauth_register_client: AsyncClient):
    payload = _client_payload("register-bad-redirect")
    payload["redirect_uris"] = ["http://evil.example.com/callback"]
    response = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_allows_machine_client_without_redirects(
    oauth_register_client: AsyncClient,
):
    payload = {
        "name": "register-machine-probe",
        "redirect_uris": [],
        "grant_types": ["client_credentials"],
        # An ordinary scope: a reserved one (e.g. yantra4d:quote) is a platform
        # admin's registration (test_oauth_clients_register_key_limits.py).
        "allowed_scopes": ["openid", "render:quote"],
        "is_confidential": True,
    }
    response = await oauth_register_client.post(
        REGISTER_URL,
        json=payload,
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert response.status_code == 201
    assert response.json()["redirect_uris"] == []


@pytest.mark.asyncio
async def test_internal_lookup_by_name(oauth_register_client: AsyncClient):
    name = "register-lookup-by-name"
    created = await oauth_register_client.post(
        REGISTER_URL,
        json=_client_payload(name),
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert created.status_code == 201

    lookup = await oauth_register_client.get(
        f"{LOOKUP_URL}/{name}",
        headers={"X-Internal-API-Key": INTERNAL_KEY},
    )
    assert lookup.status_code == 200
    assert lookup.json()["client_id"] == created.json()["client_id"]
    assert lookup.json()["client_secret"] is None


@pytest.mark.asyncio
async def test_register_returns_503_without_admin_user():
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

    from app.database import get_db as database_get_db

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[database_get_db] = override_get_db
    app.dependency_overrides[get_redis] = lambda: AsyncMock()
    settings.INTERNAL_API_KEY = INTERNAL_KEY

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            REGISTER_URL,
            json=_client_payload("register-no-admin"),
            headers={"X-Internal-API-Key": INTERNAL_KEY},
        )
        assert response.status_code == 503

    app.dependency_overrides.clear()
    settings.INTERNAL_API_KEY = None
    await engine.dispose()
