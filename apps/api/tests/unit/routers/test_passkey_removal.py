"""Removing a passkey: the password confirms it, in the body.

The route took the password as a query parameter. An address is written to
access logs and browser history, and the TypeScript client sent the password
in the body, so every removal ended in a 422. Exercised against the real app
and models on SQLite.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import Base, Passkey, User, UserStatus
from app.services.auth_service import AuthService

pytestmark = pytest.mark.asyncio

PASSWORD = "Fixture-password-1!"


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

    def person(name: str, password: str | None) -> User:
        return User(
            id=uuid.uuid4(),
            email=f"{name}@janua.test",
            email_verified=True,
            status=UserStatus.ACTIVE,
            is_active=True,
            password_hash=AuthService.hash_password(password) if password else None,
        )

    owner = person("owner", PASSWORD)
    other = person("other", PASSWORD)
    without_password = person("without-password", None)
    keys = {
        user.id: Passkey(
            id=uuid.uuid4(),
            user_id=user.id,
            credential_id=f"credential-{user.email}",
            public_key="fixture",
            name="Laptop",
        )
        for user in (owner, other, without_password)
    }
    async with factory() as session:
        session.add_all([owner, other, without_password])
        await session.flush()
        session.add_all(keys.values())
        await session.commit()

    async def override_get_db():
        async with factory() as session:
            yield session

    caller = {"user": owner}

    saved = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: caller["user"]

    async def exists(user: User) -> bool:
        async with factory() as session:
            return await session.get(Passkey, keys[user.id].id) is not None

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:

        async def remove(user: User, **request):
            return await http.request("DELETE", f"/api/v1/passkeys/{keys[user.id].id}", **request)

        yield SimpleNamespace(
            remove=remove,
            exists=exists,
            caller=caller,
            owner=owner,
            other=other,
            without_password=without_password,
        )

    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved)
    await engine.dispose()


async def test_the_password_in_the_body_removes_the_passkey(env):
    response = await env.remove(env.owner, json={"password": PASSWORD})

    assert response.status_code == 200, response.text
    assert not await env.exists(env.owner)


async def test_a_wrong_password_keeps_the_passkey(env):
    response = await env.remove(env.owner, json={"password": "wrong"})

    assert response.status_code == 400
    assert response.json()["error"]["message"] == "Invalid password"
    assert await env.exists(env.owner)


async def test_a_password_in_the_address_is_not_accepted(env):
    response = await env.remove(env.owner, params={"password": PASSWORD})

    assert response.status_code == 422
    assert await env.exists(env.owner)


async def test_another_persons_passkey_is_not_found(env):
    response = await env.remove(env.other, json={"password": PASSWORD})

    assert response.status_code == 404
    assert await env.exists(env.other)


async def test_an_account_without_a_password_is_told_how_to_set_one(env):
    env.caller["user"] = env.without_password
    response = await env.remove(env.without_password, json={"password": "anything"})

    assert response.status_code == 400
    assert "no password yet" in response.json()["error"]["message"]
    assert await env.exists(env.without_password)
