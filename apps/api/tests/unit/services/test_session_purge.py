"""The purge of ended sessions: off by default, never a live one, reuse detection intact.

Real SQLite rows; the reuse tests run POST /api/v1/auth/refresh with the
fixture of test_revocation_routes.py.
"""

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy.pool import NullPool

from app.core.jwt_manager import jwt_manager
from app.models import Base, User, UserStatus
from app.models import Session as UserSession
from app.services import session_purge
from app.services.refresh_grace import grace_key
from app.services.session_purge import PurgeRefused, purge_ended_sessions
from tests.unit.routers import test_revocation_routes as revocation

env = revocation.env
_refresh, _row, _sign_in = revocation._refresh, revocation._row, revocation._sign_in

#: name -> (days since sign-in, days until expiry, days since revocation or None, removable)
ROWS = {
    "live": (1, 6, None, False),
    "live, signed in long ago": (400, 6, None, False),
    "expired yesterday": (8, -1, None, False),
    "expired just inside the term": (96, -89, None, False),
    "revoked long ago, token not yet expired": (200, 1, 199, False),
    "expired long ago, revoked yesterday": (200, -193, 1, False),
    "expired long ago": (98, -91, None, True),
    "revoked and expired long ago": (200, -193, 199, True),
}
REMOVABLE = {name for name, row in ROWS.items() if row[3]}


@pytest.fixture(autouse=True)
def default_settings(monkeypatch):
    monkeypatch.delenv("SESSION_PURGE_ENABLED", raising=False)
    monkeypatch.delenv("SESSION_PURGE_AFTER_DAYS", raising=False)


def _sessions(user_id):
    now = datetime.utcnow()
    for name, (age, left, revoked, _) in ROWS.items():
        yield UserSession(
            id=uuid.uuid4(),
            user_id=user_id,
            token=f"token {name}",
            device_name=name,
            created_at=now - timedelta(days=age),
            expires_at=now + timedelta(days=left),
            revoked=revoked is not None,
            is_active=revoked is None,
            revoked_at=None if revoked is None else now - timedelta(days=revoked),
        )


async def _fill(env):
    async with env.factory() as db:
        db.add_all(_sessions(env.alice.id))
        await db.commit()


async def _names(env):
    async with env.factory() as db:
        return set((await db.execute(select(UserSession.device_name))).scalars())


async def _purge(env, **kwargs):
    async with env.factory() as db:
        return await purge_ended_sessions(db, **kwargs)


@pytest.mark.parametrize("value", [None, "", "false", "0", "yes please"])
async def test_switched_off_nothing_is_deleted(env, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("SESSION_PURGE_ENABLED", value)
    await _fill(env)

    with pytest.raises(PurgeRefused, match="switched off"):
        await _purge(env, apply=True)

    assert await _names(env) == set(ROWS)


@pytest.mark.parametrize("enabled", ["false", "true"])
async def test_the_dry_run_counts_and_deletes_nothing(env, monkeypatch, enabled):
    monkeypatch.setenv("SESSION_PURGE_ENABLED", enabled)
    await _fill(env)

    assert await _purge(env) == len(REMOVABLE)

    assert await _names(env) == set(ROWS)


async def test_only_sessions_that_ended_before_the_term_are_removed(env, monkeypatch):
    monkeypatch.setenv("SESSION_PURGE_ENABLED", "true")
    await _fill(env)

    assert await _purge(env, apply=True) == len(REMOVABLE)

    assert await _names(env) == set(ROWS) - REMOVABLE
    assert await _purge(env, apply=True) == 0


async def test_the_term_is_a_setting(env, monkeypatch):
    monkeypatch.setenv("SESSION_PURGE_AFTER_DAYS", "365")
    await _fill(env)

    assert await _purge(env) == 0


@pytest.mark.parametrize("term", ["6", "0", "-90", "ninety", "", "9" * 30])
async def test_an_unsafe_or_unreadable_term_deletes_nothing(env, monkeypatch, term):
    """A refresh token lives 7 days by default; 6 is shorter than that."""
    monkeypatch.setenv("SESSION_PURGE_ENABLED", "true")
    monkeypatch.setenv("SESSION_PURGE_AFTER_DAYS", term)
    await _fill(env)

    with pytest.raises(PurgeRefused, match="SESSION_PURGE_AFTER_DAYS"):
        await _purge(env, apply=True)

    assert await _names(env) == set(ROWS)


async def _forget_rotation(env, token):
    """Lose what Redis holds about a rotated-away token: only the row is left."""
    jti = jwt_manager.get_unverified_claims(token)["jti"]
    await env.redis.strict_delete(grace_key(jti), f"blacklist:{jti}")


async def test_a_reused_refresh_token_still_ends_its_session_after_a_purge(env, monkeypatch):
    monkeypatch.setenv("SESSION_PURGE_ENABLED", "true")
    await _fill(env)
    _, stolen, session_id = await _sign_in(env, env.alice)
    current = (await _refresh(env, stolen)).json()["refresh_token"]
    await _forget_rotation(env, stolen)

    assert await _purge(env, apply=True) == len(REMOVABLE)

    assert (await _refresh(env, stolen)).status_code == 401
    row = await _row(env, session_id)
    assert row.revoked and row.revoked_reason == "family_revoked_security"
    assert (await _refresh(env, current)).status_code == 401


async def test_a_session_revoked_only_in_its_row_stays_refused(env, monkeypatch):
    """Bulk revocations write no Redis key, so the row must outlive the token."""
    monkeypatch.setenv("SESSION_PURGE_ENABLED", "true")
    _, refresh, session_id = await _sign_in(env, env.alice)
    async with env.factory() as db:
        await db.execute(
            update(UserSession).where(UserSession.id == session_id).values(revoked=True)
        )
        await db.commit()

    assert await _purge(env, apply=True) == 0

    assert (await _row(env, session_id)).revoked is True
    assert (await _refresh(env, refresh)).status_code == 401


async def test_a_live_session_keeps_refreshing_after_a_purge(env, monkeypatch):
    monkeypatch.setenv("SESSION_PURGE_ENABLED", "true")
    await _fill(env)
    _, refresh, _ = await _sign_in(env, env.alice)

    await _purge(env, apply=True)

    assert (await _refresh(env, refresh)).status_code == 200


def test_the_command_counts_by_default_and_deletes_only_when_switched_on(
    tmp_path, monkeypatch, capsys
):
    path = tmp_path / "purge.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    user_id = uuid.uuid4()
    with OrmSession(engine) as db:
        db.add(User(id=user_id, email="purge@janua.test", status=UserStatus.ACTIVE, is_active=True))
        db.flush()
        db.add_all(_sessions(user_id))
        db.commit()

    def left():
        with engine.connect() as conn:
            return conn.scalar(select(func.count()).select_from(UserSession))

    # NullPool: an idle aiosqlite connection keeps a thread alive.
    async_engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
    monkeypatch.setattr(
        "app.database.AsyncSessionLocal", async_sessionmaker(async_engine, class_=AsyncSession)
    )

    assert session_purge.main([]) == 0
    assert f"dry run, would delete: {len(REMOVABLE)} " in capsys.readouterr().out
    assert session_purge.main(["--apply"]) == 2
    assert "nothing deleted" in capsys.readouterr().err
    assert left() == len(ROWS)

    monkeypatch.setenv("SESSION_PURGE_ENABLED", "true")
    assert session_purge.main(["--apply"]) == 0
    assert f"deleted: {len(REMOVABLE)} " in capsys.readouterr().out
    assert left() == len(ROWS) - len(REMOVABLE)
    engine.dispose()
