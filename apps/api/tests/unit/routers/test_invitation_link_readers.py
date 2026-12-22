"""Who receives an invitation's acceptance link from the read endpoints.

`GET /v1/invitations/` and `GET /v1/invitations/{id}` answer every active
member of the invitation's organization. The acceptance link is what an
invitation is redeemed with, so it is returned to the people who can issue
one, the organization's owner and its active admins. Any other member reads
the same invitation with an empty `invite_url`.

Real model instances and a real session, as in
`test_invitations_schema_drift.py`: the readers differ only by their rows.
"""

import inspect
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import Base, Invitation, Organization, OrganizationMember, User
from app.models.invitation import InvitationStatus
from app.routers.v1 import invitations as invitations_router

pytestmark = pytest.mark.asyncio

_TABLES = ["users", "organizations", "organization_members", "invitations", "audit_logs"]


@pytest_asyncio.fixture
async def db():
    """An isolated in-memory database per test."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    tables = [Base.metadata.tables[name] for name in _TABLES]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=tables)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session

    await engine.dispose()


async def _person(db, name):
    """A user row, and the principal the routers receive for it."""
    user = User(id=uuid.uuid4(), email=f"{name}@example.test")
    db.add(user)
    await db.commit()
    return SimpleNamespace(id=user.id, tenant_id=None)


async def _organization(db, name, owner=None):
    org = Organization(id=uuid.uuid4(), name=name, slug=name, owner_id=owner.id if owner else None)
    db.add(org)
    await db.commit()
    return org


async def _join(db, org, person, role, status="active"):
    db.add(
        OrganizationMember(
            id=uuid.uuid4(),
            organization_id=org.id,
            user_id=person.id,
            role=role,
            status=status,
        )
    )
    await db.commit()


async def _invite(db, org, creator, email="invitee@example.test"):
    invitation = Invitation(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=email,
        role="admin",
        status=InvitationStatus.PENDING.value,
        token=f"tok-{uuid.uuid4().hex}",
        expires_at=datetime.utcnow() + timedelta(days=7),
        created_by=creator.id,
        created_at=datetime.utcnow(),
        message="join us",
        email_sent=True,
    )
    db.add(invitation)
    await db.commit()
    return invitation


async def _list(db, person, **filters):
    return await invitations_router.list_invitations(
        current_user=person, db=db, skip=0, limit=100, **filters
    )


async def _read(db, person, invitation):
    return await invitations_router.get_invitation(
        invitation_id=str(invitation.id), current_user=person, db=db
    )


@pytest.mark.parametrize("role", ["admin", "owner"])
async def test_an_administrator_reads_the_link(db, role):
    org = await _organization(db, "acme")
    administrator = await _person(db, "administrator")
    await _join(db, org, administrator, role)
    invitation = await _invite(db, org, administrator)

    listed = await _list(db, administrator)
    assert [i.invite_url for i in listed.invitations] == [
        invitation.generate_invite_url(invitations_router._invite_base_url())
    ]
    assert invitation.token in (await _read(db, administrator, invitation)).invite_url


async def test_the_owner_reads_the_link_without_a_membership_row(db):
    owner = await _person(db, "owner")
    org = await _organization(db, "acme", owner=owner)
    invitation = await _invite(db, org, owner)

    listed = await _list(db, owner)
    assert invitation.token in listed.invitations[0].invite_url
    assert invitation.token in (await _read(db, owner, invitation)).invite_url


@pytest.mark.parametrize("role", ["member", "viewer"])
async def test_another_member_reads_the_invitation_without_its_link(db, role):
    org = await _organization(db, "acme")
    administrator = await _person(db, "administrator")
    reader = await _person(db, "reader")
    await _join(db, org, administrator, "admin")
    await _join(db, org, reader, role)
    invitation = await _invite(db, org, administrator)

    listed = await _list(db, reader)
    # The invitation itself is still theirs to read.
    assert listed.total == 1
    assert listed.pending_count == 1
    entry = listed.invitations[0]
    assert (entry.id, entry.email, entry.role) == (str(invitation.id), invitation.email, "admin")
    assert entry.invite_url == ""
    assert invitation.token not in listed.model_dump_json()

    alone = await _read(db, reader, invitation)
    assert alone.id == str(invitation.id)
    assert alone.invite_url == ""
    assert invitation.token not in alone.model_dump_json()


async def test_the_link_follows_each_organization(db):
    """One reader, two organizations: the link comes from the one they administer."""
    reader = await _person(db, "reader")
    other = await _person(db, "other")
    theirs = await _organization(db, "acme")
    elsewhere = await _organization(db, "globex")
    await _join(db, theirs, reader, "admin")
    await _join(db, elsewhere, reader, "member")
    await _join(db, elsewhere, other, "admin")
    own = await _invite(db, theirs, reader, email="a@example.test")
    foreign = await _invite(db, elsewhere, other, email="b@example.test")

    by_id = {i.id: i for i in (await _list(db, reader)).invitations}
    assert set(by_id) == {str(own.id), str(foreign.id)}
    assert own.token in by_id[str(own.id)].invite_url
    assert by_id[str(foreign.id)].invite_url == ""

    narrowed = await _list(db, reader, organization_id=str(elsewhere.id))
    assert [i.invite_url for i in narrowed.invitations] == [""]
    assert (await _read(db, reader, foreign)).invite_url == ""
    assert own.token in (await _read(db, reader, own)).invite_url


async def test_an_administrator_who_is_no_longer_active_reads_nothing(db):
    org = await _organization(db, "acme")
    administrator = await _person(db, "administrator")
    former = await _person(db, "former")
    await _join(db, org, administrator, "admin")
    await _join(db, org, former, "admin", status="removed")
    invitation = await _invite(db, org, administrator)

    assert (await _list(db, former)).total == 0
    with pytest.raises(Exception) as refused:
        await _read(db, former, invitation)
    assert getattr(refused.value, "status_code", None) == 404


async def test_every_caller_of_the_builder_states_its_readers_standing():
    """`with_link` is keyword-only and has no default, so no call can omit it."""
    parameter = inspect.signature(invitations_router._to_response).parameters["with_link"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is inspect.Parameter.empty
