"""An administrator reads one person, and pages through everyone.

The dashboard read a person through `GET /users/{id}`, which answers 404 for
anyone who is not active and carries neither the MFA nor the administrator
flag. Exercised against the real app and models on SQLite.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import Base, User, UserStatus

pytestmark = pytest.mark.asyncio

JOINED = datetime(2026, 1, 1)


def _person(name: str, **fields) -> User:
    return User(
        id=uuid.uuid4(),
        **{
            "email": f"{name}@janua.test",
            "email_verified": True,
            "status": UserStatus.ACTIVE,
            "is_active": True,
            "created_at": JOINED,
            **fields,
        },
    )


@pytest_asyncio.fixture
async def env():
    from app.database import get_db
    from app.dependencies import get_current_user
    from app.main import app

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    admin = _person("admin", is_admin=True, mfa_enabled=True)
    member = _person("member")
    suspended = _person("suspended", status=UserStatus.SUSPENDED, phone_number="+10000000000")
    locked = _person("locked", locked_until=datetime.utcnow() + timedelta(minutes=10))
    async with factory() as session:
        session.add_all([admin, member, suspended, locked])
        await session.commit()

    async def override_get_db():
        async with factory() as session:
            yield session

    caller = {"user": admin}
    saved = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: caller["user"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield SimpleNamespace(
            http=http,
            factory=factory,
            caller=caller,
            admin=admin,
            member=member,
            suspended=suspended,
            locked=locked,
        )

    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved)
    await engine.dispose()


async def _read(env, user: User):
    return await env.http.get(f"/api/v1/admin/users/{user.id}")


async def test_the_answer_carries_the_flags_the_screen_shows(env):
    answer = (await _read(env, env.admin)).json()

    assert answer["is_admin"] is True
    assert answer["mfa_enabled"] is True
    assert answer["is_locked"] is False and answer["locked_until"] is None
    assert answer["sessions_count"] == 0 and answer["organizations_count"] == 0


async def test_a_suspended_person_can_be_read_and_reactivated(env):
    response = await _read(env, env.suspended)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "suspended"
    assert response.json()["phone_number"] == "+10000000000"

    reactivated = await env.http.post(f"/api/v1/users/{env.suspended.id}/reactivate")
    assert reactivated.status_code == 200, reactivated.text
    assert (await _read(env, env.suspended)).json()["status"] == "active"


async def test_a_locked_account_says_so_until_it_is_unlocked(env):
    answer = (await _read(env, env.locked)).json()
    assert answer["is_locked"] is True and answer["locked_until"]

    unlocked = await env.http.post(f"/api/v1/admin/users/{env.locked.id}/unlock")
    assert unlocked.status_code == 200, unlocked.text
    assert (await _read(env, env.locked)).json()["is_locked"] is False


async def test_only_an_administrator_may_read_a_person_here(env):
    env.caller["user"] = env.member
    assert (await _read(env, env.suspended)).status_code == 403
    assert (await _read(env, env.member)).status_code == 403


@pytest.mark.parametrize(
    "user_id, status", [("not-an-id", 400), ("00000000-0000-4000-8000-000000000404", 404)]
)
async def test_an_unknown_person(env, user_id, status):
    assert (await env.http.get(f"/api/v1/admin/users/{user_id}")).status_code == status


async def test_the_pages_hold_everyone_once_newest_first(env):
    """Everyone else joined at the same moment, so only the id can order them."""
    newest = _person("newest", created_at=JOINED + timedelta(days=1))
    async with env.factory() as session:
        session.add(newest)
        await session.commit()

    ids = []
    for page in (1, 2, 3):
        answer = await env.http.get("/api/v1/admin/users", params={"page": page, "per_page": 2})
        ids += [person["id"] for person in answer.json()]

    others = sorted(str(p.id) for p in (env.admin, env.member, env.suspended, env.locked))
    assert ids == [str(newest.id), *others]
