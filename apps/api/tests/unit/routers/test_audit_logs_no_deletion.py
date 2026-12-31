"""No request to ``/api/v1/audit-logs`` deletes an audit line.

The clean-up route is removed. How long audit lines are kept is decided and
applied by a separate job, not by a request.

Real app and models on SQLite.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import AuditLog, Base, User, UserStatus
from app.routers.v1 import audit_logs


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

    admin = User(
        id=uuid.uuid4(),
        email="admin@janua.test",
        email_verified=True,
        status=UserStatus.ACTIVE,
        is_active=True,
        is_admin=True,
    )
    async with factory() as session:
        session.add(admin)
        await session.commit()

    async def override_get_db():
        async with factory() as session:
            yield session

    saved = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: admin

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield SimpleNamespace(http=http, factory=factory, admin=admin)

    app.dependency_overrides.clear()
    app.dependency_overrides.update(saved)
    await engine.dispose()


async def _stored_ids(env) -> set[uuid.UUID]:
    async with env.factory() as fresh:
        return set((await fresh.execute(select(AuditLog.id))).scalars())


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["", "?days=30", "?days=365"])
async def test_the_clean_up_request_is_refused_and_every_line_stays(env, query):
    lines = [
        AuditLog(
            id=uuid.uuid4(),
            user_id=env.admin.id,
            action="user.update",
            created_at=datetime.utcnow() - timedelta(days=age),
        )
        for age in (1, 100, 400, 2000)
    ]
    async with env.factory() as session:
        session.add_all(lines)
        await session.commit()
    before = {line.id for line in lines}
    assert await _stored_ids(env) == before

    response = await env.http.delete(f"/api/v1/audit-logs/cleanup{query}")

    # 405, not 404: `GET /{log_id}` still answers on this path.
    assert response.status_code == 405, response.text
    assert await _stored_ids(env) == before


def test_no_audit_log_route_accepts_delete():
    assert audit_logs.router.routes
    assert [r.path for r in audit_logs.router.routes if "DELETE" in r.methods] == []
