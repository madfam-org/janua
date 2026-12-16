"""The shared internal key is compared in constant time, and its three outcomes hold.

`verify_internal_api_key` (app/dependencies.py) gates Janua's internal routers.
A plain `!=` on strings can return early at the first differing character; the
check now uses `hmac.compare_digest`, as `app/auth/magic_link_limits.py` already
does for the same key.
"""

import pytest
from fastapi import HTTPException

import app.dependencies as deps
from app.config import settings

KEY = "k" * 48


@pytest.fixture
def configured_key(monkeypatch):
    monkeypatch.setattr(settings, "INTERNAL_API_KEY", KEY)
    return KEY


@pytest.mark.asyncio
async def test_right_key_is_accepted(configured_key):
    assert await deps.verify_internal_api_key(x_internal_api_key=configured_key) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "presented",
    ["", "k" * 47, "k" * 49, "x" + "k" * 47, "k" * 47 + "x", "ñ" * 48],
)
async def test_wrong_key_is_refused_with_401(configured_key, presented):
    with pytest.raises(HTTPException) as caught:
        await deps.verify_internal_api_key(x_internal_api_key=presented)
    assert caught.value.status_code == 401


@pytest.mark.asyncio
async def test_unconfigured_key_answers_503(monkeypatch):
    monkeypatch.setattr(settings, "INTERNAL_API_KEY", None)
    with pytest.raises(HTTPException) as caught:
        await deps.verify_internal_api_key(x_internal_api_key=KEY)
    assert caught.value.status_code == 503


@pytest.mark.asyncio
async def test_comparison_goes_through_compare_digest(configured_key, monkeypatch):
    calls = []
    real = deps.hmac.compare_digest

    def spy(a, b):
        calls.append((type(a), type(b)))
        return real(a, b)

    monkeypatch.setattr(deps.hmac, "compare_digest", spy)
    await deps.verify_internal_api_key(x_internal_api_key=configured_key)
    with pytest.raises(HTTPException):
        await deps.verify_internal_api_key(x_internal_api_key="wrong")
    assert calls == [(bytes, bytes), (bytes, bytes)]
