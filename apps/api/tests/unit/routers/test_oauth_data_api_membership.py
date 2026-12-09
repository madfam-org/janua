"""Depot admission checks the live registration and membership on every request."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import get_db
from app.core.jwt_manager import jwt_manager
from app.core.redis_circuit_breaker import RedisUnavailableError
from app.models import Base, OAuthClient, Organization, OrganizationMember, User, UserStatus
from app.routers.v1.oauth_provider import router

PATH = "/api/v1/oauth/data-api/membership"
OTHER_ID = "91f83645-67ee-4c4c-85de-7b6c3ea48e70"


@pytest.fixture
async def member_store():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(
            Base.metadata.create_all,
            tables=[t.__table__ for t in (User, Organization, OrganizationMember, OAuthClient)],
        )
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            yield db
    finally:
        await engine.dispose()


@pytest.fixture
async def admission(member_store, monkeypatch):
    db = member_store
    person = User(id=uuid4(), email="fixture@example.test")
    org = Organization(id=uuid4(), name="Fixture", slug=str(uuid4()))
    client = OAuthClient(
        client_id=str(uuid4()),
        name="Fixture",
        created_by=person.id,
        client_secret_hash="unused",
        client_secret_prefix="test",
        organization_id=org.id,
        audience=f"urn:enclii:depot:{uuid4()}",
        allowed_scopes=["openid", "data-api"],
        grant_types=["authorization_code", "refresh_token"],
    )
    member = OrganizationMember(organization_id=org.id, user_id=person.id, status="active")
    db.add_all([person, org, client, member])
    await db.flush()
    redis = SimpleNamespace(strict_exists=AsyncMock(return_value=0))
    monkeypatch.setattr("app.core.redis.get_redis", AsyncMock(return_value=redis))
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield SimpleNamespace(
            db=db, person=person, org=org, client=client, member=member, redis=redis, http=http
        )


def mint(f, **changes):
    claims = {
        "aud": f.client.audience,
        "client_id": f.client.client_id,
        "tenant_id": str(f.org.id),
        "scope": "openid data-api",
        "role": "authenticated",
        **changes,
    }
    return jwt_manager.create_access_token(
        str(f.person.id), f.person.email, additional_claims=claims
    )[0]


async def check(f, token, status):
    response = await f.http.get(PATH, headers={"Authorization": "Bearer " + token})
    assert response.headers["Cache-Control"] == "no-store"
    assert response.status_code == status
    return response.json()


async def test_membership_and_revocation_on_same_token(admission):
    f = admission
    token = mint(f)
    assert await check(f, token, 200) == {
        "active": True,
        "sub": str(f.person.id),
        "tenant_id": str(f.org.id),
        "client_id": f.client.client_id,
        "aud": f.client.audience,
    }
    for state in ("inactive", "pending", "removed"):
        f.member.status = state
        await f.db.flush()
        await check(f, token, 403)
    f.member.status = "active"
    await f.db.flush()
    await check(f, token, 200)
    f.redis.strict_exists.return_value = 1
    await check(f, token, 401)
    f.redis.strict_exists.side_effect = RedisUnavailableError("fixture outage")
    await check(f, token, 503)


@pytest.mark.parametrize(
    ("target", "field", "value"),
    [
        ("client", "is_active", False),
        ("client", "allowed_scopes", ["openid"]),
        ("client", "grant_types", ["client_credentials"]),
        ("client", "organization_id", None),
        ("client", "audience", "urn:enclii:depot:" + OTHER_ID),
        ("person", "is_active", False),
        ("person", "is_service_account", True),
        ("person", "status", UserStatus.SUSPENDED),
    ],
)
async def test_authority_changes_take_effect_without_remint(admission, target, field, value):
    f = admission
    token = mint(f)
    assert (await check(f, token, 200))["active"]
    setattr(getattr(f, target), field, value)
    await f.db.flush()
    await check(f, token, 403)


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"aud": "janua-api"}, 401),
        ({"aud": ["urn:enclii:depot:" + OTHER_ID]}, 401),
        ({"aud": "urn:enclii:depot:" + OTHER_ID}, 403),
        ({"tenant_id": OTHER_ID}, 403),
        ({"client_id": "unregistered"}, 403),
        ({"sub": OTHER_ID}, 403),
        ({"token_use": "client_credentials"}, 401),
        ({"is_service_account": True}, 401),
        ({"role": "other"}, 401),
        ({"scope": "openid data-api:read"}, 401),
        ({"jti": None}, 401),
        ({"type": "refresh"}, 401),
        ({"exp": 1}, 401),
    ],
)
async def test_signed_claims_do_not_replace_the_grant(admission, changes, status):
    await check(admission, mint(admission, **changes), status)


async def test_only_header_bearer_and_no_query(admission):
    f = admission
    token = mint(f)
    response = await f.http.get(PATH, cookies={"janua_session": token})
    assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
    await check(f, "invalid-token", 401)
    response = await f.http.get(
        PATH, params={"sub": OTHER_ID}, headers={"Authorization": "Bearer " + token}
    )
    assert response.status_code == 400 and response.headers["cache-control"] == "no-store"
