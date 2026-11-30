"""Hosted organization creation with a validated return (owner ruling V14).

`GET|POST /api/v1/auth/organization/new` lets a signed-in person with no
organization create one and go back to the product that sent them. These run
the real app against SQLite and an in-memory Redis. Only the browser-session
resolution is replaced (by a cookie naming a seeded user), so CSRF, the origin
check, return validation, creation, audit and the replay window run for real.

Synthetic data only: example.test hosts, generated ids, no real client.
"""

from __future__ import annotations

import re
import uuid
from html import unescape
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import fakeredis.aioredis
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.auth import hosted_organization
from app.auth.hosted_errors import is_hosted_route
from app.auth.hosted_replay import BROWSER_COOKIE
from app.core.redis_circuit_breaker import ResilientRedisClient
from app.database import get_db
from app.models import (
    AuditLog,
    Base,
    OAuthClient,
    Organization,
    OrganizationMember,
    User,
    UserStatus,
)
from app.services import organization_creation
from app.services.org_claims_service import get_user_org_claims

pytestmark = pytest.mark.asyncio

ROUTE = "/api/v1/auth/organization/new"
CLIENT = "synthetic-checkout"
RETURN = "https://pay.example.test/checkout/organization-ready"
OTHER_RETURN = "https://pay.example.test/api/auth/callback"
NAVIGATE = {"accept": "text/html", "sec-fetch-mode": "navigate"}
SAME_ORIGIN = {**NAVIGATE, "origin": "https://test"}
SESSION_COOKIE = "synthetic_test_session"


@pytest_asyncio.fixture
async def env(monkeypatch):
    from app.core.database import get_db as core_get_db
    from app.main import app
    from app.routers.v1 import oauth_provider_shared

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    redis = ResilientRedisClient(fakeredis.aioredis.FakeRedis(decode_responses=True))

    async def get_session():
        async with factory() as db:
            yield db

    async def resolve(request, db):
        # Stands in for the hosted/estate session cookies: who the person is.
        raw = request.cookies.get(SESSION_COOKIE)
        if not raw:
            return None
        return await db.get(User, uuid.UUID(raw))

    monkeypatch.setattr(hosted_organization, "get_redis", AsyncMock(return_value=redis))
    monkeypatch.setattr(oauth_provider_shared, "get_user_from_cookie_or_header", resolve)
    previous = dict(app.dependency_overrides)
    for key in (get_db, core_get_db):
        app.dependency_overrides[key] = get_session

    ids = SimpleNamespace(
        admin=uuid.uuid4(),
        buyer=uuid.uuid4(),
        other=uuid.uuid4(),
        member=uuid.uuid4(),
        unverified=uuid.uuid4(),
        tenant=uuid.uuid4(),
        existing_org=uuid.uuid4(),
    )
    async with factory() as db:

        def person(user_id, email, **extra):
            fields = {
                "id": user_id,
                "email": email,
                "email_verified": True,
                "status": UserStatus.ACTIVE,
                "is_active": True,
            }
            fields.update(extra)
            db.add(User(**fields))

        person(ids.admin, "operator@example.test", is_admin=True)
        person(ids.buyer, "buyer@example.test")
        person(ids.other, "other@example.test")
        person(ids.member, "member@example.test")
        person(ids.unverified, "new@example.test", email_verified=False)
        db.add(
            Organization(id=ids.existing_org, name="Existing", slug="existing", owner_id=ids.member)
        )
        db.add(
            OrganizationMember(
                user_id=ids.member, organization_id=ids.existing_org, role="admin", status="active"
            )
        )
        db.add(Organization(id=ids.tenant, name="Tenant", slug="tenant", owner_id=ids.admin))

        def client(client_id, *, created_by, organization_id=None, is_active=True, uris=None):
            db.add(
                OAuthClient(
                    client_id=client_id,
                    name="Synthetic Pay" if client_id == CLIENT else client_id,
                    organization_id=organization_id,
                    created_by=created_by,
                    client_secret_hash="not-a-real-secret",
                    client_secret_prefix="synthetic",
                    redirect_uris=uris if uris is not None else [OTHER_RETURN, RETURN],
                    is_active=is_active,
                    is_confidential=True,
                )
            )

        client(CLIENT, created_by=ids.admin)
        client("synthetic-inactive", created_by=ids.admin, is_active=False)
        client("synthetic-tenant", created_by=ids.admin, organization_id=ids.tenant)
        client("synthetic-self-registered", created_by=ids.buyer)
        client("synthetic-loopback", created_by=ids.admin, uris=["http://localhost:3000/cb"])
        client("synthetic-plain-http", created_by=ids.admin, uris=["http://pay.example.test/cb"])
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as http:
        yield SimpleNamespace(http=http, redis=redis, factory=factory, ids=ids)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous)
    await engine.dispose()


def _params(**overrides):
    params = {"client_id": CLIENT, "return_to": RETURN, "state": "chk_123"}
    params.update(overrides)
    return {k: v for k, v in params.items() if v is not None}


def _sign_in(env, user_id):
    env.http.cookies.set(SESSION_COOKIE, str(user_id))


async def _form(env, user_id, **overrides):
    """GET the form as `user_id`; returns (response, hidden fields)."""
    _sign_in(env, user_id)
    page = await env.http.get(ROUTE, params=_params(**overrides), headers=NAVIGATE)
    assert page.status_code == 200, page.text
    fields = {
        name: unescape(value)
        for name, value in re.findall(r'name="([a-z_]+)" value="([^"]*)"', page.text)
    }
    browser = page.cookies.get(BROWSER_COOKIE)
    if browser:
        env.http.cookies.set(BROWSER_COOKIE, browser)
    return page, fields


async def _org_count(env):
    async with env.factory() as db:
        return (await db.execute(select(func.count(Organization.id)))).scalar_one()


def _assert_invalid_link(response):
    assert response.status_code == 400, response.text
    assert "location" not in response.headers
    assert (
        "This link can&#x27;t be used" in response.text
        or "This link can't be used" in response.text
    )
    assert "<a href" not in response.text  # nothing to follow
    assert response.headers["cache-control"] == "no-store"


# --- Happy path ---------------------------------------------------------------


async def test_create_and_return_happy_path(env):
    page, fields = await _form(env, env.ids.buyer, ui_locales="es-MX")
    assert '<html lang="es-MX">' in page.text
    assert "Crea tu organización" in page.text
    assert "Synthetic Pay" in page.text
    assert fields["return_to"] == RETURN and fields["client_id"] == CLIENT
    assert fields["state"] == "chk_123" and fields["ui_locales"] == "es"
    assert "default-src 'none'" in page.headers["content-security-policy"]
    cancel = unescape(re.search(r'href="([^"]+)"', page.text).group(1))
    assert cancel.startswith(RETURN + "?")
    assert parse_qs(urlsplit(cancel).query)["organization_status"] == ["cancelled"]

    response = await env.http.post(
        ROUTE, data={**fields, "name": "Café Niño S.A."}, headers=SAME_ORIGIN
    )
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    assert location.startswith(RETURN + "?")
    query = parse_qs(urlsplit(location).query)
    assert query["organization_status"] == ["created"]
    assert query["state"] == ["chk_123"]
    assert "iss" in query
    # Nothing that grants anything travels in the URL.
    assert set(query) == {"organization_status", "state", "iss"}

    async with env.factory() as db:
        org = (
            await db.execute(select(Organization).where(Organization.name == "Café Niño S.A."))
        ).scalar_one()
        assert org.slug == "cafe-nino-s-a"
        assert str(org.owner_id) == str(env.ids.buyer)
        member = (
            await db.execute(
                select(OrganizationMember).where(OrganizationMember.organization_id == org.id)
            )
        ).scalar_one()
        assert (member.role, member.status) == ("admin", "active")
        audit = (
            await db.execute(select(AuditLog).where(AuditLog.action == "org.create"))
        ).scalar_one()
        assert str(audit.resource_id) == str(org.id)
        assert str(audit.user_id) == str(env.ids.buyer)
        assert audit.details["client_id"] == CLIENT
        assert "buyer@example.test" not in str(audit.details)
        # What the caller's fresh token (refresh or authorize) will carry.
        buyer = await db.get(User, env.ids.buyer)
        claims = await get_user_org_claims(buyer, db)
        assert claims["org_id"] == str(org.id)


async def test_second_press_from_the_same_browser_lands_where_the_first_went(env):
    _, fields = await _form(env, env.ids.buyer)
    first = await env.http.post(ROUTE, data={**fields, "name": "Acme"}, headers=SAME_ORIGIN)
    second = await env.http.post(ROUTE, data={**fields, "name": "Acme"}, headers=SAME_ORIGIN)
    assert first.status_code == second.status_code == 303
    assert first.headers["location"] == second.headers["location"]
    assert await _org_count(env) == 3  # seeded two + one created


async def test_a_taken_slug_gets_a_suffix(env):
    _, fields = await _form(env, env.ids.buyer)
    response = await env.http.post(ROUTE, data={**fields, "name": "Existing"}, headers=SAME_ORIGIN)
    assert response.status_code == 303
    async with env.factory() as db:
        slugs = (
            (await db.execute(select(Organization.slug).where(Organization.name == "Existing")))
            .scalars()
            .all()
        )
    assert len(slugs) == 2
    assert any(re.fullmatch(r"existing-[0-9a-f]{4}", s) for s in slugs)


async def test_english_is_the_default(env):
    page, fields = await _form(env, env.ids.buyer)
    assert '<html lang="en">' in page.text
    assert "Create your organization" in page.text
    assert "ui_locales" not in fields


async def test_loopback_http_return_is_accepted(env):
    page, _ = await _form(
        env, env.ids.buyer, client_id="synthetic-loopback", return_to="http://localhost:3000/cb"
    )
    assert "Create your organization" in page.text


# --- Open-redirect attempts ---------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"return_to": "https://evil.example.test/checkout/organization-ready"},  # other host
        {"return_to": "https://pay.example.test.evil.test/checkout/organization-ready"},
        {"return_to": "https://pay.example.test@evil.test/checkout/organization-ready"},  # userinfo
        {"return_to": "//evil.test/checkout/organization-ready"},  # scheme-relative
        {"return_to": "javascript:alert(1)//pay.example.test/checkout"},
        {"return_to": "data:text/html,<script>alert(1)</script>"},
        {"return_to": "http://pay.example.test/checkout/organization-ready"},  # downgrade
        {"return_to": "HTTPS://pay.example.test/checkout/organization-ready"},  # not byte-equal
        {"return_to": RETURN + "/../../evil"},  # path traversal
        {"return_to": "https://pay.example.test/checkout/../evil"},
        {"return_to": "https://pay.example.test/checkout/%2e%2e/evil"},
        {"return_to": RETURN + "/"},  # trailing-slash variant
        {"return_to": RETURN + "?next=https://evil.test"},  # appended query
        {"return_to": RETURN + "#frag"},
        {"return_to": "https:\\\\evil.test\\checkout"},  # backslashes
        {"return_to": RETURN.replace("pay.", "pay.\t")},  # control char
        {"return_to": ""},
        {"return_to": None},
        {"client_id": None},
        {"client_id": "no-such-client"},  # unregistered client
        {"client_id": "synthetic-inactive"},
        {"client_id": "synthetic-tenant"},  # bound to an organization
        {"client_id": "synthetic-self-registered"},  # not registered by a platform admin
        {"client_id": "synthetic-plain-http", "return_to": "http://pay.example.test/cb"},
        {"client_id": "bad client id"},
        {"state": "has spaces & <tags>"},
    ],
)
async def test_untrusted_return_is_refused_with_a_page(env, overrides):
    _sign_in(env, env.ids.buyer)
    response = await env.http.get(ROUTE, params=_params(**overrides), headers=NAVIGATE)
    _assert_invalid_link(response)
    assert "evil" not in response.text


async def test_unregistered_return_is_refused_on_post_too(env):
    _, fields = await _form(env, env.ids.buyer)
    response = await env.http.post(
        ROUTE,
        data={**fields, "return_to": "https://evil.example.test/x", "name": "Acme"},
        headers=SAME_ORIGIN,
    )
    _assert_invalid_link(response)
    assert await _org_count(env) == 2


# --- Who may create -----------------------------------------------------------


async def test_unauthenticated_get_goes_to_sign_in_and_back(env):
    response = await env.http.get(ROUTE, params=_params(ui_locales="es"), headers=NAVIGATE)
    assert response.status_code == 303
    location = urlsplit(response.headers["location"])
    assert location.path == "/api/v1/auth/login"
    query = parse_qs(location.query)
    assert query["ui_locales"] == ["es"]
    [next_url] = query["next"]
    assert next_url.startswith(ROUTE + "?")
    assert parse_qs(urlsplit(next_url).query)["return_to"] == [RETURN]


async def test_unauthenticated_get_with_a_bad_return_never_redirects(env):
    response = await env.http.get(
        ROUTE, params=_params(return_to="https://evil.test/"), headers=NAVIGATE
    )
    _assert_invalid_link(response)


async def test_unauthenticated_post_creates_nothing(env):
    _, fields = await _form(env, env.ids.buyer)
    env.http.cookies.delete(SESSION_COOKIE)
    response = await env.http.post(ROUTE, data={**fields, "name": "Acme"}, headers=SAME_ORIGIN)
    assert response.status_code == 401
    assert "Your session ended" in response.text
    assert await _org_count(env) == 2


async def test_a_person_who_already_has_an_organization_gets_no_second_one(env):
    _sign_in(env, env.ids.member)
    page = await env.http.get(ROUTE, params=_params(), headers=NAVIGATE)
    assert page.status_code == 200
    assert "You already belong to an organization" in page.text
    assert 'name="csrf_token"' not in page.text
    follow = unescape(re.search(r'href="([^"]+)"', page.text).group(1))
    assert parse_qs(urlsplit(follow).query)["organization_status"] == ["existing"]

    # A form opened before the membership existed still creates nothing.
    token = await hosted_organization._issue_csrf(env.redis, str(env.ids.member), _target_stub())
    response = await env.http.post(
        ROUTE,
        data={"csrf_token": token, "client_id": CLIENT, "return_to": RETURN, "name": "Second"},
        headers=SAME_ORIGIN,
    )
    assert response.status_code == 200
    assert "You already belong to an organization" in response.text
    assert await _org_count(env) == 2


async def test_unverified_email_is_asked_to_verify_first(env, monkeypatch):
    monkeypatch.setattr(hosted_organization.settings, "REQUIRE_EMAIL_VERIFICATION", True)
    _sign_in(env, env.ids.unverified)
    page = await env.http.get(ROUTE, params=_params(), headers=NAVIGATE)
    assert page.status_code == 403
    assert "Confirm your email first" in page.text
    assert 'name="csrf_token"' not in page.text


# --- CSRF ---------------------------------------------------------------------


async def test_wrong_csrf_token_is_refused(env):
    _, fields = await _form(env, env.ids.buyer)
    response = await env.http.post(
        ROUTE, data={**fields, "csrf_token": "x" * 43, "name": "Acme"}, headers=SAME_ORIGIN
    )
    assert response.status_code == 403
    assert "This form expired" in response.text
    assert await _org_count(env) == 2


async def test_missing_csrf_token_is_refused(env):
    _, fields = await _form(env, env.ids.buyer)
    fields.pop("csrf_token")
    response = await env.http.post(ROUTE, data={**fields, "name": "Acme"}, headers=SAME_ORIGIN)
    assert response.status_code == 403
    assert await _org_count(env) == 2


async def test_csrf_token_of_another_person_is_refused(env):
    _, fields = await _form(env, env.ids.buyer)
    _sign_in(env, env.ids.other)
    response = await env.http.post(ROUTE, data={**fields, "name": "Acme"}, headers=SAME_ORIGIN)
    assert response.status_code == 403
    assert await _org_count(env) == 2


async def test_csrf_token_is_bound_to_its_return(env):
    _, fields = await _form(env, env.ids.buyer)
    response = await env.http.post(
        ROUTE, data={**fields, "return_to": OTHER_RETURN, "name": "Acme"}, headers=SAME_ORIGIN
    )
    assert response.status_code == 403
    assert await _org_count(env) == 2


@pytest.mark.parametrize("origin", [None, "https://evil.test", "null"])
async def test_cross_origin_post_is_refused(env, origin):
    _, fields = await _form(env, env.ids.buyer)
    headers = dict(NAVIGATE)
    if origin:
        headers["origin"] = origin
    response = await env.http.post(ROUTE, data={**fields, "name": "Acme"}, headers=headers)
    assert response.status_code == 403
    assert await _org_count(env) == 2


async def test_a_creation_already_running_for_the_person_creates_nothing(env):
    _, fields = await _form(env, env.ids.buyer)
    await env.redis.strict_set(
        hosted_organization.CREATE_LOCK_PREFIX + str(env.ids.buyer), "1", ex=30
    )
    response = await env.http.post(ROUTE, data={**fields, "name": "Acme"}, headers=SAME_ORIGIN)
    assert response.status_code == 403
    assert "organization_create_in_progress" in response.text
    assert await _org_count(env) == 2


# --- Validation ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("", "Enter the organization&#x27;s name."),
        ("   ", "Enter the organization&#x27;s name."),
        ("!!!", "Use at least one letter or number in the name."),
        ("x" * 201, "Use at most 200 characters."),
    ],
)
async def test_invalid_names_re_render_the_form(env, name, message):
    _, fields = await _form(env, env.ids.buyer)
    response = await env.http.post(ROUTE, data={**fields, "name": name}, headers=SAME_ORIGIN)
    assert response.status_code == 422
    assert message.replace("&#x27;", "'") in unescape(response.text)
    assert 'name="csrf_token"' in response.text  # a fresh token to try again
    assert await _org_count(env) == 2


# --- Wiring -------------------------------------------------------------------


def test_route_is_a_hosted_route():
    assert is_hosted_route(ROUTE)


def test_rate_limits_are_declared():
    import inspect

    source = inspect.getsource(hosted_organization)
    assert '@limiter.limit("5/minute")\nasync def organization_new_submit' in source
    assert '@limiter.limit("20/minute")\nasync def organization_new_page' in source


def test_slug_from_name():
    assert organization_creation.slug_from_name("Café Niño") == "cafe-nino"
    assert organization_creation.slug_from_name("  --Acme, Inc.--  ") == "acme-inc"
    assert organization_creation.slug_from_name("日本") == ""
    assert len(organization_creation.slug_from_name("a" * 300)) == 100


def _target_stub():
    return SimpleNamespace(client_id=CLIENT, return_to=RETURN)
