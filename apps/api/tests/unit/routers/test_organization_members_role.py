"""An organization's owner and admins can change a member's role.

`PATCH /api/v1/organizations/{id}/members/{user_id}/role` went through two
services written for a synchronous session and raised on the async one the app
uses, and the SDKs and the dashboard call it as `PUT` with `role`, which no
route answered. These tests run the route on a real async session.
"""

from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.dependencies import get_current_user, get_db
from app.models import AuditLog, Base, Organization, OrganizationMember, Role, User
from app.routers.v1.organization_members import router


@pytest.fixture
async def sessions():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(
            Base.metadata.create_all,
            tables=[t.__table__ for t in (User, Organization, OrganizationMember, Role, AuditLog)],
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


PEOPLE = {
    "owner": ("owner", "active"),
    "second_owner": ("owner", "active"),
    "admin": ("admin", "active"),
    "second_admin": ("admin", "active"),
    "member": ("member", "active"),
    "viewer": ("viewer", "active"),
    "legacy": ("product:text-from-an-older-release", "active"),
    "suspended": ("member", "suspended"),
    "suspended_admin": ("admin", "suspended"),
}


@pytest.fixture
async def org(sessions):
    people = {
        name: User(id=uuid4(), email=f"{uuid4()}@example.test")
        for name in (*PEOPLE, "outsider", "platform_admin")
    }
    people["platform_admin"].is_admin = True
    organization = Organization(
        id=uuid4(), name="Fixture", slug=str(uuid4()), owner_id=people["owner"].id
    )
    other = Organization(
        id=uuid4(), name="Other", slug=str(uuid4()), owner_id=people["outsider"].id
    )
    async with sessions() as db:
        db.add_all([*people.values(), organization, other])
        db.add_all(
            OrganizationMember(
                organization_id=organization.id, user_id=people[name].id, role=role, status=status
            )
            for name, (role, status) in PEOPLE.items()
        )
        db.add_all(
            [
                OrganizationMember(
                    organization_id=other.id, user_id=people["outsider"].id, role="owner"
                ),
                Role(id=uuid4(), organization_id=organization.id, name="billing", permissions=[]),
                Role(id=uuid4(), organization_id=other.id, name="elsewhere", permissions=[]),
            ]
        )
        await db.commit()
    return SimpleNamespace(sessions=sessions, id=organization.id, other=other.id, **people)


async def change(org, actor, target, body, method="PUT", organization_id=None):
    """Ask on a session of its own, so only what the route committed is seen after."""
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")

    async def session():
        async with org.sessions() as db:
            yield db

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = lambda: actor
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        return await http.request(
            method,
            f"/api/v1/organizations/{organization_id or org.id}/members/{target.id}/role",
            json=body if isinstance(body, dict) else {"role": body},
        )


async def role_of(org, person):
    async with org.sessions() as db:
        return (
            await db.execute(
                select(OrganizationMember.role).where(
                    OrganizationMember.organization_id == org.id,
                    OrganizationMember.user_id == person.id,
                )
            )
        ).scalar_one()


async def audit(org):
    async with org.sessions() as db:
        return (await db.execute(select(AuditLog))).scalars().all()


@pytest.mark.parametrize(
    "method, field",
    [("PUT", "role"), ("PATCH", "new_role"), ("PUT", "new_role"), ("PATCH", "role")],
)
async def test_the_owner_makes_a_member_an_admin(org, method, field):
    response = await change(org, org.owner, org.member, {field: "admin"}, method)

    assert response.status_code == 200
    assert response.json()["user_id"] == str(org.member.id)
    assert response.json()["role"] == "admin"
    assert await role_of(org, org.member) == "admin"


async def test_the_change_is_in_the_audit_log(org):
    await change(org, org.owner, org.member, "admin")

    [entry] = await audit(org)
    assert (entry.action, entry.resource_type) == ("member.role_change", "organization_member")
    assert entry.user_id == org.owner.id
    assert entry.details == {
        "organization_id": str(org.id),
        "target_user_id": str(org.member.id),
        "old_role": "member",
        "new_role": "admin",
    }


async def test_a_text_from_an_older_release_can_be_replaced(org):
    assert (await change(org, org.owner, org.legacy, "admin")).status_code == 200
    assert await role_of(org, org.legacy) == "admin"


async def test_an_admin_changes_roles_up_to_their_own(org):
    assert (await change(org, org.admin, org.viewer, "admin")).status_code == 200
    assert (await change(org, org.admin, org.second_admin, "member")).status_code == 200
    assert (await change(org, org.admin, org.member, "owner")).status_code == 403
    assert (await change(org, org.admin, org.admin, "owner")).status_code == 403

    assert await role_of(org, org.viewer) == "admin"
    assert await role_of(org, org.second_admin) == "member"
    assert await role_of(org, org.member) == "member"
    assert await role_of(org, org.admin) == "admin"


async def test_an_admin_cannot_change_an_owner(org):
    response = await change(org, org.admin, org.second_owner, "member")

    assert response.status_code == 403
    assert await role_of(org, org.second_owner) == "owner"
    assert await audit(org) == []


async def test_the_organizations_owner_keeps_their_role(org):
    for actor in (org.owner, org.second_owner):
        response = await change(org, actor, org.owner, "member")
        assert response.status_code == 400
        assert response.json()["detail"] == "Cannot change owner's role"
    assert await role_of(org, org.owner) == "owner"


async def test_an_owner_can_step_another_owner_down(org):
    assert (await change(org, org.owner, org.second_owner, "admin")).status_code == 200
    assert await role_of(org, org.second_owner) == "admin"


async def test_an_organization_without_a_registered_owner_keeps_its_last_one(org):
    async with org.sessions() as db:
        await db.execute(update(Organization).values(owner_id=None))
        await db.commit()

    assert (await change(org, org.owner, org.second_owner, "member")).status_code == 200
    response = await change(org, org.owner, org.owner, "member")

    assert response.status_code == 400
    assert response.json()["detail"] == "Cannot demote the last owner"
    assert await role_of(org, org.owner) == "owner"


@pytest.mark.parametrize(
    "who", ["member", "viewer", "legacy", "suspended_admin", "outsider", "platform_admin"]
)
async def test_nobody_else_changes_a_role(org, who):
    actor = getattr(org, who)
    here = await change(org, actor, org.member, "admin")
    unknown = await change(org, actor, org.member, "admin", organization_id=uuid4())

    assert here.status_code == unknown.status_code == 403
    assert here.json() == unknown.json()
    assert await role_of(org, org.member) == "member"
    assert await audit(org) == []


async def test_an_admin_of_one_organization_does_not_reach_another(org):
    response = await change(org, org.admin, org.outsider, "member", organization_id=org.other)
    assert response.status_code == 403


async def test_only_an_active_member_of_this_organization_has_a_role_to_change(org):
    for target in (org.suspended, org.outsider):
        response = await change(org, org.owner, target, "admin")
        assert response.status_code == 404
    assert await role_of(org, org.suspended) == "member"


@pytest.mark.parametrize(
    "role", ["product:admin", "Admin", "elsewhere", "", "admi%", "super_admin"]
)
async def test_a_role_that_is_not_this_organizations_is_refused(org, role):
    assert (await change(org, org.owner, org.member, role)).status_code == 400
    assert await role_of(org, org.member) == "member"


async def test_a_role_the_organization_created_can_be_given(org):
    assert (await change(org, org.admin, org.member, "billing")).status_code == 200
    assert await role_of(org, org.member) == "billing"


async def test_the_same_role_again_changes_and_records_nothing(org):
    assert (await change(org, org.owner, org.member, "member")).status_code == 200
    assert await audit(org) == []


async def test_a_request_without_a_role_is_refused(org):
    assert (await change(org, org.owner, org.member, {})).status_code == 422
