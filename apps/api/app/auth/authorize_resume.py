"""Rebuilding a pending ``/oauth/authorize`` request after the hosted login.

``GET /oauth/authorize`` stores the request under ``oauth:pre_login:<id>``
before sending an unauthenticated browser to the login page; every path that
signs the person in (password form, second factor, emailed link, and the
protected-resource resume URL) rebuilds the authorize URL from that record.
They share this list so a parameter added to the authorize request — such as
the RFC 8707 ``resource`` — survives every one of them.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

from app.core.redis_circuit_breaker import ResilientRedisClient

PRE_LOGIN_RESTART_PREFIX = "oauth:pre_login_restart:"
PRE_LOGIN_RESTART_TTL = 1800

AUTHORIZE_RESUME_PARAMS = (
    "response_type",
    "client_id",
    "redirect_uri",
    "scope",
    "state",
    "nonce",
    "code_challenge",
    "code_challenge_method",
    "resource",
    # OIDC ui_locales (2026-10-22): the hosted pages' language survives the
    # emailed link and the password form, so the page after them matches.
    "ui_locales",
)


def authorize_query(stored: Mapping[str, Any]) -> dict[str, Any]:
    """The authorize query parameters to resume, from a pre-login record."""
    return {key: stored[key] for key in AUTHORIZE_RESUME_PARAMS if stored.get(key) is not None}


def is_resource_bound(stored: Mapping[str, Any]) -> bool:
    """Whether the pending request names a protected resource (RFC 8707)."""
    return bool(stored.get("resource"))


async def remember_pre_login_restart(
    redis: ResilientRedisClient, request_id: str, client_id: str, redirect_uri: str
) -> None:
    """Keep the validated callback for restarts after the authorization state is gone."""
    await redis.set(
        PRE_LOGIN_RESTART_PREFIX + request_id,
        json.dumps({"client_id": client_id, "redirect_uri": redirect_uri}),
        ex=PRE_LOGIN_RESTART_TTL,
    )
