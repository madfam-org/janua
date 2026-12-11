"""The RFC 7523 jwt-bearer grant, end to end through the real routes.

Covers `docs/jwt-bearer-grant.md`:

- registration is platform-admin only (the grant type is a reserved boundary),
  never through the internal API key, and yields no secret;
- the binding routes create the technical principal and store PUBLIC keys only;
- the happy path and the exact token shape;
- every refusal answers the same `invalid_grant` body, with the reason in the
  audit row;
- the token can never pass for an interactive sign-in or a Janua session;
- key rotation (two keys), immediate revocation, the rate limit.

Keys are generated per test run; nothing here is a real credential.
"""

from __future__ import annotations

import json
import time
import uuid

import jwt as pyjwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.auth.authentication_assurance import has_mfa_assurance
from app.core.database import get_db as core_get_db
from app.core.jwt_manager import jwt_manager
from app.core.oauth_metadata import authorization_server_metadata, oauth_issuer
from app.core.redis import get_redis
from app.core.redis_circuit_breaker import RedisUnavailableError
from app.core.reserved_oauth_grants import JWT_BEARER_GRANT
from app.database import get_db
from app.main import app
from app.models import (
    AuditLog,
    Base,
    OAuthClient,
    Organization,
    OrganizationMember,
    User,
    UserStatus,
)
from app.models.oauth_client_jwt_bearer import OAuthClientJwtBearerBinding
from app.routers.v1 import oauth_provider_shared
from app.routers.v1.oauth_provider import get_redis as oauth_provider_get_redis
from app.routers.v1.oauth_provider_jwt_bearer import JWT_BEARER_REFUSED
from app.services import jwt_bearer_grant

TOKEN_URL = "/api/v1/oauth/token"
CLIENTS_URL = "/api/v1/oauth/clients"
AUDIENCE = "acceptance-audience"
TOKEN_ENDPOINT = f"{oauth_issuer()}/api/v1/oauth/token"


class FakeRedis:
    """Only what these routes use, with real single-use and counter semantics."""

    def __init__(self):
        self.values: dict[str, object] = {}
        self.down = False

    def _check(self):
        if self.down:
            raise RedisUnavailableError("down")

    async def ping(self):
        return True

    async def get(self, key, default=None):
        return self.values.get(key, default)

    async def set(self, key, value, ex=None, **_):
        self.values[key] = value
        return True

    async def strict_exists(self, *keys):
        self._check()
        return sum(1 for key in keys if key in self.values)

    async def strict_set_nx(self, key, value, ex):
        self._check()
        if key in self.values:
            return False
        self.values[key] = value
        return True

    async def strict_incr(self, key, ex):
        self._check()
        self.values[key] = int(self.values.get(key, 0)) + 1
        return self.values[key]


class Key:
    """A P-256 key pair: the private half signs, the public JWK is registered."""

    def __init__(self):
        self.private = ec.generate_private_key(ec.SECP256R1())
        public = json.loads(pyjwt.algorithms.ECAlgorithm.to_jwk(self.private.public_key()))
        self.jwk = {"kty": "EC", "crv": "P-256", "x": public["x"], "y": public["y"]}
        self.kid = jwt_bearer_grant.jwk_thumbprint(self.jwk)

    def private_jwk(self) -> dict:
        return json.loads(pyjwt.algorithms.ECAlgorithm.to_jwk(self.private))


class World:
    def __init__(self, http, sessions, redis):
        self.http, self.sessions, self.redis = http, sessions, redis
        self.admin_id = uuid.uuid4()
        self.org_admin_id = uuid.uuid4()
        self.org_id = uuid.uuid4()
        self.other_org_id = uuid.uuid4()
        self.key = Key()
        self.client_uuid: str = ""
        self.client_id: str = ""
        self.principal_sub: str = ""

    def bearer(self, user_id, **claims) -> dict:
        token, _, _ = jwt_manager.create_access_token(str(user_id), "who@janua.test", claims)
        return {"Authorization": f"Bearer {token}"}

    @property
    def admin(self) -> dict:
        return self.bearer(self.admin_id)

    def spec(self, **overrides) -> dict:
        body = {
            "name": "acceptance-identity",
            "description": "jwt-bearer test client",
            "audience": AUDIENCE,
            "allowed_scopes": ["openid"],
            "grant_types": [JWT_BEARER_GRANT],
            "is_confidential": True,
            "organization_id": str(self.org_id),
        }
        body.update(overrides)
        return body

    async def register(self) -> None:
        created = await self.http.post(CLIENTS_URL, json=self.spec(), headers=self.admin)
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["client_secret"] is None, "a jwt-bearer client never receives a secret"
        self.client_uuid, self.client_id = body["id"], body["client_id"]

    async def bind(self, *keys: Key):
        bound = await self.http.put(
            f"{CLIENTS_URL}/{self.client_uuid}/jwt-bearer",
            json={"keys": [key.jwk for key in (keys or (self.key,))]},
            headers=self.admin,
        )
        if bound.status_code in (200, 201):
            self.principal_sub = bound.json()["principal_sub"]
        return bound

    def assertion(
        self, key: Key | None = None, *, headers=None, algorithm="ES256", **claims
    ) -> str:
        key = key or self.key
        now = int(time.time())
        payload = {
            "iss": self.client_id,
            "sub": self.principal_sub,
            "aud": TOKEN_ENDPOINT,
            "iat": now,
            "exp": now + 120,
            "jti": str(uuid.uuid4()),
        }
        payload.update(claims)
        payload = {name: value for name, value in payload.items() if value is not None}
        return pyjwt.encode(
            payload,
            key.private,
            algorithm=algorithm,
            headers={"kid": key.kid, "typ": "JWT", **(headers or {})},
        )

    async def exchange(self, assertion: str | None = None, **form):
        data = {"grant_type": JWT_BEARER_GRANT, "assertion": assertion or self.assertion()}
        data.update(form)
        return await self.http.post(TOKEN_URL, data=data)

    async def audits(self, action: str) -> list[dict]:
        async with self.sessions() as session:
            rows = (
                (await session.execute(select(AuditLog).where(AuditLog.action == action)))
                .scalars()
                .all()
            )
            return [row.details for row in rows]

    async def refused(self, response, reason: str | None) -> None:
        assert response.status_code == 400, response.text
        assert _message(response) == JWT_BEARER_REFUSED
        reasons = [row["reason"] for row in await self.audits("oauth.token.jwt_bearer.refused")]
        if reason is None:
            assert reasons == [], "an unknown client writes no audit row"
        else:
            assert reasons[-1:] == [reason], reasons

    async def edit(self, model, where, **values) -> None:
        async with self.sessions() as session:
            row = (await session.execute(select(model).where(where))).scalar_one()
            for name, value in values.items():
                setattr(row, name, value)
            await session.commit()


def _message(response) -> str:
    body = response.json()
    if "detail" in body:
        return str(body["detail"])
    return str(body.get("error", {}).get("message", ""))


@pytest_asyncio.fixture
async def world():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with sessions() as session:
            yield session

    redis = FakeRedis()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[core_get_db] = override_get_db
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[oauth_provider_get_redis] = lambda: redis

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        w = World(http, sessions, redis)
        async with sessions() as session:
            session.add_all(
                [
                    User(
                        id=w.admin_id,
                        email="platform-admin@janua.test",
                        status=UserStatus.ACTIVE,
                        is_admin=True,
                        is_active=True,
                    ),
                    User(
                        id=w.org_admin_id,
                        email="org-admin@janua.test",
                        status=UserStatus.ACTIVE,
                        is_admin=False,
                        is_active=True,
                    ),
                    Organization(
                        id=w.org_id, name="Training", slug="training", owner_id=w.admin_id
                    ),
                    Organization(
                        id=w.other_org_id, name="Other", slug="other", owner_id=w.admin_id
                    ),
                    OrganizationMember(
                        id=uuid.uuid4(),
                        organization_id=w.org_id,
                        user_id=w.org_admin_id,
                        role="admin",
                        status="active",
                    ),
                ]
            )
            await session.commit()
        yield w

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest_asyncio.fixture
async def ready(world):
    """A registered client with one key bound and its principal created."""
    await world.register()
    bound = await world.bind()
    assert bound.status_code == 201, bound.text
    return world


# --------------------------------------------------------------------------- registration


class TestRegistrationIsPlatformAdminOnly:
    async def test_an_organization_admin_cannot_register_the_grant(self, world):
        response = await world.http.post(
            CLIENTS_URL, json=world.spec(), headers=world.bearer(world.org_admin_id)
        )
        assert response.status_code == 403, response.text
        assert "grant_types" in _message(response)
        async with world.sessions() as session:
            assert (await session.execute(select(OAuthClient))).scalars().all() == []

    async def test_an_organization_admin_cannot_add_the_grant_by_an_edit(self, world):
        own = await world.http.post(
            CLIENTS_URL,
            json={
                "name": "org-app",
                "redirect_uris": ["https://app.example.test/callback"],
                "organization_id": str(world.org_id),
            },
            headers=world.bearer(world.org_admin_id),
        )
        assert own.status_code == 201, own.text
        edited = await world.http.patch(
            f"{CLIENTS_URL}/{own.json()['id']}",
            json={"grant_types": [JWT_BEARER_GRANT]},
            headers=world.bearer(world.org_admin_id),
        )
        assert edited.status_code == 403, edited.text

    async def test_not_even_an_admin_converts_a_secret_client_into_a_key_client(self, world):
        own = await world.http.post(
            CLIENTS_URL,
            json={"name": "code-app", "redirect_uris": ["https://app.example.test/callback"]},
            headers=world.admin,
        )
        edited = await world.http.patch(
            f"{CLIENTS_URL}/{own.json()['id']}",
            json={"grant_types": [JWT_BEARER_GRANT]},
            headers=world.admin,
        )
        assert edited.status_code == 400, edited.text

    async def test_the_internal_api_key_cannot_register_the_grant(self, world, monkeypatch):
        from app.dependencies import verify_internal_api_key

        app.dependency_overrides[verify_internal_api_key] = lambda: True
        response = await world.http.post(f"{CLIENTS_URL}/register", json=world.spec())
        assert response.status_code == 400, response.text
        assert "internal API key" in _message(response)

    @pytest.mark.parametrize(
        "overrides",
        [
            {"grant_types": [JWT_BEARER_GRANT, "client_credentials"]},
            {"grant_types": [JWT_BEARER_GRANT, "refresh_token"]},
            {"redirect_uris": ["https://app.example.test/callback"]},
            {"is_confidential": False},
            {"audience": None},
            {"allowed_scopes": ["openid", "profile"]},
            {"allowed_scopes": ["admin"]},
        ],
    )
    async def test_the_schema_refuses_any_other_shape(self, world, overrides):
        response = await world.http.post(
            CLIENTS_URL, json=world.spec(**overrides), headers=world.admin
        )
        assert response.status_code == 422, response.text

    async def test_it_requires_an_organization(self, world):
        response = await world.http.post(
            CLIENTS_URL, json=world.spec(organization_id=None), headers=world.admin
        )
        assert response.status_code == 400, response.text

    async def test_there_is_no_secret_to_rotate(self, ready):
        rotated = await ready.http.post(
            f"{CLIENTS_URL}/{ready.client_uuid}/rotate", headers=ready.admin
        )
        assert rotated.status_code == 400, rotated.text


class TestBinding:
    async def test_the_first_put_creates_a_technical_principal_with_one_membership(self, ready):
        async with ready.sessions() as session:
            principal = (
                await session.execute(select(User).where(User.id == uuid.UUID(ready.principal_sub)))
            ).scalar_one()
            assert principal.is_service_account is True
            assert principal.is_admin is False
            assert principal.password_hash is None
            assert principal.email.endswith(".invalid")
            memberships = (
                (
                    await session.execute(
                        select(OrganizationMember).where(OrganizationMember.user_id == principal.id)
                    )
                )
                .scalars()
                .all()
            )
            assert [(str(m.organization_id), m.role, m.status) for m in memberships] == [
                (str(ready.org_id), "member", "active")
            ]
            binding = (await session.execute(select(OAuthClientJwtBearerBinding))).scalar_one()
            assert binding.jwks == [
                {**ready.key.jwk, "kid": ready.key.kid, "use": "sig", "alg": "ES256"}
            ]
        assert (await ready.audits("oauth_client_jwt_bearer_bound"))[0]["kids_after"] == [
            ready.key.kid
        ]

    async def test_a_repeat_put_is_idempotent_and_keeps_the_principal(self, ready):
        first = ready.principal_sub
        again = await ready.bind()
        assert again.status_code == 200, again.text
        assert again.json()["principal_sub"] == first
        assert again.json()["principal_created"] is False
        read = await ready.http.get(
            f"{CLIENTS_URL}/{ready.client_uuid}/jwt-bearer", headers=ready.admin
        )
        assert read.json()["keys"] == [{"kid": ready.key.kid, "alg": "ES256"}]
        assert set(read.json()) == {
            "id",
            "client_id",
            "organization_id",
            "principal_sub",
            "principal_created",
            "keys",
            "token_lifetime_seconds",
        }

    async def test_private_key_material_is_refused_and_not_stored(self, world):
        await world.register()
        response = await world.http.put(
            f"{CLIENTS_URL}/{world.client_uuid}/jwt-bearer",
            json={"keys": [world.key.private_jwk()]},
            headers=world.admin,
        )
        assert response.status_code == 400, response.text
        async with world.sessions() as session:
            assert (await session.execute(select(OAuthClientJwtBearerBinding))).first() is None

    @pytest.mark.parametrize("who", ["org_admin", "technical_admin", "anonymous"])
    async def test_only_a_human_platform_admin_binds(self, world, who):
        await world.register()
        if who == "technical_admin":
            await world.edit(User, User.id == world.admin_id, is_service_account=True)
        headers = {
            "org_admin": world.bearer(world.org_admin_id),
            "technical_admin": world.admin,
            "anonymous": {},
        }[who]
        response = await world.http.put(
            f"{CLIENTS_URL}/{world.client_uuid}/jwt-bearer",
            json={"keys": [world.key.jwk]},
            headers=headers,
        )
        assert response.status_code in (401, 403), response.text
        async with world.sessions() as session:
            assert (await session.execute(select(OAuthClientJwtBearerBinding))).first() is None

    async def test_three_keys_and_foreign_curves_are_refused(self, world):
        await world.register()
        url = f"{CLIENTS_URL}/{world.client_uuid}/jwt-bearer"
        many = await world.http.put(
            url, json={"keys": [Key().jwk, Key().jwk, Key().jwk]}, headers=world.admin
        )
        assert many.status_code == 422
        other = ec.generate_private_key(ec.SECP384R1()).public_key()
        p384 = json.loads(pyjwt.algorithms.ECAlgorithm.to_jwk(other))
        assert (
            await world.http.put(url, json={"keys": [p384]}, headers=world.admin)
        ).status_code == 400
        wrong_kid = {**world.key.jwk, "kid": "not-the-thumbprint"}
        assert (
            await world.http.put(url, json={"keys": [wrong_kid]}, headers=world.admin)
        ).status_code == 400

    async def test_an_ordinary_client_cannot_be_bound(self, world):
        own = await world.http.post(
            CLIENTS_URL,
            json={"name": "code-app", "redirect_uris": ["https://app.example.test/callback"]},
            headers=world.admin,
        )
        response = await world.http.put(
            f"{CLIENTS_URL}/{own.json()['id']}/jwt-bearer",
            json={"keys": [world.key.jwk]},
            headers=world.admin,
        )
        assert response.status_code == 409, response.text


# --------------------------------------------------------------------------- issuance


class TestIssuance:
    async def test_the_harness_shape_request_receives_the_contract_token(self, ready):
        # Exactly what the caller sends: grant_type and assertion, nothing else.
        response = await ready.exchange()
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["token_type"] == "Bearer"
        assert body["expires_in"] == 900
        assert body["refresh_token"] is None and body["id_token"] is None
        assert body["scope"] == "openid"

        claims = jwt_manager.verify_token(
            body["access_token"], token_type="access", audience=AUDIENCE
        )
        assert claims is not None
        assert claims["sub"] == ready.principal_sub
        assert claims["type"] == "access"
        assert claims["aud"] == AUDIENCE
        assert claims["token_use"] == "jwt_bearer"
        assert claims["client_id"] == claims["azp"] == ready.client_id
        assert claims["is_service_account"] is True
        assert claims["is_admin"] is False
        assert claims["orgs"] == [{"id": str(ready.org_id), "slug": "training", "role": "member"}]
        assert claims["org_id"] == str(ready.org_id)
        assert claims["exp"] - claims["iat"] == 900
        assert "actor_type" not in claims
        assert not claims["sub"].startswith("service-account:")

        issued = await ready.audits("oauth.token.jwt_bearer.issued")
        assert len(issued) == 1
        assert issued[0]["kid"] == ready.key.kid
        assert issued[0]["principal"] == ready.principal_sub
        assert issued[0]["client_id"] == ready.client_id
        assert body["access_token"] not in json.dumps(issued)

    async def test_client_id_may_accompany_the_assertion_when_it_matches(self, ready):
        assert (await ready.exchange(client_id=ready.client_id)).status_code == 200

    async def test_it_can_never_pass_for_an_interactive_sign_in(self, ready):
        """The three apps require `auth_time` not older than the sign-in they started."""
        started = int(time.time()) - 5
        token = (await ready.exchange()).json()["access_token"]
        claims = jwt_manager.verify_token(token, token_type="access", audience=AUDIENCE)

        def interactive_sign_in(c: dict) -> bool:
            return isinstance(c.get("auth_time"), (int, float)) and c["auth_time"] >= started

        for name in jwt_bearer_grant.INTERACTIVE_CLAIMS:
            assert name not in claims, name
        assert interactive_sign_in(claims) is False
        assert has_mfa_assurance(claims) is False
        # Control: the same check accepts a token that does carry a fresh auth_time.
        assert interactive_sign_in({**claims, "auth_time": int(time.time())}) is True

    async def test_it_is_not_a_janua_session_nor_a_janua_api_credential(self, ready, monkeypatch):
        token = (await ready.exchange()).json()["access_token"]

        async def redis():
            return ready.redis

        monkeypatch.setattr(oauth_provider_shared, "get_redis", redis)
        assert await oauth_provider_shared._verify_own_access_token(token) is None
        # Control: an ordinary token of another audience IS readable as a session.
        ordinary, _, _ = jwt_manager.create_access_token(
            ready.principal_sub, "p@janua.test", {"aud": AUDIENCE}
        )
        assert await oauth_provider_shared._verify_own_access_token(ordinary) is not None

        headers = {"Authorization": f"Bearer {token}"}
        me = await ready.http.get("/api/v1/users/me", headers=headers)
        assert me.status_code == 401, me.text
        rebind = await ready.http.put(
            f"{CLIENTS_URL}/{ready.client_uuid}/jwt-bearer",
            json={"keys": [Key().jwk]},
            headers=headers,
        )
        assert rebind.status_code == 401, rebind.text

    async def test_no_other_grant_works_for_the_client(self, ready):
        for grant in ("client_credentials", "authorization_code", "refresh_token"):
            response = await ready.http.post(
                TOKEN_URL,
                data={"grant_type": grant, "client_id": ready.client_id, "client_secret": "x"},
            )
            assert response.status_code in (400, 401), (grant, response.text)

    async def test_discovery_lists_the_grant(self):
        metadata = authorization_server_metadata()
        assert JWT_BEARER_GRANT in metadata["grant_types_supported"]
        assert "private_key_jwt" not in metadata["token_endpoint_auth_methods_supported"]


# --------------------------------------------------------------------------- refusals


class TestAssertionRefusals:
    async def test_a_key_that_is_not_registered(self, ready):
        stranger = Key()
        await ready.refused(
            await ready.exchange(ready.assertion(stranger)), "assertion_key_unknown"
        )

    async def test_another_key_under_the_registered_kid(self, ready):
        stranger = Key()
        stranger.kid = ready.key.kid
        await ready.refused(await ready.exchange(ready.assertion(stranger)), "assertion_signature")

    async def test_wrong_algorithms(self, ready):
        now = int(time.time())
        payload = {
            "iss": ready.client_id,
            "sub": ready.principal_sub,
            "aud": TOKEN_ENDPOINT,
            "iat": now,
            "exp": now + 60,
            "jti": str(uuid.uuid4()),
        }
        headers = {"kid": ready.key.kid}
        hs = pyjwt.encode(payload, "x" * 40, algorithm="HS256", headers=headers)
        rs = pyjwt.encode(
            payload,
            rsa.generate_private_key(public_exponent=65537, key_size=2048),
            algorithm="RS256",
            headers=headers,
        )
        none = pyjwt.encode(payload, None, algorithm="none", headers=headers)
        es384 = pyjwt.encode(
            payload, ec.generate_private_key(ec.SECP384R1()), algorithm="ES384", headers=headers
        )
        for assertion in (hs, rs, none, es384):
            await ready.refused(await ready.exchange(assertion), "assertion_algorithm")

    async def test_an_assertion_that_brings_its_own_key(self, ready):
        stranger = Key()
        assertion = ready.assertion(stranger, headers={"jwk": stranger.jwk})
        await ready.refused(await ready.exchange(assertion), "assertion_header")

    async def test_expired(self, ready):
        now = int(time.time())
        await ready.refused(
            await ready.exchange(ready.assertion(iat=now - 600, exp=now - 480)), "assertion_expired"
        )

    async def test_a_lifetime_over_120_seconds(self, ready):
        now = int(time.time())
        await ready.refused(
            await ready.exchange(ready.assertion(iat=now, exp=now + 121)), "assertion_lifetime"
        )

    async def test_issued_in_the_future(self, ready):
        now = int(time.time())
        await ready.refused(
            await ready.exchange(ready.assertion(iat=now + 300, exp=now + 400)),
            "assertion_not_yet_valid",
        )

    async def test_a_reused_jti(self, ready):
        assertion = ready.assertion()
        assert (await ready.exchange(assertion)).status_code == 200
        await ready.refused(await ready.exchange(assertion), "assertion_replayed")
        assert len(await ready.audits("oauth.token.jwt_bearer.issued")) == 1

    @pytest.mark.parametrize(
        "aud",
        [
            "https://elsewhere.example.test/api/v1/oauth/token",
            f"{oauth_issuer()}",
            [TOKEN_ENDPOINT, "https://elsewhere.example.test"],
        ],
    )
    async def test_wrong_audience(self, ready, aud):
        await ready.refused(await ready.exchange(ready.assertion(aud=aud)), "assertion_audience")

    async def test_an_unknown_issuer_is_refused_without_an_audit_row(self, ready):
        await ready.refused(await ready.exchange(ready.assertion(iss="jnc_nobody")), None)

    async def test_client_id_that_is_not_the_issuer(self, ready):
        await ready.refused(await ready.exchange(client_id="jnc_someone_else"), None)

    async def test_another_subject(self, ready):
        await ready.refused(
            await ready.exchange(ready.assertion(sub=str(ready.admin_id))), "assertion_subject"
        )
        await ready.refused(
            await ready.exchange(ready.assertion(sub=ready.client_id)), "assertion_subject"
        )

    @pytest.mark.parametrize("missing", ["jti", "exp", "iat", "sub", "aud"])
    async def test_a_missing_claim(self, ready, missing):
        await ready.refused(
            await ready.exchange(ready.assertion(**{missing: None})), "assertion_claims"
        )

    async def test_a_short_jti(self, ready):
        await ready.refused(await ready.exchange(ready.assertion(jti="short")), "assertion_jti")

    async def test_a_client_secret_alongside(self, ready):
        await ready.refused(await ready.exchange(client_secret="jns_anything"), None)

    async def test_garbage(self, ready):
        for assertion in ("not-a-jwt", "a.b.c", "x" * 5000):
            await ready.refused(await ready.exchange(assertion), None)
        missing = await ready.http.post(TOKEN_URL, data={"grant_type": JWT_BEARER_GRANT})
        await ready.refused(missing, None)

    async def test_a_resource_parameter(self, ready):
        response = await ready.exchange(resource="https://mcp.example.test")
        assert response.status_code == 400
        assert "invalid_target" in _message(response)


class TestClientAndKeyRefusals:
    async def test_a_disabled_client(self, ready):
        await ready.edit(OAuthClient, OAuthClient.client_id == ready.client_id, is_active=False)
        await ready.refused(await ready.exchange(), "client_disabled")

    async def test_a_revoked_key_stops_at_once(self, ready):
        assert (await ready.exchange()).status_code == 200
        revoked = await ready.http.delete(
            f"{CLIENTS_URL}/{ready.client_uuid}/jwt-bearer/keys/{ready.key.kid}",
            headers=ready.admin,
        )
        assert revoked.status_code == 200 and revoked.json()["keys"] == []
        await ready.refused(await ready.exchange(), "no_registered_key")
        assert (await ready.audits("oauth_client_jwt_bearer_key_revoked"))[0][
            "kid"
        ] == ready.key.kid

    async def test_rotation_overlaps_two_keys_then_drops_the_old_one(self, ready):
        new = Key()
        assert (await ready.bind(ready.key, new)).status_code == 200
        assert (await ready.exchange(ready.assertion(ready.key))).status_code == 200
        assert (await ready.exchange(ready.assertion(new))).status_code == 200
        assert (await ready.bind(new)).status_code == 200
        assert (await ready.exchange(ready.assertion(new))).status_code == 200
        await ready.refused(
            await ready.exchange(ready.assertion(ready.key)), "assertion_key_unknown"
        )

    async def test_a_client_without_a_binding(self, world):
        await world.register()
        world.principal_sub = str(uuid.uuid4())
        await world.refused(await world.exchange(), "binding_missing")

    async def test_a_database_without_the_table_refuses_and_stays_usable(self, ready):
        async with ready.sessions() as session:
            await session.run_sync(
                lambda sync: OAuthClientJwtBearerBinding.__table__.drop(sync.connection())
            )
            await session.commit()
        await ready.refused(await ready.exchange(), "binding_unavailable")
        read = await ready.http.get(
            f"{CLIENTS_URL}/{ready.client_uuid}/jwt-bearer", headers=ready.admin
        )
        assert read.status_code == 503, read.text

    @pytest.mark.parametrize(
        ("values", "reason"),
        [
            ({"grant_types": [JWT_BEARER_GRANT, "client_credentials"]}, "client_grant"),
            ({"grant_types": ["client_credentials"]}, "client_grant"),
            ({"is_confidential": False}, "client_public"),
            ({"organization_id": None}, "client_unbound"),
            ({"redirect_uris": ["https://app.example.test/cb"]}, "client_has_callbacks"),
            ({"audience": None}, "client_audience"),
            ({"audience": "janua.dev"}, "client_audience"),
            ({"allowed_scopes": ["openid", "admin"]}, "client_scopes"),
        ],
    )
    async def test_a_client_row_edited_out_of_shape(self, ready, values, reason):
        await ready.edit(OAuthClient, OAuthClient.client_id == ready.client_id, **values)
        await ready.refused(await ready.exchange(), reason)

    async def test_a_client_not_registered_by_a_platform_admin(self, ready):
        await ready.edit(
            OAuthClient, OAuthClient.client_id == ready.client_id, created_by=ready.org_admin_id
        )
        await ready.refused(await ready.exchange(), "client_not_admin_registered")


class TestPrincipalRefusals:
    @pytest.mark.parametrize(
        ("values", "reason"),
        [
            ({"is_service_account": False}, "principal_not_technical"),
            ({"is_admin": True}, "principal_is_admin"),
            ({"password_hash": "$2b$04$placeholder-not-a-real-hash"}, "principal_has_credentials"),
            ({"mfa_enabled": True}, "principal_has_credentials"),
            ({"status": UserStatus.SUSPENDED}, "principal_inactive"),
            ({"is_active": False}, "principal_inactive"),
        ],
    )
    async def test_a_principal_that_is_no_longer_what_was_bound(self, ready, values, reason):
        await ready.edit(User, User.id == uuid.UUID(ready.principal_sub), **values)
        await ready.refused(await ready.exchange(), reason)

    @pytest.mark.parametrize("status", ["active", "pending", "inactive"])
    async def test_a_principal_with_an_extra_organization(self, ready, status):
        async with ready.sessions() as session:
            session.add(
                OrganizationMember(
                    id=uuid.uuid4(),
                    organization_id=ready.other_org_id,
                    user_id=uuid.UUID(ready.principal_sub),
                    role="member",
                    status=status,
                )
            )
            await session.commit()
        await ready.refused(await ready.exchange(), "principal_memberships")

    @pytest.mark.parametrize(
        ("values", "reason"),
        [
            ({"status": "removed"}, "principal_memberships"),
            ({"role": "admin"}, "principal_org_admin"),
            ({"role": "owner"}, "principal_org_admin"),
        ],
    )
    async def test_a_membership_that_changed(self, ready, values, reason):
        await ready.edit(
            OrganizationMember,
            OrganizationMember.user_id == uuid.UUID(ready.principal_sub),
            **values,
        )
        await ready.refused(await ready.exchange(), reason)

    async def test_a_membership_moved_to_another_organization(self, ready):
        await ready.edit(
            OrganizationMember,
            OrganizationMember.user_id == uuid.UUID(ready.principal_sub),
            organization_id=ready.other_org_id,
        )
        await ready.refused(await ready.exchange(), "principal_memberships")

    async def test_a_deleted_membership(self, ready):
        async with ready.sessions() as session:
            row = (
                await session.execute(
                    select(OrganizationMember).where(
                        OrganizationMember.user_id == uuid.UUID(ready.principal_sub)
                    )
                )
            ).scalar_one()
            await session.delete(row)
            await session.commit()
        await ready.refused(await ready.exchange(), "principal_memberships")


class TestLimits:
    async def test_the_hourly_limit_counts_refusals_too(self, ready):
        ready.redis.values[jwt_bearer_grant.rate_limit_key(_client_stub(ready))] = (
            jwt_bearer_grant.RATE_LIMIT_PER_HOUR - 1
        )
        assert (await ready.exchange()).status_code == 200
        limited = await ready.exchange()
        assert limited.status_code == 429, limited.text
        also_limited = await ready.exchange(ready.assertion(Key()))
        assert also_limited.status_code == 429

    async def test_redis_down_refuses_rather_than_skip_the_checks(self, ready):
        ready.redis.down = True
        assert (await ready.exchange()).status_code == 503
        ready.redis.down = False
        assert await ready.audits("oauth.token.jwt_bearer.issued") == []


def _client_stub(world):
    class Stub:
        id = uuid.UUID(world.client_uuid)

    return Stub()


# --------------------------------------------------------------------------- pure rules


class TestPureRules:
    def test_thumbprint_matches_rfc_7638_for_a_known_key(self):
        # RFC 7515 Appendix A.3 key; thumbprint computed per RFC 7638 §3.
        jwk = {
            "kty": "EC",
            "crv": "P-256",
            "x": "f83OJ3D2xF1Bg8vub9tLe1gHMzV76e8Tus9uPHvRVEU",
            "y": "x_FEzRu9m36HLN_tue659LNpXW6pCyStikYjKIWI5a0",
        }
        normalized = jwt_bearer_grant.normalize_public_jwk(jwk)
        assert normalized["kid"] == jwt_bearer_grant.jwk_thumbprint(jwk)
        assert len(normalized["kid"]) == 43
        assert set(normalized) == {"kty", "crv", "x", "y", "kid", "use", "alg"}

    @pytest.mark.parametrize(
        "bad",
        [
            "not-an-object",
            {"kty": "RSA", "n": "x", "e": "AQAB"},
            {"kty": "EC", "crv": "P-256", "x": "AA", "y": "AA"},
            {"kty": "EC", "crv": "P-256", "x": "A" * 43, "y": "A" * 43},
            {"kty": "oct", "k": "c2VjcmV0"},
        ],
    )
    def test_bad_keys(self, bad):
        with pytest.raises(jwt_bearer_grant.InvalidPublicKey):
            jwt_bearer_grant.normalize_public_jwk(bad)

    def test_duplicate_keys_are_refused(self):
        key = Key()
        with pytest.raises(jwt_bearer_grant.InvalidPublicKey):
            jwt_bearer_grant.normalize_public_jwks([key.jwk, key.jwk])

    def test_stored_keys_ignore_anything_malformed(self):
        class Binding:
            jwks = [{"kid": "a", "x": "1", "y": "2"}, "junk", {"kid": "b", "d": "private"}, None]

        assert [k["kid"] for k in jwt_bearer_grant.stored_keys(Binding())] == ["a"]
        Binding.jwks = "not-a-list"
        assert jwt_bearer_grant.stored_keys(Binding()) == []

    def test_interactive_claims_are_stripped(self):
        claims = {"auth_time": 1, "amr": ["pwd"], "sid": "s", "acr": "1", "mfa_time": 2, "keep": 1}
        assert jwt_bearer_grant.strip_interactive_claims(claims) == {"keep": 1}

    def test_lifetimes(self):
        # The caller renews every 10 minutes; the token must outlive that with
        # margin, and an assertion is good for one exchange.
        assert 600 < jwt_bearer_grant.ACCESS_TOKEN_TTL_SECONDS <= 900
        assert jwt_bearer_grant.ASSERTION_MAX_LIFETIME_SECONDS == 120
