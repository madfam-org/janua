"""Who receives an event: real rows and the real query, HTTP stubbed."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool

from app.models import Base, User, UserStatus, WebhookEndpoint
from app.services.webhooks import WebhookEventType, WebhookService

EVENTS = [WebhookEventType.USER_CREATED.value, WebhookEventType.ORGANIZATION_UPDATED.value]


@pytest.fixture
async def delivered_to():
    """Seeds one endpoint per kind of owner; returns a function that sends an event and names who got it."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    organization_id = uuid4()
    owners = {
        "admin": User(email="admin@example.test", is_admin=True, status=UserStatus.ACTIVE),
        "suspended-admin": User(
            email="old@example.test", is_admin=True, status=UserStatus.SUSPENDED
        ),
        "member": User(email="member@example.test", is_admin=False, status=UserStatus.ACTIVE),
    }
    async with AsyncSession(engine, expire_on_commit=False) as db:
        db.add_all(owners.values())
        await db.flush()
        for name, owner, organization in (
            ("admin", owners["admin"], None),
            ("suspended-admin", owners["suspended-admin"], None),
            ("member", owners["member"], None),
            ("organization", owners["member"], organization_id),
            ("other-organization", owners["admin"], uuid4()),
            ("no-owner", None, None),
            ("no-owner-organization", None, uuid4()),
        ):
            db.add(
                WebhookEndpoint(
                    user_id=owner.id if owner else None,
                    organization_id=organization,
                    url=f"https://{name}.example.test/hook",
                    secret="s",
                    events=EVENTS,
                    is_active=True,
                )
            )
        await db.commit()

    async def send(event_type, organization_id=None, test=None):
        received = []

        async def post(url, json=None, headers=None):
            received.append(url.removeprefix("https://").removesuffix(".example.test/hook"))
            return SimpleNamespace(status_code=202, text="ok")

        service = WebhookService()
        service.client = SimpleNamespace(post=post)
        async with AsyncSession(engine, expire_on_commit=False) as db:
            if test:
                url = f"https://{test}.example.test/hook"
                endpoint = await db.scalar(
                    select(WebhookEndpoint).where(WebhookEndpoint.url == url)
                )
                await service.test_endpoint(db, endpoint.id)
            else:
                await service.trigger_event(
                    db, event_type, {"id": "x"}, organization_id=organization_id
                )
        return sorted(received)

    send.organization_id = organization_id
    yield send
    await engine.dispose()


async def test_a_platform_event_reaches_only_administrators_and_the_platforms_own_endpoint(
    delivered_to,
):
    assert await delivered_to(WebhookEventType.USER_CREATED) == ["admin", "no-owner"]


async def test_an_organizations_event_reaches_only_that_organizations_endpoint(delivered_to):
    received = await delivered_to(
        WebhookEventType.ORGANIZATION_UPDATED, organization_id=delivered_to.organization_id
    )
    assert received == ["organization"]


@pytest.mark.parametrize("name", ["member", "organization", "admin"])
async def test_a_test_event_reaches_only_the_endpoint_under_test(delivered_to, name):
    assert await delivered_to(WebhookEventType.SYSTEM_ALERT, test=name) == [name]
