"""The reserved OAuth-client registry: known members and matching rules."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core import reserved_oauth_boundaries as reserved
from app.core.consent_purposes import PURPOSES
from app.services import payment_mail_auth


def test_service_auth_modules_read_the_registry_constants():
    assert payment_mail_auth.MAIL_AUDIENCE is reserved.MAIL_AUDIENCE
    assert payment_mail_auth.PAYMENT_MAIL_SCOPE is reserved.PAYMENT_MAIL_SCOPE


@pytest.mark.parametrize(
    "audience",
    [
        "janua-email",
        "janua-white-label",
        "janua-connections",
        "janua-anything-new",
        "karafiel-api",
        "karafiel-app",
        "karafiel-staging-api",
        "dhanam-api",
        "dhanam-money-moves",
        "phynd-crm",
        "yantra4d-api",
        "pravara-api",
        "asset-shells-api",
        "fabrication-prep-api",
        "converge-dash",
        "nauta-api",
        "tlacuilo",
        "eido-api",
        " janua-email ",
    ],
)
def test_reserved_audiences(audience):
    assert reserved.is_reserved_audience(audience)


@pytest.mark.parametrize(
    "audience",
    [
        None,
        "",
        "tenant-api",
        "my-janua-app",
        "janua",
        "symbiosis-hcm",
        "selva-office",
        # Janua's default JWT_AUDIENCE: every client without an audience gets it.
        "janua.dev",
        "nauta-portal",
        "converge-dash-web",
    ],
)
def test_ordinary_audiences(audience):
    assert not reserved.is_reserved_audience(audience)


def test_consent_purpose_audiences_and_names_are_reserved_by_construction():
    for purpose in PURPOSES.values():
        for audience in purpose.allowed_subject_audiences:
            assert reserved.is_reserved_audience(audience)
        for name in (*purpose.exchange_clients, *purpose.offline_clients):
            assert reserved.is_reserved_name(name)


@pytest.mark.parametrize(
    "scope",
    [
        "crea-map:payment-mail",
        "white-label:branding",
        "connections:delegate",
        "madfam:silent_auth",
        "admin",
        "hcm:admin",
        "cfdi:issue",
        "billing:events",
        "legal:draft",
        "legal:employment-draft",
        "legal:contractor-draft",
        "legal:client-profile",
        "fiscal:invoice",
        "fiscal:csf-intake",
        "familia:documents",
        "karafiel-contracts:read",
        " karafiel-contracts:read ",
        "dhanam-scheduled-payments:write",
        "dhanam:scheduled-payments:write",
        "dhanam-cost-events:write",
        "dhanam:merchant-read",
        "dhanam-bank-ledger:read",
        "dhanam-brands:read",
        "dhanam-brands:propose",
        " dhanam-brands:read ",
        "phynd-crm-engagements:read",
        " phynd-crm-engagements:read ",
        "phynd-crm-pipeline:read",
        " phynd-crm-pipeline:read ",
        "hcm-benchmarks:read",
        "tlacuilo:extract",
        "tlacuilo:admin",
        "yantra4d:render",
        "pravara-mes:jobs",
        "pravara-mes:nodes",
        "pravara-mes:passports",
        "pravara-mes:read",
        "pravara-mes:admin",
        "asset-shells:read",
        "asset-shells:publish-types",
        "asset-shells:publish-instances",
        "fabrication-prep:slice",
        "fabrication-prep:admin",
        "dhanam-cogs:read",
        "karafiel-cogs:read",
        "converge-dash-cogs:read",
        "pravara-cogs:read",
        "nauta-cogs:read",
        "enclii-cogs:read",
        "selva-cogs:read",
        "symbiosis-hcm-cogs:read",
        "nauta-labor-hours:read",
        "nauta-engagements:read",
        "nauta-plinth-alerts:publish",
        " nauta-labor-hours:read ",
    ],
)
def test_reserved_scopes(scope):
    assert reserved.is_reserved_scope(scope)


@pytest.mark.parametrize(
    "scope",
    [
        "openid",
        "profile",
        "email",
        "offline_access",
        "hcm:hr",
        "selva:infer",
        "legal:other",
        "familia:other",
        "data-api",
        "billing:read",
        # PhyndCRM look-alikes no consumer honours (exact-match scopes).
        "phynd-crm-engagements:write",
        "engagements:read",
        "phynd-crm-pipeline:write",
        "phynd-crm:pipeline:read",
        "phynd-crm-pipeline:read-all",
        "pipeline:read",
        # COGS look-alikes no consumer honours (exact-match scopes, RFC 0051 M2).
        "cogs:read",
        "dhanam:cogs:read",
        "dhanam-cogs:read-all",
        "nauta:labor-hours:read",
        "nauta.cogs:read",
        "selva-cogs:write",
        "nauta-plinth-alerts:publish-all",
        "nauta-plinth-alerts:read",
        # Brand-directory look-alikes Dhanam does not honour (exact-match scopes).
        "dhanam:brands:read",
        "dhanam-brands:write",
        "dhanam-brands:read-all",
        "brands:read",
    ],
)
def test_ordinary_scopes(scope):
    assert not reserved.is_reserved_scope(scope)


@pytest.mark.parametrize(
    "name", ["madfam-portal", "MADFAM-portal", "selva-office-web", " madfam-x", "creator-census"]
)
def test_reserved_names(name):
    assert reserved.is_reserved_name(name)


def test_first_party_predicate_keeps_its_exact_prefix_rule():
    # Registration trims; the trust predicate does not widen to padded names.
    assert reserved.is_first_party_name("madfam-portal")
    assert reserved.is_first_party_name("Selva-Office")
    assert not reserved.is_first_party_name(" madfam-portal")
    assert not reserved.is_first_party_name("tenant-madfam-portal")


def test_reserved_fields_names_fields_never_values():
    fields = reserved.reserved_fields(
        name="madfam-x", audience="janua-email", scopes=["openid", "crea-map:payment-mail"]
    )
    assert fields == ["name", "audience", "allowed_scopes"]
    assert reserved.reserved_fields(name="tenant", audience="tenant-api", scopes=["openid"]) == []


def test_client_is_reserved_reads_a_row():
    row = SimpleNamespace(name="tenant", audience=None, allowed_scopes=["hcm:hr"])
    assert not reserved.client_is_reserved(row)
    row.allowed_scopes = ["white-label:branding"]
    assert reserved.client_is_reserved(row)


def test_phynd_crm_machine_audience_is_reserved_but_its_sso_audience_is_not():
    # Machine tokens carry ``phynd-crm`` (PHYND_CRM_MACHINE_AUDIENCE); the staff
    # SSO client's ``phynd-crm-api`` is an ordinary interactive audience.
    assert reserved.is_reserved_audience("phynd-crm")
    assert not reserved.is_reserved_audience("phynd-crm-api")
    assert reserved.PHYND_CRM_SCOPES == frozenset(
        {"phynd-crm-engagements:read", "phynd-crm-pipeline:read"}
    )
    assert reserved.PHYND_CRM_SCOPES <= reserved.RESERVED_SCOPES
    assert "phynd-crm-engagements:read" not in reserved.TENANT_BOUND_MACHINE_SCOPES
    assert "phynd-crm" not in reserved.TENANT_BOUND_SERVICE_AUDIENCES
    assert reserved.reserved_fields(
        name="nauta-phynd-crm", audience="phynd-crm", scopes=["phynd-crm-engagements:read"]
    ) == ["audience", "allowed_scopes"]


def test_phynd_crm_native_mcp_read_scope_is_reserved_not_tenant_bound():
    # ``phynd-crm-pipeline:read`` opens PhyndCRM's native MCP read tools
    # (phynd-crm#131). PhyndCRM pins the token to its own configured
    # organization, so the grant is a platform-admin one, never tenant-bound.
    scope = "phynd-crm-pipeline:read"
    assert scope in reserved.PHYND_CRM_SCOPES
    assert scope in reserved.RESERVED_SCOPES
    assert scope not in reserved.TENANT_BOUND_MACHINE_SCOPES
    # Reserved on its own, whatever audience or name the client asks for.
    assert reserved.reserved_fields(
        name="some-reader", audience="tenant-api", scopes=["openid", scope]
    ) == ["allowed_scopes"]
    assert reserved.reserved_fields(name="some-reader", audience="phynd-crm", scopes=[scope]) == [
        "audience",
        "allowed_scopes",
    ]
    assert reserved.client_is_reserved(
        SimpleNamespace(name="some-reader", audience=None, allowed_scopes=[scope])
    )


# -- product role scopes ----------------------------------------------------------


@pytest.mark.parametrize(
    "scope",
    [
        # Formerly listed as ordinary; covered now by the product namespace
        # rule. hcm:payroll is honoured by symbiosis-hcm's payroll gate.
        "phynd-crm:read",
        "pravara-mes:other",
        "asset-shells:write",
        "fabrication-prep:read",
        "tulana:operator",
        "tulana:owner",
        "nauta:platform-admin",
        "telesia:operator",
        "hcm:payroll",
        "hcm:finance",
        "kalya:manage",
        "selva:read",
        "eido:editor",
        "pravara-mes:operator",
        " tulana:operator ",
    ],
)
def test_product_role_scopes_are_reserved(scope):
    """A ``<product>:<role>`` scope becomes an application role on an
    organization-bound client's machine token, so only a platform admin
    registers a client that carries one."""
    assert reserved.is_reserved_scope(scope)


@pytest.mark.parametrize("scope", ["hcm:hr", "selva:infer"])
def test_tenant_bound_product_scopes_stay_registrable(scope):
    assert scope in reserved.TENANT_BOUND_MACHINE_SCOPES
    assert not reserved.is_reserved_scope(scope)


@pytest.mark.parametrize(
    "scope",
    ["acme:read", "openid", "profile", "nauta:labor-hours:read", "Tulana:Operator", "tulana"],
)
def test_other_scopes_are_not_reserved_by_namespace(scope):
    assert not reserved.is_reserved_scope(scope)


def test_reserved_namespaces_match_the_app_role_shape():
    for namespace in reserved.RESERVED_SCOPE_NAMESPACES:
        assert reserved.APP_ROLE_SCOPE_SHAPE.match(f"{namespace}:role"), namespace


def test_guest_audience_is_its_own_and_reserved():
    assert reserved.GUEST_AUDIENCE != "janua.dev"
    assert reserved.is_reserved_audience(reserved.GUEST_AUDIENCE)
