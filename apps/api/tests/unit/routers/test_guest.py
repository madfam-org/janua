"""Tests for the guest access token endpoint (POST /api/v1/auth/guest)."""

from __future__ import annotations

import uuid
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_invite(
    *,
    token: str = "valid-invite-token",
    org_id: uuid.UUID | None = None,
    revoked: bool = False,
    max_uses: int = 0,
    use_count: int = 0,
    expires_at: datetime | None = None,
    guest_ttl_hours: int = 4,
    room_id: str | None = None,
) -> MagicMock:
    invite = MagicMock()
    invite.token = token
    invite.organization_id = org_id or uuid.uuid4()
    invite.revoked = revoked
    invite.max_uses = max_uses
    invite.use_count = use_count
    invite.expires_at = expires_at
    invite.guest_ttl_hours = guest_ttl_hours
    invite.room_id = room_id
    return invite


def _make_org(name: str = "Test Org", org_id: uuid.UUID | None = None) -> MagicMock:
    org = MagicMock()
    org.id = org_id or uuid.uuid4()
    org.name = name
    return org


# ---------------------------------------------------------------------------
# Tests — POST /api/v1/auth/guest
# ---------------------------------------------------------------------------


class TestGuestTokenEndpoint:
    """Tests for the guest token issuance endpoint."""

    def test_requires_an_invitation(self):
        """Endpoint refuses a request without an invitation."""
        from app.main import app

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post("/api/v1/auth/guest", json={"display_name": "Test"})
        assert resp.status_code == 403

    @patch("app.routers.v1.guest.settings")
    def test_guest_access_disabled(self, mock_settings):
        """Returns 403 when ENABLE_GUEST_ACCESS is False."""
        mock_settings.ENABLE_GUEST_ACCESS = False
        from app.main import app

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/api/v1/auth/guest",
            json={"invite_token": "some-token"},
        )
        assert resp.status_code == 403


@pytest_asyncio.fixture
async def guest_world():
    """The real app on an in-memory database: two organizations, and one open
    invitation to the first."""
    from app.core.database_manager import get_db
    from app.main import app
    from app.models import Base, GuestInvite, Organization, User

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    tables = [model.__table__ for model in (User, Organization, GuestInvite)]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=tables)
    sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    first, second, admin = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    async with sessions() as session:
        session.add_all(
            [
                User(id=admin, email=f"{admin}@example.test"),
                Organization(id=first, name="First", slug=str(first)),
                Organization(id=second, name="Second", slug=str(second)),
            ]
        )
        await session.flush()
        session.add(GuestInvite(organization_id=first, created_by=admin, token="open", max_uses=1))
        await session.commit()

    async def override_get_db():
        async with sessions() as session:
            yield session
            await session.commit()

    previous = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = override_get_db

    async def uses() -> int:
        async with sessions() as session:
            return (await session.execute(select(GuestInvite.use_count))).scalar_one()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, str(first), str(second), uses

    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous)
    await engine.dispose()


@pytest.mark.asyncio
async def test_only_an_invitation_admits_a_guest(guest_world):
    """Whatever a request names, without an invitation the answer is one and the
    same, so it neither admits anybody nor says which organizations exist."""
    client, first, second, uses = guest_world
    refusals = [
        await client.post("/api/v1/auth/guest", json=body)
        for body in (
            {},
            {"org_id": first},
            {"org_id": second, "display_name": "Ana"},
            {"org_id": str(uuid.uuid4())},
            {"org_id": "not-an-id"},
            {"org_id": first, "invite_token": ""},
        )
    ]
    assert {r.status_code for r in refusals} == {403}
    # ``request_id`` and ``timestamp`` differ on every answer.
    assert {r.json()["error"]["message"] for r in refusals} == {"An invitation is required"}
    assert await uses() == 0


@pytest.mark.asyncio
async def test_the_invitation_decides_the_organization(guest_world):
    client, first, second, uses = guest_world
    joined = await client.post(
        "/api/v1/auth/guest", json={"invite_token": "open", "org_id": second}
    )
    assert joined.status_code == 200
    assert joined.json()["org_id"] == first
    assert await uses() == 1

    again = await client.post("/api/v1/auth/guest", json={"invite_token": "open"})
    assert again.status_code == 410
    assert await uses() == 1


class TestInviteValidation:
    """Tests for GET /api/v1/auth/guest/validate/{token}."""

    def test_invalid_token_returns_valid_false(self):
        """Unknown token returns valid=False."""
        from app.main import app

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/api/v1/auth/guest/validate/nonexistent-token")
        # May return 200 with valid=false or 500 if DB not configured
        if resp.status_code == 200:
            data = resp.json()
            assert data["valid"] is False


class TestMintGuestJwt:
    """Directly exercise _mint_guest_jwt against the REAL jwt_manager.

    Regression guard: this helper previously called ``jwt_manager.create_token``,
    a method that does not exist on JWTManager — it would AttributeError at
    runtime, but no test ever called _mint_guest_jwt (the other tests cover only
    disabled/validation paths), so it stayed green. Decoding the minted token
    here would have caught it, and guards the encode_token-based fix.
    """

    def test_mints_a_decodable_guest_token_with_expected_claims(self):
        import jwt

        from app.core.jwt_manager import jwt_manager
        from app.routers.v1.guest import _mint_guest_jwt

        token, expires_at = _mint_guest_jwt(
            guest_id="guest-123",
            display_name="Ada Lovelace",
            org_id="org-xyz",
            ttl_hours=2,
        )
        assert isinstance(token, str) and token.count(".") == 2  # a real JWT

        claims = jwt.decode(
            token,
            jwt_manager._get_verification_key(),
            algorithms=[jwt_manager.algorithm],
            options={"verify_aud": False, "verify_iss": False},
        )
        assert claims["sub"] == "guest-123"
        assert claims["roles"] == ["guest"]
        assert claims["name"] == "Ada Lovelace"
        assert claims["org_id"] == "org-xyz"
        assert claims["type"] == "guest_access"
        assert claims["exp"] > claims["iat"]
        # Its own audience, never the platform default a signed-in person's
        # token carries, so a resource server expecting janua.dev rejects it.
        from app.core.reserved_oauth_boundaries import GUEST_AUDIENCE

        assert claims["aud"] == GUEST_AUDIENCE
        assert claims["aud"] != "janua.dev"
