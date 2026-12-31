"""`user.created` says which app and organization a new account came through, as far as Janua knows."""

import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.requests import Request

import app.routers.v1.auth as auth_mod
from app.routers.v1.auth import SignUpRequest, sign_up
from app.services.webhooks import WebhookEventType

UNKNOWN = {"client_id": None, "app": None, "organization_id": None, "adult_confirmed": None}


def _client(**overrides):
    values = {
        "client_id": "jnc_app",
        "name": "Example App",
        "organization_id": None,
        "is_active": True,
    }
    return SimpleNamespace(**{**values, **overrides})


def _db(oauth_client):
    """A session that knows one OAuth client and no other row."""

    async def execute(statement, *args, **kwargs):
        result = MagicMock()
        asks_for_client = "FROM oauth_clients" in str(statement)
        result.scalar_one_or_none.return_value = oauth_client if asks_for_client else None
        return result

    async def refresh(row, *args, **kwargs):
        defaults = {
            "id": uuid.uuid4(),
            "email_verified": False,
            "is_admin": False,
            "mfa_enabled": False,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }
        for column, value in defaults.items():
            if getattr(row, column, None) is None:
                setattr(row, column, value)

    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(side_effect=execute)
    db.refresh = AsyncMock(side_effect=refresh)
    return db


async def _event_after_signup(client_id, oauth_client, log_activity=None, **answers):
    trigger = AsyncMock()
    session = AsyncMock(return_value=("access", "refresh", MagicMock()))
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/signup",
            "headers": [(b"user-agent", b"pytest")],
            "client": ("198.51.100.7", 51234),
        }
    )
    with (
        patch.object(auth_mod.settings, "ENABLE_SIGNUPS", True),
        patch.object(auth_mod.AuthService, "create_session", session),
        patch("app.routers.v1.auth_shared.trigger_user_webhook", trigger),
        patch("app.routers.v1.auth_shared.log_activity", log_activity or AsyncMock()),
    ):
        await sign_up(
            request=request,
            signup_data=SignUpRequest(
                email="new@example.com",
                password="Str0ng!Passw0rd",
                client_id=client_id,
                **answers,
            ),
            background_tasks=MagicMock(),
            db=_db(oauth_client),
        )
    trigger.assert_awaited_once()
    return trigger.await_args


async def test_known_app_and_organization():
    organization_id = uuid.uuid4()
    event = await _event_after_signup("jnc_app", _client(organization_id=organization_id))
    assert event.args[1] == WebhookEventType.USER_CREATED
    assert event.args[2]["signup"] == {
        "client_id": "jnc_app",
        "app": "Example App",
        "organization_id": str(organization_id),
        "adult_confirmed": None,
    }
    # The organization travels in the data only: as an argument it would redirect the event.
    assert set(event.kwargs) == {"user_id"}


async def test_known_app_without_an_organization():
    event = await _event_after_signup("jnc_app", _client())
    assert event.args[2]["signup"] == {
        "client_id": "jnc_app",
        "app": "Example App",
        "organization_id": None,
        "adult_confirmed": None,
    }


@pytest.mark.parametrize(
    ("client_id", "oauth_client"),
    [
        pytest.param(None, None, id="no-client-id"),
        pytest.param("jnc_missing", None, id="unknown-client"),
        pytest.param(
            "jnc_app", _client(is_active=False, organization_id=uuid.uuid4()), id="inactive-client"
        ),
    ],
)
async def test_says_unknown_when_the_app_cannot_be_identified(client_id, oauth_client):
    event = await _event_after_signup(client_id, oauth_client)
    assert event.args[2]["signup"] == UNKNOWN


@pytest.mark.parametrize("answer", [True, False])
@pytest.mark.parametrize("oauth_client", [None, _client()], ids=["unknown-app", "known-app"])
async def test_says_what_the_person_answered_about_their_age(answer, oauth_client):
    log_activity = AsyncMock()
    event = await _event_after_signup("jnc_app", oauth_client, log_activity, adult_confirmed=answer)
    assert event.args[2]["signup"]["adult_confirmed"] is answer
    # Kept in Janua too, for when the event does not arrive.
    signup_log = log_activity.await_args
    assert signup_log.args[2:4] == ("signup", {"method": "email", "adult_confirmed": answer})
