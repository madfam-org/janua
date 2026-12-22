"""The organization member list answers, and answers only its readers.

`GET /api/v1/organizations/{id}/members` went through two services written for
a synchronous session and raised on the async one the app uses, so it answered
500 to every caller. These tests run the route on a real async session, which
is what the earlier mocks of `db.query` could not show.
"""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.dependencies import get_current_user, get_db, get_redis
from app.models import Base, Organization, OrganizationMember, User
from app.routers.v1.organization_members import router


@pytest.fixture
async def store():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(
            Base.metadata.create_all,
            tables=[t.__table__ for t in (User, Organization, OrganizationMember)],
        )
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            yield db
    finally:
        await engine.dispose()


def person(**changes) -> User:
    return User(id=uuid4(), email=f"{uuid4()}@example.test", **changes)


@pytest.fixture
async def org(store):
    """An organization with one membership in each state a list can show."""
    owner, admin, member, viewer, suspended, removed, technical, outsider, platform_admin = (
        person(),
        person(),
        person(),
        person(),
        person(),
        person(),
        person(is_service_account=True),
        person(),
        person(is_admin=True),
    )
    organization = Organization(id=uuid4(), name="Fixture", slug=str(uuid4()), owner_id=owner.id)
    other = Organization(id=uuid4(), name="Other", slug=str(uuid4()), owner_id=outsider.id)

    def membership(user, role, status, day, organization_id=organization.id):
        return OrganizationMember(
            organization_id=organization_id,
            user_id=user.id,
            role=role,
            status=status,
            joined_at=datetime(2026, 9, day, 12, 0, 0),
        )

    store.add_all(
        [owner, admin, member, viewer, suspended, removed, technical, outsider, platform_admin]
    )
    store.add_all([organization, other])
    store.add_all(
        [
            membership(admin, "admin", "active", 2),
            membership(member, "member", "active", 3),
            membership(viewer, "viewer", "active", 4),
            membership(suspended, "member", "suspended", 5),
            membership(removed, "member", "removed", 6),
            membership(technical, "member", "active", 7),
            membership(outsider, "admin", "active", 1, organization_id=other.id),
        ]
    )
    await store.flush()
    return SimpleNamespace(
        db=store,
        id=organization.id,
        owner=owner,
        admin=admin,
        member=member,
        viewer=viewer,
        suspended=suspended,
        removed=removed,
        technical=technical,
        outsider=outsider,
        platform_admin=platform_admin,
    )


async def read(org, reader, organization_id=None, **params):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: org.db
    app.dependency_overrides[get_current_user] = lambda: reader
    # The read no longer asks for the cache. An empty one is supplied anyway, so
    # that on the route as it was these tests reach the session and fail there,
    # not on a missing dependency.
    app.dependency_overrides[get_redis] = lambda: SimpleNamespace(
        get=AsyncMock(return_value=None), set=AsyncMock()
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        return await http.get(
            f"/api/v1/organizations/{organization_id or org.id}/members", params=params
        )


async def test_a_member_reads_the_active_memberships_oldest_first(org):
    response = await read(org, org.member)

    assert response.status_code == 200
    rows = response.json()
    assert [row["user_id"] for row in rows] == [
        str(org.admin.id),
        str(org.member.id),
        str(org.viewer.id),
        str(org.technical.id),
    ]
    assert {row["status"] for row in rows} == {"active"}
    assert [row["role"] for row in rows] == ["admin", "member", "viewer", "member"]


async def test_a_row_carries_the_membership_and_nothing_about_the_person(org):
    response = await read(org, org.member)

    first = response.json()[0]
    assert set(first) == {
        "id",
        "user_id",
        "organization_id",
        "role",
        "status",
        "joined_at",
        "metadata",
        "is_service_account",
    }
    assert first["organization_id"] == str(org.id)
    assert datetime.fromisoformat(first["joined_at"]) == datetime(2026, 9, 2, 12, 0, 0)
    assert first["metadata"] is None


async def test_a_technical_login_is_marked_from_its_identity(org):
    response = await read(org, org.member)

    marked = {row["user_id"]: row["is_service_account"] for row in response.json()}
    assert marked[str(org.technical.id)] is True
    assert marked[str(org.member.id)] is False


async def test_include_removed_adds_the_memberships_that_are_not_active(org):
    response = await read(org, org.member, include_removed="true")

    assert response.status_code == 200
    states = {row["user_id"]: row["status"] for row in response.json()}
    assert states[str(org.suspended.id)] == "suspended"
    assert states[str(org.removed.id)] == "removed"
    assert len(states) == 6


@pytest.mark.parametrize("reader", ["admin", "viewer"])
async def test_every_active_role_may_read(org, reader):
    response = await read(org, getattr(org, reader))

    assert response.status_code == 200


async def test_the_owner_reads_without_a_membership_row(org):
    response = await read(org, org.owner)

    assert response.status_code == 200
    assert str(org.owner.id) not in {row["user_id"] for row in response.json()}


async def test_a_platform_admin_reads(org):
    response = await read(org, org.platform_admin)

    assert response.status_code == 200
    assert len(response.json()) == 4


@pytest.mark.parametrize("reader", ["outsider", "suspended", "removed"])
async def test_someone_without_an_active_membership_is_refused(org, reader):
    response = await read(org, getattr(org, reader))

    assert response.status_code == 403
    assert response.json() == {"detail": "Permission denied: org:read"}


async def test_an_organization_that_does_not_exist_is_refused_the_same_way(org):
    response = await read(org, org.member, organization_id=uuid4())

    assert response.status_code == 403
    assert response.json() == {"detail": "Permission denied: org:read"}
