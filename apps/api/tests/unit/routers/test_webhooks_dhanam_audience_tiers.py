"""
From a Dhanam plan id to the claim a product reads, for tiers named after an
audience instead of a ladder step (ADR-006 decision 4).

Voxa accepts exactly `free`, `family` and `clinic` in `voxa_tier` and reads any
other value as `free`, with no error anywhere: a renamed or translated tier
would charge a buyer and grant nothing. These tests run the two halves together,
because each one alone passes while the pair is broken:

- the webhook stores the tier Dhanam's plan id names, for an organization
  (institutional plan) and for a person (Family bought without an organization);
- the token minted next carries that same name in `voxa_tier`.

Counterparts: madfam-org/dhanam `voxa-plan-names.spec.ts` (the plan ids it sends)
and madfam-org/voxa `entitlement.routes.test.ts` (the claim values it grants on).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.routers.v1 import webhooks_dhanam
from app.routers.v1.webhooks_dhanam import dhanam_subscription_webhook
from app.services import entitlements_service
from app.services.entitlements_service import get_product_tier_claims

pytestmark = pytest.mark.asyncio

SECRET = "test-dhanam-webhook-secret"
MODULE = "app.routers.v1.webhooks_dhanam"
PLANS = [
    ("voxa_family", "family"),
    ("voxa_family_yearly", "family"),
    ("voxa_clinic", "clinic"),
]


class _FakeRequest:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode()

    async def body(self) -> bytes:
        return self._body

    async def json(self) -> dict:
        return json.loads(self._body)


@pytest.fixture(autouse=True)
def _secret(monkeypatch):
    monkeypatch.setattr(webhooks_dhanam.settings, "DHANAM_WEBHOOK_SECRET", SECRET)


async def _deliver(event_type: str, data: dict) -> dict:
    request = _FakeRequest({"type": event_type, "data": data})
    signature = hmac.new(SECRET.encode(), request._body, hashlib.sha256).hexdigest()
    return await dhanam_subscription_webhook(
        request=request, db=AsyncMock(), x_dhanam_signature=signature
    )


async def _claims(*, org_tiers: dict, user_tiers: dict) -> dict:
    """The tier claims of the next token, from what the webhook stored."""
    user = SimpleNamespace(id=uuid4())
    with (
        patch.object(
            entitlements_service, "_fetch_org_product_tiers", AsyncMock(return_value=org_tiers)
        ),
        patch.object(
            entitlements_service, "get_active_user_grant_tiers", AsyncMock(return_value=user_tiers)
        ),
    ):
        return await get_product_tier_claims(user, AsyncMock(), org_id=str(uuid4()))


@pytest.mark.parametrize("plan_id, tier", PLANS)
async def test_an_organizations_plan_reaches_its_members_tokens(plan_id: str, tier: str):
    org = SimpleNamespace(
        id=uuid4(),
        name="Org",
        product_tiers={},
        subscription_tier="community",
        billing_customer_id="cus_1",
        updated_at=None,
    )
    data = {"customer_id": "cus_1", "plan_id": plan_id, "organization_id": str(org.id)}
    with patch(f"{MODULE}.find_organization", AsyncMock(return_value=org)):
        await _deliver("subscription.created", data)
        assert org.product_tiers == {"voxa": tier}
        assert await _claims(org_tiers=org.product_tiers, user_tiers={}) == {"voxa_tier": tier}

        await _deliver("subscription.canceled", data)
    assert await _claims(org_tiers=org.product_tiers, user_tiers={}) == {}


@pytest.mark.parametrize("plan_id, tier", PLANS)
async def test_a_persons_own_plan_reaches_their_token(plan_id: str, tier: str):
    user = SimpleNamespace(id=uuid4())
    with (
        patch(f"{MODULE}._resolve_user", AsyncMock(return_value=user)),
        patch(
            f"{MODULE}.upsert_entitlement", AsyncMock(return_value=MagicMock(tier=tier))
        ) as upsert,
    ):
        await _deliver(
            "subscription.created",
            {
                "customer_id": "dhanam-user-1",
                "plan_id": plan_id,
                "grant_to": "user",
                "user_id": str(user.id),
                "subscription_id": "sub_1",
            },
        )
    stored = upsert.await_args.kwargs
    assert (stored["product"], stored["tier"]) == ("voxa", tier)
    claims = await _claims(org_tiers={}, user_tiers={stored["product"]: stored["tier"]})
    assert claims == {"voxa_tier": tier}


async def test_a_member_of_a_centre_who_also_pays_for_a_family_keeps_the_centres_plan():
    claims = await _claims(org_tiers={"voxa": "clinic"}, user_tiers={"voxa": "family"})
    assert claims == {"voxa_tier": "clinic"}
