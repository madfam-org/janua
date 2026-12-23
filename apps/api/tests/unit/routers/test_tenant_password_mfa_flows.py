"""Synthetic tenant-password and cookie-bound MFA acceptance; no external services."""

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pyotp
import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from app.auth.authentication_assurance import (
    assurance_claims,
    has_mfa_assurance,
    require_recent_authentication,
    session_assurance,
)
from app.auth.hosted_security import COOKIE
from app.auth.tenant_login_context import login_client_context, login_user
from app.core.redis_circuit_breaker import ResilientRedisClient
from app.database import get_db
from app.models import (
    Base,
    OAuthClient,
    Organization,
    OrganizationMember,
    PasswordReset,
    User,
    UserStatus,
)
from app.models import Session as UserSession
from app.models.organization_authentication_policy import OrganizationAuthenticationPolicy
from app.routers.v1 import auth_shared, oauth_provider_shared
from app.services.auth_service import AuthService

PASSWORD = "Synthetic-Password-7!"
RETURN = "https://map.test/api/auth/login?siguiente=/ajustes/seguridad"


@pytest_asyncio.fixture
async def env(monkeypatch):
    import app.auth.hosted_security as hosted
    import app.services.auth_service as service
    from app import dependencies
    from app.core import redis as core_redis
    from app.core.database import get_db as core_get_db
    from app.main import app
    from app.routers.v1 import auth, auth_shared, oauth_provider, oauth_provider_shared

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        # Model PostgreSQL partial indexes faithfully on SQLite (the PostgreSQL
        # dialect predicate is otherwise dropped and falsely makes email global).
        await connection.exec_driver_sql("DROP INDEX uq_users_email_global")
        await connection.exec_driver_sql(
            "CREATE UNIQUE INDEX uq_users_email_global ON users(email) WHERE tenant_id IS NULL"
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    redis = ResilientRedisClient(fakeredis.aioredis.FakeRedis(decode_responses=True))

    async def get_session():
        async with factory() as db:
            yield db

    get_memory_redis = AsyncMock(return_value=redis)
    # auth_shared / oauth_provider_shared: the split route modules call
    # get_redis through them (2026-11-19 split).
    for module in (
        core_redis,
        auth,
        auth_shared,
        hosted,
        service,
        oauth_provider,
        oauth_provider_shared,
    ):
        monkeypatch.setattr(module, "get_redis", get_memory_redis)
    monkeypatch.setattr(auth_shared, "send_password_reset_email_task", AsyncMock())
    previous = dict(app.dependency_overrides)
    for key in (get_db, core_get_db):
        app.dependency_overrides[key] = get_session
    for key in (core_redis.get_redis, dependencies.get_redis, auth_shared.get_redis):
        app.dependency_overrides[key] = lambda: redis
    # Production DI captures the original function before the test monkeypatch.
    for route in app.routes:
        dependant = getattr(route, "dependant", None)
        if dependant:
            for child in dependant.dependencies:
                if getattr(child.call, "__name__", "") in ("get_redis", "mock_get_redis"):
                    app.dependency_overrides[child.call] = lambda: redis
    org_id, user_id = uuid.uuid4(), uuid.uuid4()
    user = User(
        id=user_id,
        tenant_id=org_id,
        email="member@example.com",
        password_hash=AuthService.hash_password(PASSWORD),
        email_verified=True,
        status=UserStatus.ACTIVE,
        is_active=True,
    )
    async with factory() as db:
        db.add(user)
        db.add(Organization(id=org_id, name="Synthetic org", slug="synthetic", owner_id=user_id))
        db.add(
            OrganizationMember(
                user_id=user_id, organization_id=org_id, role="owner", status="active"
            )
        )
        db.add(
            OAuthClient(
                client_id="synthetic-map",
                name="Synthetic MAP",
                organization_id=org_id,
                created_by=user_id,
                client_secret_hash="not-a-real-secret",
                client_secret_prefix="synthetic",
                redirect_uris=["https://map.test/api/auth/callback"],
                is_active=True,
                is_confidential=False,
                audience="synthetic-map",
            )
        )
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as http:
        yield SimpleNamespace(
            http=http,
            factory=factory,
            redis=redis,
            user=user,
            org_id=org_id,
            mail=auth_shared.send_password_reset_email_task,
        )
    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous)
    await engine.dispose()


async def _login(env):
    return await env.http.post(
        "/api/v1/auth/login-form",
        data={
            "email": env.user.email,
            "password": PASSWORD,
            "client_id": "synthetic-map",
            "next": "/",
        },
    )


async def _require(env, requirement="organization"):
    async with env.factory() as db:
        if requirement == "technical-role":
            from app.models.app_role import OrganizationMemberAppRole

            member = (await db.execute(select(OrganizationMember))).scalar_one()
            db.add(
                OrganizationMemberAppRole(
                    organization_member_id=member.id, app="crea-map", role="mfa-required"
                )
            )
            await db.commit()
            return
        db.add(
            OrganizationAuthenticationPolicy(
                organization_id=env.org_id, mfa_mode="required", version=1, updated_by=env.user.id
            )
        )
        await db.commit()


async def _flow(env):
    response = await _login(env)
    assert response.status_code == 200
    match = re.search(r'name="flow_id" value="([^"]+)"', response.text)
    assert match, response.text
    flow = match.group(1)
    data = json.loads(await env.redis.strict_get("auth:factor:" + flow))
    return flow, data, response


async def test_tenant_password_uses_existing_subject_and_never_global_same_email(env):
    async with env.factory() as db:
        db.add(
            User(
                email=env.user.email,
                password_hash=AuthService.hash_password("Different-Pass-1!"),
                status=UserStatus.ACTIVE,
                is_active=True,
            )
        )
        await db.commit()
    response = await _login(env)
    assert response.status_code == 302
    async with env.factory() as db:
        sessions = (await db.execute(select(UserSession))).scalars().all()
        assert len(sessions) == 1 and sessions[0].user_id == env.user.id
        assert sessions[0].authentication_methods == ["pwd"]
        assert sessions[0].authenticated_at is not None


async def test_bound_prelogin_rejects_forged_client(env):
    await env.redis.strict_set(
        "oauth:pre_login:one",
        json.dumps(
            {
                "client_id": "synthetic-map",
                "redirect_uri": "https://map.test/api/auth/callback",
            }
        ),
        ex=600,
    )
    async with env.factory() as db:
        with pytest.raises(HTTPException) as error:
            await login_client_context(db, env.redis, auth_request_id="one", client_id="other")
        assert error.value.status_code == 400


async def test_scoped_recovery_targets_passwordless_same_subject(env, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.password_hash = None
        db.add(
            User(
                email=user.email,
                password_hash=AuthService.hash_password(PASSWORD),
                status=UserStatus.ACTIVE,
                is_active=True,
            )
        )
        await db.commit()
    response = await env.http.post(
        "/api/v1/auth/password/forgot",
        json={
            "email": env.user.email,
            "client_id": "synthetic-map",
            "return_url": RETURN,
        },
    )
    assert response.status_code == 200, response.text
    async with env.factory() as db:
        reset = (await db.execute(select(PasswordReset))).scalar_one()
        assert reset.user_id == env.user.id
        token = reset.token
    response = await env.http.post(
        "/api/v1/auth/reset-password-form",
        data={
            "token": token,
            "new_password": PASSWORD,
            "confirm_password": PASSWORD,
        },
    )
    assert response.status_code == 303  # POST/redirect/GET (roadmap 1.1)
    response = await env.http.get(response.headers["location"])
    assert response.status_code == 200 and "Contraseña guardada" in response.text
    assert "https://map.test/api/auth/login" in response.text
    assert (await _login(env)).status_code == 302


@pytest.mark.parametrize("requirement", ["organization", "technical-role"])
async def test_required_unenrolled_has_no_session_until_factor_and_flow_is_one_use(
    env, requirement
):
    await _require(env, requirement)
    flow, data, response = await _flow(env)
    assert "style-src 'sha256-" in response.headers["content-security-policy"]
    assert "unsafe-inline" not in response.headers["content-security-policy"]
    assert response.headers["referrer-policy"] == "no-referrer"
    assert COOKIE + "=" in response.headers["set-cookie"]
    assert "Path=/" in response.headers["set-cookie"] and "Secure" in response.headers["set-cookie"]
    async with env.factory() as db:
        assert not (await db.execute(select(UserSession))).scalars().all()
    code = pyotp.TOTP(data["setup_secret"]).now()
    result = await env.http.post(
        "/api/v1/auth/factor/complete", data={"flow_id": flow, "code": code}
    )
    assert result.status_code == 200 and "códigos de recuperación" in result.text
    async with env.factory() as db:
        session = (await db.execute(select(UserSession))).scalar_one()
        assert session.user_id == env.user.id
        assert session.authentication_methods == ["pwd", "otp"]
        assert (
            int(
                session.authenticated_at.replace(
                    tzinfo=__import__("datetime").timezone.utc
                ).timestamp()
            )
            == data["auth_time"]
        )
        assert has_mfa_assurance(session_assurance(session))
    # One use: another browser (no binding cookie) cannot spend it again. The
    # same browser's repeat press is the replay window (tests below).
    env.http.cookies.clear()
    replay = await env.http.post(
        "/api/v1/auth/factor/complete", data={"flow_id": flow, "code": code}
    )
    assert replay.status_code in (400, 403)
    async with env.factory() as db:
        assert len((await db.execute(select(UserSession))).scalars().all()) == 1


async def test_flow_cannot_be_spent_in_another_browser(env):
    await _require(env)
    flow, data, _ = await _flow(env)
    env.http.cookies.clear()
    result = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": pyotp.TOTP(data["setup_secret"]).now()},
    )
    assert result.status_code == 403


async def test_membership_removed_during_continuation_is_refused(env):
    await _require(env)
    flow, data, _ = await _flow(env)
    async with env.factory() as db:
        member = (await db.execute(select(OrganizationMember))).scalar_one()
        member.status = "removed"
        await db.commit()
    result = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": pyotp.TOTP(data["setup_secret"]).now()},
    )
    assert result.status_code == 403


async def test_backup_spend_persists_across_sqlalchemy_sessions(env):
    from app.routers.v1.mfa import consume_backup_code, hash_backup_code

    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.mfa_backup_codes = [{"hash": hash_backup_code("ABCD-1234"), "used": False}]
        await db.commit()
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        assert consume_backup_code(user, "ABCD-1234")
        await db.commit()
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        assert not consume_backup_code(user, "ABCD-1234")


async def test_recent_assurance_requires_live_bound_session_and_not_refreshed_time(env):
    now = datetime.utcnow()
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        access, refresh, session = await AuthService.create_session(
            db,
            user,
            authentication_methods=["pwd", "otp"],
            authenticated_at=now - timedelta(seconds=30),
            mfa_verified_at=now - timedelta(seconds=20),
        )
        original = session_assurance(session)
        new_access, _ = await AuthService.refresh_tokens(db, refresh)
        claims = await AuthService.verify_token(new_access)
        assert {k: claims.get(k) for k in original} == original
        request = Request(
            {"type": "http", "headers": [(b"authorization", ("Bearer " + new_access).encode())]}
        )
        await require_recent_authentication(request, db, user, require_mfa=True)
        session.revoked = True
        await db.commit()
        with pytest.raises(HTTPException) as error:
            await require_recent_authentication(request, db, user, require_mfa=True)
        assert error.value.status_code == 401


async def test_optional_enrolled_user_is_challenged_even_with_legacy_flag_off(env):
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.mfa_enabled, user.mfa_secret = True, pyotp.random_base32()
        await db.commit()
    flow, data, _ = await _flow(env)
    assert data["setup_secret"] is None
    assert not data["methods"] == ["pwd", "otp"]


@pytest.mark.parametrize("requirement", ["organization", "technical-role"])
async def test_current_policy_blocks_refresh_of_weak_existing_session(env, requirement):
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        _, refresh, _ = await AuthService.create_session(
            db, user, authentication_methods=["pwd"], authenticated_at=datetime.utcnow()
        )
    await _require(env, requirement)
    async with env.factory() as db:
        assert await AuthService.refresh_tokens(db, refresh) is None


@pytest.mark.parametrize("requirement", ["organization", "technical-role"])
async def test_unpinned_platform_member_obeys_required_organization(env, requirement):
    from app.auth.authentication_assurance import user_requires_mfa

    await _require(env, requirement)
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.tenant_id = None
        await db.commit()
        assert await user_requires_mfa(db, user)


async def _oauth_code(env, monkeypatch):
    from app.routers.v1 import oauth_provider

    monkeypatch.setattr(oauth_provider.ConsentService, "has_consent", AsyncMock(return_value=True))
    response = await env.http.get(
        "/api/v1/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": "synthetic-map",
            "redirect_uri": "https://map.test/api/auth/callback",
            "scope": "openid profile email",
            "state": "synthetic-state",
            "code_challenge": "synthetic-challenge",
            "code_challenge_method": "S256",
        },
    )
    assert response.status_code == 302, response.text
    from urllib.parse import parse_qs, urlsplit

    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query.get("state") == ["synthetic-state"]
    assert query.get("code"), response.headers["location"]
    return query["code"][0]


@pytest.mark.parametrize("requirement", ["organization", "technical-role"])
async def test_mfa_oauth_does_not_loop_and_code_refresh_keep_same_session_proof(
    env, monkeypatch, requirement
):
    from app.routers.v1 import oauth_provider

    await _require(env, requirement)
    flow, data, _ = await _flow(env)
    response = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": pyotp.TOTP(data["setup_secret"]).now()},
    )
    assert response.status_code == 200
    code = await _oauth_code(env, monkeypatch)
    async with env.factory() as db:
        client = (await db.execute(select(OAuthClient))).scalar_one()
        # A real verifier is checked at /token; replace only the test's fixed
        # challenge with SHA256(verifier) in its already-issued synthetic record.
        record = await oauth_provider_shared._get_auth_code(code, env.redis)
        import base64

        verifier = "verifier-value-with-at-least-forty-three-characters"
        record["code_challenge"] = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        await oauth_provider_shared._store_auth_code(code, record, env.redis)
        tokens = await oauth_provider._handle_authorization_code_grant(
            code, "https://map.test/api/auth/callback", client, verifier, db, env.redis
        )
        claims = await AuthService.verify_token(tokens.access_token)
        assert claims["amr"] == ["pwd", "otp"]
        assert claims["auth_time"] == data["auth_time"]
        refreshed = await oauth_provider._handle_refresh_token_grant(
            tokens.refresh_token, client, db, env.redis
        )
        again = await AuthService.verify_token(refreshed.access_token)
        for key in ("sid", "amr", "auth_time", "mfa_time"):
            assert again[key] == claims[key]


async def test_a_sign_in_and_a_renewal_both_count_as_use_of_the_session(env, monkeypatch):
    """The session limit ends the least recently used session, so a client that
    renews through /oauth/token must not look unused since it signed in."""
    from datetime import datetime, timedelta

    from app.models import Session as UserSession
    from app.routers.v1 import oauth_provider

    assert (await _login(env)).status_code == 302
    code = await _oauth_code(env, monkeypatch)
    monkeypatch.setattr(oauth_provider_shared, "_verify_pkce", lambda *args: True)
    async with env.factory() as db:
        client = (await db.execute(select(OAuthClient))).scalar_one()

        async def last_use_is_now(issue):
            row = (await db.execute(select(UserSession))).scalar_one()
            row.last_activity, expires_at = datetime.utcnow() - timedelta(days=2), row.expires_at
            await db.commit()
            tokens = await issue()
            await db.rollback()  # anything the grant did not commit is gone
            await db.refresh(row)
            assert datetime.utcnow() - row.last_activity < timedelta(minutes=1)
            assert row.expires_at == expires_at
            return tokens

        tokens = await last_use_is_now(
            lambda: oauth_provider._handle_authorization_code_grant(
                code,
                "https://map.test/api/auth/callback",
                client,
                "synthetic-verifier",
                db,
                env.redis,
            )
        )
        await last_use_is_now(
            lambda: oauth_provider._handle_refresh_token_grant(
                tokens.refresh_token, client, db, env.redis
            )
        )


@pytest.mark.parametrize("requirement", ["organization", "technical-role"])
async def test_policy_change_between_authorize_and_token_refuses_weak_code(
    env, monkeypatch, requirement
):
    from app.routers.v1 import oauth_provider

    assert (await _login(env)).status_code == 302
    code = await _oauth_code(env, monkeypatch)
    await _require(env, requirement)
    monkeypatch.setattr(oauth_provider_shared, "_verify_pkce", lambda *args: True)
    async with env.factory() as db:
        client = (await db.execute(select(OAuthClient))).scalar_one()
        with pytest.raises(HTTPException) as error:
            await oauth_provider._handle_authorization_code_grant(
                code,
                "https://map.test/api/auth/callback",
                client,
                "synthetic-verifier",
                db,
                env.redis,
            )
        assert error.value.status_code == 400
        assert "multi-factor" in str(error.value.detail)


async def test_scoped_reset_page_and_policy_errors_are_spanish(env):
    response = await env.http.get(
        "/api/v1/auth/reset-password", params={"token": "synthetic-token", "ui_locales": "es"}
    )
    assert response.status_code == 200
    assert "Elige una contraseña nueva" in response.text and "Guardar contraseña" in response.text
    response = await env.http.post(
        "/api/v1/auth/reset-password-form",
        data={
            "token": "synthetic-token",
            "new_password": "Different-1!",
            "confirm_password": "Other-2!",
            "ui_locales": "es",
        },
    )
    assert response.status_code == 400 and "no coinciden" in response.text


async def test_disabling_optional_factor_revokes_previously_strong_sessions(env):
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.mfa_enabled, user.mfa_secret = True, pyotp.random_base32()
        secret = user.mfa_secret
        access, _, session = await AuthService.create_session(
            db,
            user,
            authentication_methods=["pwd", "otp"],
            authenticated_at=datetime.utcnow(),
            mfa_verified_at=datetime.utcnow(),
        )
        sid = session.id
    response = await env.http.post(
        "/api/v1/mfa/disable",
        json={"password": PASSWORD, "code": pyotp.TOTP(secret).now()},
        headers={"authorization": "Bearer " + access},
    )
    assert response.status_code == 200, response.text
    assert await AuthService.verify_token(access) is None
    async with env.factory() as db:
        session = await db.get(UserSession, sid)
        assert session.revoked and not session.is_active
        user = await db.get(User, env.user.id)
        assert not user.mfa_enabled and user.mfa_secret is None


async def test_hosted_password_recovery_link_retains_validated_client_context(env):
    response = await env.http.get(
        "/api/v1/auth/login",
        params={"client_id": "synthetic-map", "login_method": "password", "ui_locales": "es"},
    )
    assert response.status_code == 200
    assert "Crear o recuperar mi contraseña" in response.text
    assert "client_id=synthetic-map" in response.text
    assert "forgot-password?ui_locales=es&amp;client_id=synthetic-map" in response.text


@pytest.mark.parametrize("password", ["Strong-Password-7!" * 6, "Ä" * 36 + "Aa1!"])
def test_password_strength_rejects_bcrypt_truncation(password):
    assert not AuthService.validate_password_strength(password)[0]


async def test_factor_disable_locks_actor_before_reading_current_policy(monkeypatch):
    from unittest.mock import MagicMock

    import app.services.organization_authentication_policy as policy
    from app.routers.v1.mfa import MFADisableRequest, disable_mfa

    actor_id, org_id = uuid.uuid4(), uuid.uuid4()
    stale = SimpleNamespace(id=actor_id, tenant_id=org_id, mfa_enabled=True)
    refreshed = SimpleNamespace(id=actor_id, tenant_id=org_id, mfa_enabled=True)
    statements = []
    locked_result = MagicMock()
    locked_result.scalar_one.return_value = refreshed
    memberships_result = MagicMock()
    memberships_result.scalars.return_value.all.return_value = []

    async def execute(statement):
        statements.append(statement)
        return locked_result if len(statements) == 1 else memberships_result

    db = SimpleNamespace(execute=execute)

    async def requires(_db, _org):
        assert statements[0]._for_update_arg is not None
        assert statements[0].get_execution_options()["populate_existing"] is True
        assert len(statements) == 2  # actor lock, then the current membership read
        return True

    monkeypatch.setattr(policy, "organization_requires_mfa", requires)
    with pytest.raises(HTTPException) as error:
        await disable_mfa(
            MFADisableRequest(password=PASSWORD, code="123456"), current_user=stale, db=db
        )
    assert error.value.status_code == 403


async def test_factor_screen_names_escaped_actual_identity(env):
    await _require(env)
    _, _, response = await _flow(env)
    assert "Cuenta: <strong>" + env.user.email + "</strong>" in response.text


async def test_account_disabled_while_factor_is_pending_is_refused(env):
    await _require(env)
    flow, data, _ = await _flow(env)
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.is_active = False
        await db.commit()
    response = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={
            "flow_id": flow,
            "code": pyotp.TOTP(data["setup_secret"]).now(),
        },
    )
    assert response.status_code == 403
    async with env.factory() as db:
        assert not (await db.execute(select(UserSession))).scalars().all()


@pytest.mark.parametrize("channel", ["hosted", "json"])
async def test_technical_role_magic_link_never_mints_a_session_without_factor(env, channel):
    from app.models import MagicLink

    await _require(env, "technical-role")
    token = "synthetic-magic-token-never-emailed"
    async with env.factory() as db:
        db.add(
            MagicLink(
                user_id=env.user.id,
                email=env.user.email,
                token=token,
                redirect_url="https://map.test/api/auth/callback",
                expires_at=datetime.utcnow() + timedelta(minutes=15),
            )
        )
        await db.commit()
    if channel == "json":
        response = await env.http.post("/api/v1/auth/magic-link/verify", json={"token": token})
        assert response.status_code == 200
        assert response.json()["mfa_required"] is True
        assert response.json()["tokens"] is None
    else:
        await env.http.get("/api/v1/auth/magic-link/callback", params={"token": token})
        response = await env.http.post("/api/v1/auth/magic-link/callback", data={"token": token})
        assert response.status_code == 200
        match = re.search(r'name="flow_id" value="([^"]+)"', response.text)
        assert match
        flow_id = match.group(1)
        data = json.loads(await env.redis.strict_get("auth:factor:" + flow_id))
        assert data["methods"] == ["email"]
    async with env.factory() as db:
        assert not (await db.execute(select(UserSession))).scalars().all()
    if channel == "hosted":
        result = await env.http.post(
            "/api/v1/auth/factor/complete",
            data={"flow_id": flow_id, "code": pyotp.TOTP(data["setup_secret"]).now()},
        )
        assert result.status_code == 200
        async with env.factory() as db:
            session = (await db.execute(select(UserSession))).scalar_one()
            assert session.authentication_methods == ["email", "otp"]
            assert has_mfa_assurance(session_assurance(session))


async def test_technical_role_cannot_disable_factor_under_optional_team_policy(env):
    from app.routers.v1.mfa import MFADisableRequest, disable_mfa

    await _require(env, "technical-role")
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        with pytest.raises(HTTPException) as error:
            await disable_mfa(
                MFADisableRequest(password=PASSWORD, code="123456"), current_user=user, db=db
            )
        assert error.value.status_code == 403


@pytest.mark.parametrize("change", ["revoked", "inactive", "other-app", "other-org"])
async def test_role_requirement_is_live_and_scoped(env, change):
    from app.models.app_role import OrganizationMemberAppRole
    from app.services.organization_authentication_policy import member_requires_mfa

    await _require(env, "technical-role")
    async with env.factory() as db:
        assert await member_requires_mfa(db, env.user.id, env.org_id)
        grant = (await db.execute(select(OrganizationMemberAppRole))).scalar_one()
        if change == "revoked":
            grant.revoked_at = datetime.utcnow()
        if change == "other-app":
            grant.app = "another-app"
        if change == "inactive":
            member = (await db.execute(select(OrganizationMember))).scalar_one()
            member.status = "inactive"
        await db.commit()
        org_id = uuid.uuid4() if change == "other-org" else env.org_id
        assert not await member_requires_mfa(db, env.user.id, org_id)


async def test_technical_role_blocks_weak_sso_authorization(env, monkeypatch):
    from app.routers.v1 import oauth_provider

    assert (await _login(env)).status_code == 302
    await _require(env, "technical-role")
    monkeypatch.setattr(oauth_provider.ConsentService, "has_consent", AsyncMock(return_value=True))
    response = await env.http.get(
        "/api/v1/oauth/authorize",
        params={
            "response_type": "code",
            "client_id": "synthetic-map",
            "redirect_uri": "https://map.test/api/auth/callback",
            "scope": "openid",
            "state": "synthetic-state",
            "code_challenge": "synthetic-challenge",
            "code_challenge_method": "S256",
            "prompt": "none",
        },
    )
    assert response.status_code == 302
    assert "interaction_required" in response.headers["location"]
    assert "code=" not in response.headers["location"]


async def test_unreadable_role_requirement_is_not_optional(monkeypatch):
    from app.services import organization_authentication_policy as policy

    monkeypatch.setattr(policy, "organization_requires_mfa", AsyncMock(return_value=False))
    db = SimpleNamespace(execute=AsyncMock(side_effect=RuntimeError("synthetic read failure")))
    with pytest.raises(RuntimeError):
        await policy.member_requires_mfa(db, uuid.uuid4(), uuid.uuid4())


async def _registered_map_platform(env):
    async with env.factory() as db:
        client = (await db.execute(select(OAuthClient))).scalar_one()
        client.organization_id = None
        client.redirect_uris = [
            "https://map.creatumundo.mx/api/auth/callback",
            "https://ensayo-map.madfam.io/api/auth/callback",
        ]
        user = await db.get(User, env.user.id)
        user.tenant_id = None
        user.password_hash = None
        await db.commit()


@pytest.mark.parametrize("origin", ["https://map.creatumundo.mx", "https://ensayo-map.madfam.io"])
async def test_map_recovery_uses_neutral_intents_and_exact_reset_without_changing_native_pool(env, monkeypatch, origin):
    from app.models.email_send_audit import EmailSendAudit
    from app.routers.v1 import auth
    from app.services.email_send_audit import CORRELATION_HEADER

    await _registered_map_platform(env)
    monkeypatch.setattr(auth.settings, "EMAIL_ENABLED", True)
    bodies = []
    for email in [env.user.email, "unknown@example.com"]:
        response = await env.http.post("/api/v1/auth/password/forgot", json={
            "email": email, "client_id": "synthetic-map", "return_url": origin + "/api/auth/login",
        })
        assert response.status_code == 200, response.text
        bodies.append(response.json())
        identity = uuid.UUID(response.headers[CORRELATION_HEADER])
        async with env.factory() as db:
            audit = await db.get(EmailSendAudit, identity)
            assert audit.message_kind == "password_recovery"
            assert audit.provenance == "registered_map_recovery"
            if email == env.user.email:
                reset = await db.get(PasswordReset, audit.password_reset_id)
                assert reset.user_id == env.user.id
                assert env.mail.call_args.kwargs["mail_audit_id"] == str(identity)
            else:
                assert audit.state == "not_issued" and audit.password_reset_id is None
            client = (await db.execute(select(OAuthClient))).scalar_one()
            assert client.organization_id is None
    assert bodies[0] == bodies[1]
    env.mail.assert_awaited_once()


async def test_hosted_map_recovery_navigation_and_retry_remain_bound(env, monkeypatch):
    import html

    from app.routers.v1 import auth

    await _registered_map_platform(env)
    monkeypatch.setattr(auth.settings, "EMAIL_ENABLED", True)
    page = await env.http.get("/api/v1/auth/login", params={
        "client_id": "synthetic-map", "login_method": "password", "ui_locales": "es",
    })
    match = re.search(r'href="([^"]*forgot-password[^"]*)"', page.text)
    assert match, page.text
    form = await env.http.get(html.unescape(match.group(1)))
    hidden = {k: html.unescape(v) for k, v in re.findall(r'name="([^"]+)" value="([^"]*)"', form.text)}
    hidden["email"] = env.user.email
    response = await env.http.post("/api/v1/auth/forgot-password-form", data=hidden)
    assert response.status_code == 200, response.text
    assert "client_id=synthetic-map" in response.text
    env.mail.assert_awaited_once()
    assert env.mail.call_args.kwargs["mail_audit_id"]


@pytest.mark.parametrize("email", ["member@example.com", "unknown@example.com"])
async def test_map_recovery_audit_outage_fails_before_identity_lookup(env, monkeypatch, email):
    from app.auth import tenant_login_context
    from app.routers.v1 import auth

    await _registered_map_platform(env)
    lookup = AsyncMock()
    monkeypatch.setattr(tenant_login_context, "login_user", lookup)
    monkeypatch.setattr(auth_shared, "add_intent", AsyncMock(side_effect=RuntimeError("synthetic refusal")))
    response = await env.http.post("/api/v1/auth/password/forgot", json={
        "email": email, "client_id": "synthetic-map",
        "return_url": "https://map.creatumundo.mx/api/auth/login",
    })
    assert response.status_code == 503
    lookup.assert_not_awaited()
    env.mail.assert_not_awaited()


@pytest.mark.parametrize("unsafe", [
    "https://map.creatumundo.mx/\\outside",
    "https://map.creatumundo.mx/\napi/auth/login",
    "https://map.creatumundo.mx/\tapi/auth/login",
])
async def test_registered_map_recovery_refuses_controls_or_backslash_before_mail(env, unsafe):
    await _registered_map_platform(env)
    response = await env.http.post("/api/v1/auth/password/forgot", json={
        "email": env.user.email, "client_id": "synthetic-map", "return_url": unsafe,
    })
    assert response.status_code == 400
    env.mail.assert_not_awaited()


# --- Org-bound client resolving platform-pool members of its own organization ---


async def _as_platform_member(env, *, membership="active"):
    """Move the fixture identity to the platform pool (tenant_id IS NULL), the
    way staff are provisioned, keeping it a member of the client's org."""
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.tenant_id = None
        member = (await db.execute(select(OrganizationMember))).scalar_one()
        if membership is None:
            await db.delete(member)
        else:
            member.status = membership
        await db.commit()


async def _client(db):
    return (await db.execute(select(OAuthClient))).scalar_one()


async def test_login_user_prefers_tenant_pool_over_platform_member(env):
    platform_id = uuid.uuid4()
    async with env.factory() as db:
        db.add(
            User(
                id=platform_id,
                email=env.user.email,
                password_hash=AuthService.hash_password("Different-Pass-1!"),
                status=UserStatus.ACTIVE,
                is_active=True,
            )
        )
        db.add(
            OrganizationMember(
                user_id=platform_id, organization_id=env.org_id, role="member", status="active"
            )
        )
        await db.commit()
    async with env.factory() as db:
        user = await login_user(db, env.user.email, await _client(db))
        assert user.id == env.user.id and user.tenant_id == env.org_id


async def test_login_user_tenant_hit_without_membership_still_refused(env):
    async with env.factory() as db:
        member = (await db.execute(select(OrganizationMember))).scalar_one()
        member.status = "removed"
        await db.commit()
    async with env.factory() as db:
        with pytest.raises(HTTPException) as error:
            await login_user(db, env.user.email, await _client(db))
        assert error.value.status_code == 403


async def test_login_user_falls_back_to_active_platform_member(env):
    await _as_platform_member(env)
    async with env.factory() as db:
        user = await login_user(db, env.user.email, await _client(db))
        assert user is not None and user.id == env.user.id and user.tenant_id is None
        user = await login_user(db, env.user.email, await _client(db), active_only=True)
        assert user is not None and user.id == env.user.id


async def test_hosted_password_login_accepts_platform_member_of_bound_org(env):
    await _as_platform_member(env)
    response = await _login(env)
    assert response.status_code == 302, response.text
    async with env.factory() as db:
        session = (await db.execute(select(UserSession))).scalar_one()
        assert session.user_id == env.user.id


async def test_platform_member_completes_required_factor_for_bound_org(env):
    await _require(env)
    await _as_platform_member(env)
    flow, data, _ = await _flow(env)
    assert data["organization_id"] == str(env.org_id)
    result = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": pyotp.TOTP(data["setup_secret"]).now()},
    )
    assert result.status_code == 200, result.text
    async with env.factory() as db:
        session = (await db.execute(select(UserSession))).scalar_one()
        assert session.user_id == env.user.id
        assert session.authentication_methods == ["pwd", "otp"]


@pytest.mark.parametrize("membership", [None, "removed", "pending", "inactive"])
async def test_platform_user_without_active_membership_is_not_found(env, membership):
    await _as_platform_member(env, membership=membership)
    async with env.factory() as db:
        client = await _client(db)
        assert await login_user(db, env.user.email, client) is None
        assert await login_user(db, env.user.email, client, active_only=True) is None
        # Same answer as an address that exists nowhere.
        assert await login_user(db, "nobody@example.com", client) is None
    refused = await _login(env)
    unknown = await env.http.post(
        "/api/v1/auth/login-form",
        data={
            "email": "nobody@example.com",
            "password": PASSWORD,
            "client_id": "synthetic-map",
            "next": "/",
        },
    )
    assert refused.status_code == unknown.status_code == 401
    async with env.factory() as db:
        assert not (await db.execute(select(UserSession))).scalars().all()


async def test_platform_member_of_another_org_is_not_found(env):
    await _as_platform_member(env, membership=None)
    other_org = uuid.uuid4()
    async with env.factory() as db:
        db.add(Organization(id=other_org, name="Other org", slug="other", owner_id=env.user.id))
        db.add(
            OrganizationMember(
                user_id=env.user.id, organization_id=other_org, role="owner", status="active"
            )
        )
        await db.commit()
    async with env.factory() as db:
        assert await login_user(db, env.user.email, await _client(db)) is None


async def test_inactive_platform_member_respects_active_only(env):
    await _as_platform_member(env)
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.status = UserStatus.SUSPENDED
        await db.commit()
    async with env.factory() as db:
        client = await _client(db)
        assert await login_user(db, env.user.email, client, active_only=True) is None
        found = await login_user(db, env.user.email, client)
        assert found is not None and found.status == UserStatus.SUSPENDED
    response = await _login(env)
    assert response.status_code == 401


async def test_bound_client_never_falls_back_to_other_tenant_pools(env):
    await _as_platform_member(env, membership=None)
    other_org = uuid.uuid4()
    async with env.factory() as db:
        user = await db.get(User, env.user.id)
        user.tenant_id = other_org
        db.add(Organization(id=other_org, name="Other org", slug="other", owner_id=env.user.id))
        # Even an active membership in the client's org does not pull an
        # identity out of another tenant's pool.
        db.add(
            OrganizationMember(
                user_id=env.user.id, organization_id=env.org_id, role="owner", status="active"
            )
        )
        await db.commit()
    async with env.factory() as db:
        assert await login_user(db, env.user.email, await _client(db)) is None


async def test_unbound_client_resolves_platform_pool_only(env):
    platform_id = uuid.uuid4()
    async with env.factory() as db:
        db.add(
            User(
                id=platform_id,
                email="staff@example.com",
                status=UserStatus.ACTIVE,
                is_active=True,
            )
        )
        await db.commit()
    unbound = SimpleNamespace(organization_id=None)
    async with env.factory() as db:
        for client in (None, unbound):
            # The tenant-pool fixture identity is invisible without a bound client.
            assert await login_user(db, env.user.email, client) is None
            user = await login_user(db, "staff@example.com", client)
            assert user is not None and user.id == platform_id


async def test_scoped_recovery_reaches_platform_member_of_bound_org(env, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    await _as_platform_member(env)
    response = await env.http.post(
        "/api/v1/auth/password/forgot",
        json={"email": env.user.email, "client_id": "synthetic-map", "return_url": RETURN},
    )
    assert response.status_code == 200, response.text
    async with env.factory() as db:
        reset = (await db.execute(select(PasswordReset))).scalar_one()
        assert reset.user_id == env.user.id


async def test_scoped_recovery_ignores_platform_user_without_membership(env, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    await _as_platform_member(env, membership="removed")
    response = await env.http.post(
        "/api/v1/auth/password/forgot",
        json={"email": env.user.email, "client_id": "synthetic-map", "return_url": RETURN},
    )
    assert response.status_code == 200, response.text
    async with env.factory() as db:
        assert not (await db.execute(select(PasswordReset))).scalars().all()
    env.mail.assert_not_awaited()


# --- Replay safety (roadmap 1.1 / 1.2, after the 2026-11-19 double submit) ----

NAVIGATE = {"accept": "text/html", "sec-fetch-mode": "navigate"}


async def _sessions(env):
    async with env.factory() as db:
        return (await db.execute(select(UserSession))).scalars().all()


async def _failed_attempts(env):
    async with env.factory() as db:
        return (await db.get(User, env.user.id)).failed_login_attempts or 0


async def test_factor_double_submit_from_the_same_browser_lands_in_the_app(env):
    await _require(env)
    flow, data, _ = await _flow(env)
    code = pyotp.TOTP(data["setup_secret"]).now()
    first = await env.http.post(
        "/api/v1/auth/factor/complete", data={"flow_id": flow, "code": code}
    )
    assert first.status_code == 200 and "códigos de recuperación" in first.text
    # The second press (its first answer was never seen): same flow, same code.
    second = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": code},
        headers=NAVIGATE,
    )
    assert second.status_code == 303, second.text
    assert not second.headers["location"].startswith("/api/v1/auth/error")
    assert "códigos de recuperación" not in second.text  # never shown twice
    cookies = second.headers.get_list("set-cookie")
    assert any(c.startswith("janua_access_token=") for c in cookies)
    sessions = await _sessions(env)
    assert len(sessions) == 2 and {s.user_id for s in sessions} == {env.user.id}
    assert all(has_mfa_assurance(session_assurance(s)) for s in sessions)
    assert await _failed_attempts(env) == 0


async def test_factor_replay_from_another_browser_gets_the_page(env):
    await _require(env)
    flow, data, _ = await _flow(env)
    code = pyotp.TOTP(data["setup_secret"]).now()
    assert (
        await env.http.post("/api/v1/auth/factor/complete", data={"flow_id": flow, "code": code})
    ).status_code == 200
    env.http.cookies.clear()
    env.http.cookies.set(COOKIE, "another-browser-binding-value", domain="test")
    replay = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": code},
        headers=NAVIGATE,
    )
    assert replay.status_code == 303
    assert replay.headers["location"].startswith("/api/v1/auth/error?reason=factor_expired")
    assert len(await _sessions(env)) == 1


async def test_factor_replay_after_the_window_gets_the_page(env):
    from app.auth.hosted_replay import _key

    await _require(env)
    flow, data, _ = await _flow(env)
    code = pyotp.TOTP(data["setup_secret"]).now()
    assert (
        await env.http.post("/api/v1/auth/factor/complete", data={"flow_id": flow, "code": code})
    ).status_code == 200
    await env.redis.strict_delete(_key("factor", flow))  # the grant's TTL ran out
    replay = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": code},
        headers=NAVIGATE,
    )
    assert replay.status_code == 303
    assert "reason=factor_expired" in replay.headers["location"]
    assert len(await _sessions(env)) == 1


async def test_a_press_that_waited_on_the_lock_replays_without_spending_a_code(env):
    """The second of two concurrent presses: in PostgreSQL it waits on the user
    row lock until the first commits, then finds the claim and the grant. Here
    that moment is set up directly: the flow is still stored, the claim and the
    grant exist, and the code it carries is not valid any more."""
    from app.auth.hosted_replay import grant_replay

    await _require(env)
    flow, data, _ = await _flow(env)
    await env.redis.strict_set("auth:factor:used:" + flow, "1", ex=600)
    await grant_replay(
        env.redis,
        "factor",
        flow,
        binding_hash=data["binding"],
        payload={
            "user_id": str(env.user.id),
            "methods": ["pwd", "otp"],
            "auth_time": data["auth_time"],
            "mfa_verified_at": data["auth_time"],
            "auth_request_id": None,
            "client_id": "synthetic-map",
            "next": "/",
            "audience": None,
        },
    )
    response = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": "000000"},
        headers=NAVIGATE,
    )
    assert response.status_code == 303, response.text
    assert not response.headers["location"].startswith("/api/v1/auth/error")
    assert len(await _sessions(env)) == 1
    assert await _failed_attempts(env) == 0


async def test_a_failure_before_the_commit_leaves_the_flow_usable(env, monkeypatch):
    from app.auth.hosted_replay import _key

    await _require(env)
    flow, data, _ = await _flow(env)
    totp = pyotp.TOTP(data["setup_secret"])
    real_create_session = AuthService.create_session
    calls = {"n": 0}

    async def failing_once(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("synthetic failure before commit")
        return await real_create_session(*args, **kwargs)

    monkeypatch.setattr(AuthService, "create_session", staticmethod(failing_once))
    failed = await env.http.post(
        "/api/v1/auth/factor/complete", data={"flow_id": flow, "code": totp.now()}
    )
    assert failed.status_code == 500  # ErrorHandlingMiddleware's answer
    # Not consumed: no claim, nothing to replay.
    assert not await env.redis.strict_exists("auth:factor:used:" + flow)
    assert await env.redis.strict_get(_key("factor", flow)) is None
    # The next code (the next time step) completes the same flow.
    retry = await env.http.post(
        "/api/v1/auth/factor/complete",
        data={"flow_id": flow, "code": totp.at(int(__import__("time").time()) + 30)},
    )
    assert retry.status_code == 200 and "códigos de recuperación" in retry.text
    assert len(await _sessions(env)) == 1
