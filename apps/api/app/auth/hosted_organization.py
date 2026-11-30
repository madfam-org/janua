"""Hosted «create your organization» page with a validated return to the caller.

``GET  /api/v1/auth/organization/new?client_id=…&return_to=…[&state=…][&ui_locales=es]``
``POST /api/v1/auth/organization/new`` (the form)

Owner ruling V14 (2026-11-15): checkout requires the buyer to create or pick an
organization before paying, and only the identity service creates
organizations. A product whose signed-in person has no organization sends the
browser here; Janua creates the organization with the same writer as
``POST /api/v1/organizations`` (the creator is its active ``admin``) and sends
the browser back. Sequence and caller contract:
``docs/guides/ECOSYSTEM_INTEGRATION.md#a-person-with-no-organization``.

THE RETURN IS NEVER AN OPEN REDIRECT. ``return_to`` must be, byte for byte, one
of the ``redirect_uris`` registered on the OAuth client named by ``client_id``,
and also pass the same normalized check ``/oauth/authorize`` applies
(``validate_oauth_redirect_uri``). The client must be active, registered by a
platform admin (first-party provisioning) and not bound to an organization.
``return_to`` must be ``https`` (``http`` only on a loopback host), carry no
user info and no fragment. Anything else gets the «this link can't be used»
page, with no link to follow.

NOTHING THAT GRANTS ANYTHING IS IN THE RETURN. The browser comes back with
``organization_status`` (``created``, ``existing``, ``cancelled`` or
``email_verification_required``), the caller's ``state`` echoed, and ``iss``.
No token, no organization id. The caller learns the organization from a fresh
token (refresh grant or a new authorize), whose ``org_id`` claim now names it.

Who: a signed-in person (`get_user_from_cookie_or_header`, the browser
session of ``/oauth/authorize``) with an ACTIVE account, a verified email when
``REQUIRE_EMAIL_VERIFICATION`` is on (no grace period here), the second factor
when ``user_requires_mfa`` says so (as at authorize), and NO active
membership anywhere. The client must also be an interactive one
(``authorization_code`` in its ``grant_types``). A person who already has one gets «you already belong to
an organization» and a link back (``organization_status=existing``): a second
active membership would drop ``org_id`` from their tokens (see
``org_claims_service``), so this page never creates one.

Form safety: a single-use CSRF token bound to the person AND to the validated
``client_id``/``return_to`` (10 min, Redis), a same-origin check on the POST,
``5/minute`` per client IP like the hosted login form, and a 120 s same-browser
replay so a second press lands where the first went (`hosted_replay`). Two
tabs cannot create two: the creation locks the person's ``users`` row and
re-checks memberships under it (a 30 s Redis lock answers the second tab
early). The form page sends no ``Referrer-Policy`` of its own, so the
middleware's ``strict-origin-when-cross-origin`` applies and the browser's
POST carries the ``Origin`` the same-origin check needs (``no-referrer`` would
make it ``null``, which is refused). The
creation and its ``org.create`` ``audit_logs`` row share one commit.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from typing import Optional
from urllib.parse import urlencode, urlsplit

import structlog
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.auth import hosted_organization_pages as pages
from app.auth.hosted_locale import DEFAULT_HOSTED_LOCALE, UI_LOCALES_PARAM, page_locale
from app.auth.hosted_replay import (
    browser_binding_hash,
    ensure_browser_cookie,
    grant_replay,
    revoke_replay,
    update_replay,
    wait_for_replay,
)
from app.config import settings
from app.core.redis import get_redis
from app.core.url_security import validate_oauth_redirect_uri
from app.database import get_db
from app.models import OAuthClient, User, UserStatus
from app.routers.v1.auth_shared import limiter
from app.services import organization_creation

logger = structlog.get_logger()

#: Included by the /auth router (app/routers/v1/auth.py).
router = APIRouter()

ROUTE = pages.FORM_PATH
#: The path on the /auth router (prefix /api/v1/auth).
_PATH = "/organization/new"
CSRF_PREFIX = "auth:org_create:csrf:"
CSRF_TTL = 600
REPLAY_KIND = "org_create"
CREATE_LOCK_PREFIX = "auth:org_create:lock:"
CREATE_LOCK_TTL = 30
#: A sign-in younger than this goes straight to the second-factor form (as at authorize).
MFA_FRESH_SECONDS = 300
RETURN_STATUS_PARAM = "organization_status"

_CLIENT_ID = re.compile(r"[A-Za-z0-9._:~-]{1,255}")
_STATE = re.compile(r"[A-Za-z0-9._~-]{1,256}")
_RETURN_MAX = 2048
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
_FORBIDDEN_CHARS = re.compile(r"[\s\\\x00-\x1f\x7f]")


class ReturnTarget:
    """A ``return_to`` proven to be a registered redirect URI of a client.

    Holds plain strings, not the ORM row: a rollback after a failed creation
    expires every row of the session, and the page must still render.
    """

    def __init__(self, client: OAuthClient, return_to: str, state: Optional[str]):
        self.client_id = str(client.client_id)
        self.app_name = str(client.name or client.client_id)
        self.return_to = return_to
        self.state = state

    def url(self, status: str) -> str:
        """The return URL: the registered URI plus status, ``state`` and ``iss``."""
        from app.routers.v1 import oauth_provider_shared as _ops

        params = {RETURN_STATUS_PARAM: status}
        if self.state:
            params["state"] = self.state
        return _ops._build_safe_callback_url(self.return_to, params, client_validated=True)


def _shape_ok(return_to: str) -> bool:
    """https (http only on loopback), a host, no user info, no fragment, no
    whitespace, control characters or backslashes anywhere."""
    if _FORBIDDEN_CHARS.search(return_to):
        return False
    try:
        parts = urlsplit(return_to)
        host = parts.hostname
    except ValueError:
        return False
    if not host or "@" in parts.netloc or parts.fragment or "#" in return_to:
        return False
    if parts.scheme == "https":
        return True
    return parts.scheme == "http" and host in _LOOPBACK_HOSTS


async def resolve_return_target(
    db, client_id: Optional[str], return_to: Optional[str], state: Optional[str]
) -> tuple[Optional[ReturnTarget], str]:
    """``(target, "ok")`` or ``(None, reason)``; reason is a log-safe code."""
    from app.routers.v1 import oauth_provider_shared as _ops

    if not isinstance(client_id, str) or not _CLIENT_ID.fullmatch(client_id):
        return None, "organization_client_missing"
    if not isinstance(return_to, str) or not return_to or len(return_to) > _RETURN_MAX:
        return None, "organization_return_missing"
    if state is not None and state != "" and not _STATE.fullmatch(state):
        return None, "organization_state_invalid"
    if not _shape_ok(return_to):
        return None, "organization_return_unsafe"
    client = await _ops._get_oauth_client(client_id, db)
    if client is None or not getattr(client, "is_active", False):
        return None, "organization_client_unknown"
    if getattr(client, "organization_id", None) is not None:
        # A tenant-bound client's people join that tenant; they never found
        # a new organization from it.
        return None, "organization_client_tenant_bound"
    registered = [uri for uri in (client.redirect_uris or []) if isinstance(uri, str)]
    if return_to not in registered or not validate_oauth_redirect_uri(return_to, registered):
        return None, "organization_return_unregistered"
    if not await _ops.client_registered_by_platform_admin(db, client):
        return None, "organization_client_not_first_party"
    # Interactive sign-in clients only: a machine client (client_credentials
    # alone) has no browser to send back and never runs authorize afterwards.
    if "authorization_code" not in (client.grant_types or []):
        return None, "organization_client_not_interactive"
    return ReturnTarget(client, return_to, state or None), "ok"


def _form_url(target: ReturnTarget, locale: str) -> str:
    """This page's own GET URL, rebuilt from validated values only."""
    query = {"client_id": target.client_id, "return_to": target.return_to}
    if target.state:
        query["state"] = target.state
    if locale != DEFAULT_HOSTED_LOCALE:
        query[UI_LOCALES_PARAM] = locale
    return f"{ROUTE}?{urlencode(query)}"


def _refusal(request: Request, reason: str, status_code: int, client_id=None) -> None:
    """One structured line per refusal, as `hosted_errors` logs (rule R4)."""
    logger.info(
        "auth.hosted_refusal",
        reason=reason,
        route=request.url.path,
        method=request.method,
        status_code=status_code,
        client_id=client_id
        if isinstance(client_id, str) and _CLIENT_ID.fullmatch(client_id)
        else None,
        answer="html",
    )


def _invalid_link_page(request: Request, locale: str, reason: str, client_id) -> Response:
    _refusal(request, reason, 400, client_id)
    return pages.notice_page(
        locale=locale,
        title_key="invalid_title",
        body_key="invalid_body",
        reference=reason,
        status_code=400,
    )


async def _issue_csrf(redis, user_id: str, target: ReturnTarget) -> str:
    """A single-use token bound to the person and to this exact return."""
    token = secrets.token_urlsafe(32)
    record = {
        "user_id": user_id,
        "client_id": target.client_id,
        "return_to": target.return_to,
    }
    await redis.strict_set(CSRF_PREFIX + token, json.dumps(record), ex=CSRF_TTL)
    return token


async def _consume_csrf(redis, token: Optional[str], user: User, target: ReturnTarget) -> bool:
    if not isinstance(token, str) or not 20 <= len(token) <= 128:
        return False
    key = CSRF_PREFIX + token
    raw = await redis.strict_get(key)
    if not raw:
        return False
    try:
        record = json.loads(raw)
    except (TypeError, ValueError):
        return False
    if record != {
        "user_id": str(user.id),
        "client_id": target.client_id,
        "return_to": target.return_to,
    }:
        return False
    # Of two concurrent submits only one deletes the key.
    return await redis.strict_delete(key) == 1


def _account_inactive(user: User) -> bool:
    return getattr(user, "status", None) != UserStatus.ACTIVE or not getattr(
        user, "is_active", False
    )


def _email_unverified(user: User) -> bool:
    return bool(settings.REQUIRE_EMAIL_VERIFICATION) and not getattr(user, "email_verified", False)


def _already_page(target: ReturnTarget, locale: str) -> Response:
    return pages.notice_page(
        locale=locale,
        title_key="already_title",
        body_key="already_body",
        app_name=target.app_name,
        action_url=target.url("existing"),
        action_key="continue",
    )


async def _mfa_gate(request, db, user: User, target: ReturnTarget, locale: str, *, post: bool):
    """The second factor `/oauth/authorize` requires, before anything is created.

    Same rule as authorize (`user_requires_mfa` and `has_mfa_assurance` on the
    evidence of the session this request was resolved from). A GET sends the
    person through the existing challenge and back to this page: the hosted
    second-factor form when the sign-in is under five minutes old, else the
    hosted login (which challenges an enrolled person). A POST without that
    evidence creates nothing and goes back to the GET, which does the same.
    """
    from app.auth.authentication_assurance import has_mfa_assurance
    from app.routers.v1 import oauth_provider_shared as _ops

    if not await _ops.user_requires_mfa(db, user, None):
        return None
    assurance = await _ops.assurance_for_request(request, db, user)
    if has_mfa_assurance(assurance):
        return None
    _refusal(request, "organization_mfa_required", 303, target.client_id)
    form_url = _form_url(target, locale)
    if post:
        return RedirectResponse(form_url, status_code=303, headers={"Cache-Control": "no-store"})
    auth_time = assurance.get("auth_time")
    if isinstance(auth_time, int) and 0 <= time.time() - auth_time <= MFA_FRESH_SECONDS:
        from app.auth.hosted_security import start_factor_flow

        return await start_factor_flow(
            request,
            db,
            user,
            methods=assurance.get("amr", []),
            authenticated_at=auth_time,
            next_url=form_url,
        )
    return _login_redirect(target, locale)


def _login_redirect(target: ReturnTarget, locale: str) -> Response:
    """Hosted login, then this page again (hosted login's non-OAuth `next`)."""
    login = {"next": _form_url(target, locale)}
    if locale != DEFAULT_HOSTED_LOCALE:
        login[UI_LOCALES_PARAM] = locale
    return RedirectResponse(
        f"/api/v1/auth/login?{urlencode(login)}",
        status_code=303,
        headers={"Cache-Control": "no-store"},
    )


async def _person_gate(
    request, db, user: User, target: ReturnTarget, locale: str, *, post: bool = False
):
    """The page a person who may not create an organization sees, or None."""
    if _account_inactive(user):
        _refusal(request, "organization_account_inactive", 403, target.client_id)
        return pages.notice_page(
            locale=locale,
            title_key="inactive_title",
            body_key="inactive_body",
            status_code=403,
        )
    if await organization_creation.has_active_membership(db, user):
        return _already_page(target, locale)
    if _email_unverified(user):
        _refusal(request, "organization_email_unverified", 403, target.client_id)
        return pages.notice_page(
            locale=locale,
            title_key="verify_title",
            body_key="verify_body",
            app_name=target.app_name,
            action_url=target.url("email_verification_required"),
            action_key="back",
            status_code=403,
        )
    return await _mfa_gate(request, db, user, target, locale, post=post)


async def _render_form(
    request,
    redis,
    person: tuple[str, Optional[str]],
    target,
    locale,
    *,
    name="",
    error_key=None,
    status_code=200,
):
    """``person`` is ``(user_id, email)`` as strings, read before any commit."""
    token = await _issue_csrf(redis, person[0], target)
    response = pages.form_page(
        locale=locale,
        app_name=target.app_name,
        email=person[1],
        csrf_token=token,
        client_id=target.client_id,
        return_to=target.return_to,
        state=target.state,
        cancel_url=target.url("cancelled"),
        name=name,
        error_key=error_key,
        status_code=status_code,
    )
    ensure_browser_cookie(request, response)
    return response


def _name_error(name: Optional[str]) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """``(clean_name, slug_base, error_key)`` with the API's own validation."""
    from app.routers.v1.organizations.schemas import OrganizationCreateRequest

    clean = (name or "").strip()
    if not clean:
        return None, None, "name_required"
    if len(clean) > pages.NAME_MAX:
        return None, None, "name_too_long"
    slug = organization_creation.slug_from_name(clean)
    if not slug:
        return None, None, "name_unusable"
    try:
        OrganizationCreateRequest(name=clean, slug=slug)
    except ValidationError:
        return None, None, "name_unusable"
    return clean, slug, None


@router.get(_PATH, include_in_schema=False)
@limiter.limit("20/minute")
async def organization_new_page(
    request: Request,
    client_id: Optional[str] = None,
    return_to: Optional[str] = None,
    state: Optional[str] = None,
    ui_locales: Optional[str] = None,
    db=Depends(get_db),
):
    """The form, or the page that explains why there is none (module doc)."""
    from app.routers.v1 import oauth_provider_shared as _ops

    locale = page_locale(ui_locales)
    target, reason = await resolve_return_target(db, client_id, return_to, state)
    if target is None:
        return _invalid_link_page(request, locale, reason, client_id)
    user = await _ops.get_user_from_cookie_or_header(request, db)
    if user is None:
        return _login_redirect(target, locale)
    gate = await _person_gate(request, db, user, target, locale)
    if gate is not None:
        return gate
    person = (str(user.id), getattr(user, "email", None))
    return await _render_form(request, await get_redis(), person, target, locale)


@router.post(_PATH, include_in_schema=False)
@limiter.limit("5/minute")
async def organization_new_submit(
    request: Request,
    client_id: Optional[str] = Form(None),
    return_to: Optional[str] = Form(None),
    state: Optional[str] = Form(None),
    csrf_token: Optional[str] = Form(None),
    name: Optional[str] = Form(None),
    ui_locales: Optional[str] = Form(None),
    db=Depends(get_db),
):
    """Create the organization and return to the caller (module doc)."""
    from app.routers.v1 import oauth_provider_shared as _ops
    from app.routers.v1.auth_sessions import _form_post_is_same_origin

    locale = page_locale(ui_locales)
    target, reason = await resolve_return_target(db, client_id, return_to, state)
    if target is None:
        return _invalid_link_page(request, locale, reason, client_id)
    user = await _ops.get_user_from_cookie_or_header(request, db)
    if user is None:
        _refusal(request, "not_authenticated", 401, target.client_id)
        return pages.notice_page(
            locale=locale,
            title_key="signed_out_title",
            body_key="signed_out_body",
            action_url=_form_url(target, locale),
            action_key="sign_in_again",
            status_code=401,
        )
    if not _form_post_is_same_origin(request):
        _refusal(request, "organization_cross_origin", 403, target.client_id)
        return _expired_page(target, locale, "organization_cross_origin")

    redis = await get_redis()
    binding_hash = browser_binding_hash(request)
    if not await _consume_csrf(redis, csrf_token, user, target):
        replayed = await _replay(redis, csrf_token, binding_hash, user)
        if replayed is not None:
            return replayed
        _refusal(request, "organization_csrf_invalid", 403, target.client_id)
        return _expired_page(target, locale, "organization_csrf_invalid")

    gate = await _person_gate(request, db, user, target, locale, post=True)
    if gate is not None:
        return gate
    person = (str(user.id), getattr(user, "email", None))
    clean, slug_base, error_key = _name_error(name)
    if error_key:
        return await _render_form(
            request,
            redis,
            person,
            target,
            locale,
            name=(name or "")[: pages.NAME_MAX],
            error_key=error_key,
            status_code=422,
        )

    # One creation per person at a time: two tabs with two valid forms must
    # not leave them with two memberships (which would drop `org_id`).
    # The database row lock in `create_organization_with_admin` is the
    # guarantee; this Redis lock only answers a second tab quickly.
    lock, holder = CREATE_LOCK_PREFIX + person[0], secrets.token_urlsafe(16)
    if not await redis.strict_set_nx(lock, holder, ex=CREATE_LOCK_TTL):
        _refusal(request, "organization_create_in_progress", 403, target.client_id)
        return _expired_page(target, locale, "organization_create_in_progress")
    try:
        return await _create_and_return(
            request,
            db,
            redis,
            user,
            person,
            target,
            locale,
            clean,
            slug_base,
            csrf_token,
            binding_hash,
        )
    finally:
        # Release only our own lock: a request that outlived the TTL must not
        # delete the next holder's.
        if await redis.strict_get(lock) == holder:
            await redis.strict_delete(lock)


async def _create_and_return(
    request, db, redis, user, person, target, locale, clean, slug_base, csrf_token, binding_hash
):
    """The write half of the POST, under the per-person creation lock."""
    if await organization_creation.has_active_membership(db, user):
        return _already_page(target, locale)
    # Replay grant BEFORE the commit (hosted_replay, R3), revoked on failure.
    await grant_replay(
        redis,
        REPLAY_KIND,
        csrf_token,
        binding_hash=binding_hash,
        payload={"user_id": person[0], "redirect": None},
    )
    org = None
    try:
        slug = await organization_creation.available_slug(db, slug_base)
        if slug is not None:
            org = await organization_creation.create_organization_with_admin(
                db,
                creator=user,
                name=clean,
                slug=slug,
                audit_details={
                    "via": "hosted_organization_new",
                    "client_id": target.client_id,
                    "role": organization_creation.CREATOR_ROLE,
                },
                ip_address=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
                require_no_membership=True,
            )
    except organization_creation.AlreadyHasOrganization:
        # Another submit for this person committed first (checked under the
        # users-row lock); the session is rolled back, so no ORM access here.
        await revoke_replay(redis, REPLAY_KIND, csrf_token)
        return _already_page(target, locale)
    except IntegrityError:
        # The service already rolled back (a concurrent slug claim).
        org = None
    except Exception:
        await revoke_replay(redis, REPLAY_KIND, csrf_token)
        raise
    if org is None:
        await revoke_replay(redis, REPLAY_KIND, csrf_token)
        logger.info("auth.organization_create.failed", reason="slug_unavailable")
        return await _render_form(
            request,
            redis,
            person,
            target,
            locale,
            name=clean,
            error_key="create_failed",
            status_code=409,
        )
    location = target.url("created")
    await update_replay(redis, REPLAY_KIND, csrf_token, redirect=location)
    logger.info(
        "auth.organization_create.created",
        organization_id=str(org.id),
        client_id=target.client_id,
    )
    return RedirectResponse(location, status_code=303, headers={"Cache-Control": "no-store"})


def _expired_page(target: ReturnTarget, locale: str, reason: str) -> Response:
    return pages.notice_page(
        locale=locale,
        title_key="expired_title",
        body_key="expired_body",
        action_url=_form_url(target, locale),
        action_key="restart",
        reference=reason,
        status_code=403,
    )


async def _replay(redis, csrf_token, binding_hash, user) -> Optional[Response]:
    """Where the first press went, for THIS browser and person, moments ago."""
    if not isinstance(csrf_token, str) or not csrf_token:
        return None
    payload = await wait_for_replay(
        redis, REPLAY_KIND, csrf_token, binding_hash=binding_hash, field="redirect"
    )
    if not payload or payload.get("user_id") != str(user.id):
        return None
    logger.info("auth.organization_create.replay")
    return RedirectResponse(
        payload["redirect"], status_code=303, headers={"Cache-Control": "no-store"}
    )
