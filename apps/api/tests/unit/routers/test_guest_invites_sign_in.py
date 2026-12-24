"""Which sign-ins may manage an organization's guest invitations.

Selva's office manages them for its administrators, so
``/api/v1/organizations/{org_id}/guest-invites`` takes the sign-in Selva holds
for a person (audience ``selva-office``) besides Janua's own. These tests use
signed tokens end to end, with no dependency standing in for the caller:

1. A Selva sign-in counts for an active person, on the organization it was
   issued for, and never replaces the administrator check.
2. Janua's own sign-ins answer as before, and no other audience gets in.
3. A Selva sign-in opens nothing else in Janua.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.database_manager import get_db as get_db_manager
from app.core.jwt_manager import jwt_manager
from app.core.redis_circuit_breaker import RedisUnavailableError
from app.database import get_db
from app.dependencies import get_redis
from app.main import app
from app.models import Base, Organization, OrganizationMember, User, UserStatus
from app.routers.v1 import guest_invites
from app.routers.v1.guest import _mint_guest_jwt

SELVA = "selva-office"


def invites_url(org_id) -> str:
    return f"/api/v1/organizations/{org_id}/guest-invites"


def bearer(user, **claims) -> dict[str, str]:
    """A signed access token for ``user``, as the Authorization header."""
    token, _, _ = jwt_manager.create_access_token(str(user.id), user.email, claims)
    return {"Authorization": f"Bearer {token}"}


def selva_sign_in(user, org, **claims) -> dict[str, str]:
    return bearer(user, aud=SELVA, org_id=str(org.id), **claims)


@pytest_asyncio.fixture
async def world():
    """Two organizations administered by the same person, and other callers."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    def person(name, **values):
        return User(id=uuid.uuid4(), email=f"{name}-{uuid.uuid4().hex[:8]}@example.com", **values)

    first = Organization(id=uuid.uuid4(), name="First", slug=f"first-{uuid.uuid4().hex[:8]}")
    second = Organization(id=uuid.uuid4(), name="Second", slug=f"second-{uuid.uuid4().hex[:8]}")
    admin = person("admin")
    member = person("member")
    suspended = person("suspended", status=UserStatus.SUSPENDED)
    machine = person("machine", is_service_account=True)

    async with factory() as session:
        session.add_all([first, second, admin, member, suspended, machine])
        await session.flush()
        session.add_all(
            OrganizationMember(organization_id=org.id, user_id=user.id, role=role, status="active")
            for org, user, role in (
                (first, admin, "admin"),
                (second, admin, "admin"),
                (first, member, "member"),
                (first, suspended, "admin"),
                (first, machine, "admin"),
            )
        )
        await session.commit()

    async def override_get_db():
        async with factory() as session:
            yield session
            await session.commit()

    redis = AsyncMock()
    redis.get.return_value = None
    redis.strict_exists.return_value = 0

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_db_manager] = override_get_db
    # conftest swaps `get_redis` while the app is being imported, so name the very
    # functions the routes depend on: the revocation tests need this Redis read.
    for dependency in (get_redis, guest_invites.get_redis):
        app.dependency_overrides[dependency] = lambda: redis

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield SimpleNamespace(
            client=client,
            redis=redis,
            first=first,
            second=second,
            admin=admin,
            member=member,
            suspended=suspended,
            machine=machine,
        )

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_a_selva_sign_in_manages_its_organizations_invitations(world):
    headers = selva_sign_in(world.admin, world.first)

    created = await world.client.post(
        invites_url(world.first.id), json={"label": "Lobby"}, headers=headers
    )
    assert created.status_code == 201, created.text

    listed = await world.client.get(invites_url(world.first.id), headers=headers)
    assert [invite["label"] for invite in listed.json()["invites"]] == ["Lobby"]

    invite_url = f"{invites_url(world.first.id)}/{created.json()['id']}"
    revoked = await world.client.delete(invite_url, headers=headers)
    assert revoked.status_code == 204, revoked.text

    listed = await world.client.get(invites_url(world.first.id), headers=headers)
    assert [invite["revoked"] for invite in listed.json()["invites"]] == [True]


@pytest.mark.asyncio
async def test_a_janua_sign_in_still_manages_every_organization_it_administers(world):
    for org in (world.first, world.second):
        response = await world.client.get(invites_url(org.id), headers=bearer(world.admin))
        assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_a_selva_sign_in_counts_only_for_the_organization_it_was_issued_for(world):
    """The person administers both organizations; the sign-in names one."""
    headers = selva_sign_in(world.admin, world.first)
    assert (
        await world.client.get(invites_url(world.second.id), headers=headers)
    ).status_code == 404
    created = await world.client.post(
        invites_url(world.second.id), json={"label": "x"}, headers=headers
    )
    assert created.status_code == 404

    without_org = bearer(world.admin, aud=SELVA)
    response = await world.client.get(invites_url(world.first.id), headers=without_org)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_a_selva_sign_in_does_not_replace_the_administrator_check(world):
    headers = selva_sign_in(world.member, world.first)
    assert (await world.client.get(invites_url(world.first.id), headers=headers)).status_code == 404
    created = await world.client.post(
        invites_url(world.first.id), json={"label": "x"}, headers=headers
    )
    assert created.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("audience", ["karafiel-app", "janua-guest", "selva-office-x", ""])
async def test_no_other_audience_gets_in(world, audience):
    headers = bearer(world.admin, aud=audience, org_id=str(world.first.id))
    assert (await world.client.get(invites_url(world.first.id), headers=headers)).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "claims",
    [
        {"token_use": "client_credentials"},
        {"actor_type": "service_account"},
        {"is_service_account": True},
        {"sub": "service-account:jnc_check"},
    ],
)
async def test_a_machine_is_refused(world, claims):
    headers = selva_sign_in(world.admin, world.first, **claims)
    assert (await world.client.get(invites_url(world.first.id), headers=headers)).status_code == 403


@pytest.mark.asyncio
async def test_only_an_active_person_counts(world):
    unknown = SimpleNamespace(id=uuid.uuid4(), email="unknown@example.com")
    for user in (world.suspended, world.machine, unknown):
        headers = selva_sign_in(user, world.first)
        response = await world.client.get(invites_url(world.first.id), headers=headers)
        assert response.status_code == 401, user.email

    headers = selva_sign_in(world.admin, world.first, sub="not-an-id")
    assert (await world.client.get(invites_url(world.first.id), headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_a_guest_is_refused(world):
    token, _ = _mint_guest_jwt(str(uuid.uuid4()), "Ana", str(world.first.id), 1)
    headers = {"Authorization": f"Bearer {token}"}
    assert (await world.client.get(invites_url(world.first.id), headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_an_expired_or_forged_sign_in_is_refused(world):
    expired = selva_sign_in(world.admin, world.first, exp=datetime.now(UTC) - timedelta(minutes=5))
    genuine = selva_sign_in(world.admin, world.first)
    head, _, signature = genuine["Authorization"].rpartition(".")
    forged = {"Authorization": f"{head}.{signature[::-1]}"}
    refresh = selva_sign_in(world.admin, world.first, type="refresh")
    elsewhere = selva_sign_in(world.admin, world.first, iss="https://elsewhere.example")

    for headers in (expired, forged, refresh, elsewhere):
        response = await world.client.get(invites_url(world.first.id), headers=headers)
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_a_revoked_sign_in_is_refused_and_an_outage_fails_closed(world):
    headers = selva_sign_in(world.admin, world.first)

    world.redis.strict_exists.return_value = 1
    assert (await world.client.get(invites_url(world.first.id), headers=headers)).status_code == 401

    world.redis.strict_exists.side_effect = RedisUnavailableError("down")
    assert (await world.client.get(invites_url(world.first.id), headers=headers)).status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path", ["/api/v1/organizations/", "/api/v1/sessions/", "/api/v1/users/me"]
)
async def test_a_selva_sign_in_opens_nothing_else(world, path):
    headers = selva_sign_in(world.admin, world.first)
    assert (await world.client.get(path, headers=headers)).status_code == 401
    # The same person's own Janua sign-in is what those routes take.
    assert (await world.client.get(path, headers=bearer(world.admin))).status_code != 401


@pytest.mark.asyncio
async def test_no_sign_in_at_all_is_refused(world):
    assert (await world.client.get(invites_url(world.first.id))).status_code in (401, 403)
