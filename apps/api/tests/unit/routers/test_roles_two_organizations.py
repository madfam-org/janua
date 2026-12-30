"""The roles screen for someone who administers more than one organization.

Without an `organization_id` the routes use the person's first organization.
The query asked for exactly one membership, so a second one raised
MultipleResultsFound and every call ended in a 500. Exercised against the real
app and models on SQLite.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import Base, Organization, OrganizationMember, Role, User, UserStatus

pytestmark = pytest.mark.asyncio

JOINED = datetime(2026, 1, 1)


async def test_the_first_organization_is_used():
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

    person = User(
        id=uuid.uuid4(),
        email="admin@janua.test",
        email_verified=True,
        status=UserStatus.ACTIVE,
        is_active=True,
    )
    first, second = (
        Organization(id=uuid.uuid4(), name=name, slug=name, owner_id=person.id)
        for name in ("first", "second")
    )
    async with factory() as session:
        session.add(person)
        await session.flush()
        session.add_all([first, second])
        await session.flush()
        for days, organization in enumerate((first, second)):
            session.add(
                OrganizationMember(
                    organization_id=organization.id,
                    user_id=person.id,
                    role="owner",
                    created_at=JOINED + timedelta(days=days),
                )
            )
            session.add(
                Role(
                    organization_id=organization.id,
                    name=f"role of {organization.name}",
                    permissions=["users:read"],
                )
            )
        await session.commit()

    async def override_get_db():
        async with factory() as session:
            yield session

    saved = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: person
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            listed = await http.get("/api/v1/roles")
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved)
        await engine.dispose()

    assert listed.status_code == 200, listed.text
    assert [role["name"] for role in listed.json()["items"]] == ["role of first"]
