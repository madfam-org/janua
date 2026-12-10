"""Reserved grant types: the registry and the one place that enforces it."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.reserved_oauth_grants import (
    JWT_BEARER_GRANT,
    RESERVED_GRANT_TYPES,
    client_grants_reserved,
    is_reserved_grant_type,
    reserved_grant_fields,
)
from app.schemas.oauth_client import VALID_GRANT_TYPES
from app.services.oauth_client_authority import (
    authorize_client_registration,
    authorize_client_update,
    authorize_reserved_client_management,
)

ADMIN = SimpleNamespace(id=uuid.uuid4(), is_admin=True)
PERSON = SimpleNamespace(id=uuid.uuid4(), is_admin=False)


def _client(grants):
    return SimpleNamespace(
        name="app",
        audience="app",
        allowed_scopes=["openid"],
        grant_types=grants,
        organization_id=None,
    )


def test_the_registry_pins_its_members():
    assert RESERVED_GRANT_TYPES == {"urn:ietf:params:oauth:grant-type:jwt-bearer"}
    # Every reserved grant is one registration can express, or it reserves nothing.
    assert RESERVED_GRANT_TYPES <= VALID_GRANT_TYPES


@pytest.mark.parametrize("ordinary", ["authorization_code", "refresh_token", "client_credentials"])
def test_ordinary_grants_are_not_reserved(ordinary):
    assert not is_reserved_grant_type(ordinary)
    assert reserved_grant_fields([ordinary]) == []


@pytest.mark.parametrize("stored", [None, "", "urn:ietf:params:oauth:grant-type:jwt-bearer", 7, {}])
def test_a_stored_value_that_is_not_an_array_names_no_grant(stored):
    assert reserved_grant_fields(stored) == []
    assert not client_grants_reserved(_client(stored))


def test_the_field_name_is_reported_never_the_value():
    assert reserved_grant_fields([JWT_BEARER_GRANT]) == ["grant_types"]
    assert reserved_grant_fields(["authorization_code", JWT_BEARER_GRANT]) == ["grant_types"]
    assert client_grants_reserved(_client([JWT_BEARER_GRANT]))


async def test_registration_with_the_grant_is_platform_admin_only():
    arguments = {
        "organization_id": None,
        "name": "app",
        "audience": "app",
        "scopes": ["openid"],
        "grant_types": [JWT_BEARER_GRANT],
    }
    await authorize_client_registration(None, ADMIN, **arguments)
    with pytest.raises(HTTPException) as refused:
        await authorize_client_registration(None, PERSON, **arguments)
    assert refused.value.status_code == 403
    assert "grant_types" in refused.value.detail
    assert JWT_BEARER_GRANT not in refused.value.detail


async def test_an_edit_can_neither_add_the_grant_nor_touch_a_client_that_has_it():
    with pytest.raises(HTTPException) as added:
        await authorize_client_update(
            None, PERSON, _client(["client_credentials"]), {"grant_types": [JWT_BEARER_GRANT]}
        )
    assert added.value.status_code == 403
    holder = _client([JWT_BEARER_GRANT])
    for changes in ({"description": "x"}, {"grant_types": ["client_credentials"]}):
        with pytest.raises(HTTPException) as touched:
            await authorize_client_update(None, PERSON, holder, changes)
        assert touched.value.status_code == 403
    with pytest.raises(HTTPException):
        authorize_reserved_client_management(PERSON, holder)
    authorize_reserved_client_management(ADMIN, holder)
    await authorize_client_update(None, ADMIN, holder, {"description": "x"})
