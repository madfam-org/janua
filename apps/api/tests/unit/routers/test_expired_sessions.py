"""An expired session is not a current one.

Rows of `sessions` are never deleted, and an expired row keeps `revoked = False`
(the session limit counts live rows only). So whatever asks for a person's
current sessions checks the expiry too:

- the administrator's list of people counts live sessions;
- the session alerts speak of the sessions the sessions list shows;
- the paths that end every session (password change and reset, "sign out
  everywhere", the devices page) end the live ones and any that expired within
  one access-token lifetime, and leave the rest of the account's history alone.

These run the real route functions against a real (SQLite) `sessions` table and
a fakeredis-backed `ResilientRedisClient`.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import fakeredis
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from app.core.redis_circuit_breaker import ResilientRedisClient
from app.models import Base, User, UserStatus
from app.routers.v1 import admin, devices, sessions
from app.services import token_revocation
from app.services.auth_service import AuthService

pytestmark = pytest.mark.asyncio

ACCESS_TOKEN_LIFE = timedelta(seconds=token_revocation.access_token_ttl())
MINUTE = timedelta(minutes=1)


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture(autouse=True)
def redis():
    client = ResilientRedisClient(
        fakeredis.aioredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    )
    get_redis = AsyncMock(return_value=client)
    with (
        patch("app.services.auth_service.get_redis", get_redis),
        patch("app.core.redis.get_redis", get_redis),
    ):
        yield client


@pytest_asyncio.fixture
async def person(db) -> User:
    user = User(
        id=uuid.uuid4(),
        email="person@example.com",
        email_verified=True,
        status=UserStatus.ACTIVE,
        is_active=True,
        is_admin=True,
        created_at=datetime.utcnow(),
    )
    db.add(user)
    await db.commit()
    return user


class History:
    """A live session, one that has just expired, and two that expired long ago."""

    def __init__(self, live, just_over, long_over, access):
        self.live, self.just_over, self.long_over, self.access = live, just_over, long_over, access


@pytest_asyncio.fixture
async def history(db, person) -> History:
    rows, access = [], {}
    now = datetime.utcnow()
    for number, over_since in enumerate(
        (None, MINUTE, ACCESS_TOKEN_LIFE + MINUTE, timedelta(days=90)), start=1
    ):
        token, _, row = await AuthService.create_session(
            db, person, ip_address=f"192.0.2.{number}", user_agent=f"curl/{number}"
        )
        if over_since is not None:
            row.expires_at = now - over_since
            row.created_at = row.expires_at - timedelta(days=7)
        rows.append(row)
        access[row.id] = token
    await db.commit()
    return History(rows[0], rows[1], rows[2:], access)


def _request() -> Request:
    return Request({"type": "http", "method": "DELETE", "path": "/", "headers": []})


async def _ended(db, row) -> bool:
    await db.refresh(row)
    return row.revoked_at is not None


async def _assert_only_the_history_is_left(db, history: History) -> None:
    """The live and the just-expired session are ended; the older rows are untouched."""
    assert await _ended(db, history.live)
    assert await _ended(db, history.just_over)
    for row in history.long_over:
        assert not await _ended(db, row)
        assert row.revoked is False and row.revoked_reason is None


class TestWhatCountsAsCurrent:
    async def test_the_administrators_list_counts_live_sessions(self, db, person, history):
        people = await admin.list_all_users(
            page=1,
            per_page=20,
            search=None,
            status=None,
            mfa_enabled=None,
            is_admin=None,
            current_user=person,
            db=db,
        )
        assert [entry.sessions_count for entry in people] == [1]

    async def test_the_alerts_speak_of_live_sessions(self, db, person, history):
        answer = await sessions.get_security_alerts(current_user=person, db=db)
        # One live session from one address, signed in today: neither "multiple
        # locations" nor "older than 30 days" applies. Its user agent still does.
        assert [alert["type"] for alert in answer["alerts"]] == ["suspicious_user_agent"]
        assert answer["alerts"][0]["session_ids"] == [str(history.live.id)]


class TestEndingEverySession:
    async def test_password_change_and_reset(self, db, person, history):
        assert await AuthService.invalidate_user_sessions(db, person.id) == 2
        await _assert_only_the_history_is_left(db, history)

    async def test_sign_out_everywhere(self, db, person, history):
        answer = await sessions.revoke_all_sessions(request=_request(), current_user=person, db=db)
        assert answer["revoked_count"] == 2
        await _assert_only_the_history_is_left(db, history)

    async def test_the_devices_page(self, db, person, history):
        await devices.revoke_all_sessions(
            request=_request(), keep_current=False, current_user=person, db=db
        )
        await _assert_only_the_history_is_left(db, history)

    async def test_the_access_token_of_a_session_that_just_expired_is_refused(
        self, db, person, history
    ):
        """Why an expired row is still ended for a while, whatever the lifetimes are."""
        token = history.access[history.just_over.id]
        assert await AuthService.verify_token(token) is not None
        await AuthService.invalidate_user_sessions(db, person.id)
        assert await AuthService.verify_token(token) is None

    async def test_the_session_that_asked_is_still_kept(self, db, person, history):
        ended = await AuthService.invalidate_user_sessions(
            db, person.id, exclude_session_id=history.live.id
        )
        assert ended == 1
        assert not await _ended(db, history.live)
        assert await _ended(db, history.just_over)
