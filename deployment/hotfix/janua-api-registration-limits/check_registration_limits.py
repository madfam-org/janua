"""Proof for the row 21 image: the registration limits of janua#913 and janua#914 are present.

Standard library only. Run inside the built image (stdin of `python -`):

    docker run --rm -i --network none --entrypoint python <env> IMAGE - < check_registration_limits.py

It imports the whole application (so the image must import cleanly), then
checks, with pure functions and no database:

- `verify_internal_api_key` compares with `hmac.compare_digest` (janua#913);
- the registration route's key checks answer a fixed sample of re-registrations
  and creates exactly as janua#914 specifies;
- the internal scope-grant route checks a scope against the reservation
  registry (janua#914).

The first and third are static checks of the functions' source. It prints one
PASS or FAIL line per property and exits 1 on any FAIL.
"""

from __future__ import annotations

import inspect
import sys
from types import SimpleNamespace

EXISTING = {
    "name": "acme-portal-login",
    "redirect_uris": ["https://portal.acme.test/callback"],
    "audience": "acme-portal",
    "is_confidential": True,
    "allowed_scopes": ["openid", "profile", "email"],
    "grant_types": ["authorization_code", "refresh_token"],
}

CONVERGES = {
    "unchanged": ({}, []),
    "reordered": ({"allowed_scopes": ["email", "openid", "profile"]}, []),
    "ordinary_scope_added": (
        {"allowed_scopes": ["openid", "profile", "email", "offline_access"]},
        [],
    ),
    "redirect_changed": (
        {"redirect_uris": ["https://elsewhere.test/callback"]},
        ["redirect_uris"],
    ),
    "audience_changed": ({"audience": "acme-portal-v2"}, ["audience"]),
    "confidentiality_changed": ({"is_confidential": False}, ["is_confidential"]),
    "reserved_scope_added": (
        {"allowed_scopes": ["openid", "profile", "email", "crea-map:payment-mail"]},
        ["allowed_scopes"],
    ),
    "client_credentials_added": (
        {"grant_types": ["authorization_code", "refresh_token", "client_credentials"]},
        ["grant_types"],
    ),
}

CREATES = {
    "ordinary": ({}, []),
    "reserved_audience": (
        {
            "audience": "karafiel-api",
            "grant_types": ["client_credentials"],
            "redirect_uris": [],
        },
        ["audience"],
    ),
    "organization_bound": (
        {"organization_id": "00000000-0000-0000-0000-000000000001"},
        ["organization_id"],
    ),
    "pinned_id": ({"client_id": "jnc_rowTwentyOneProbe0123456789AB"}, ["client_id"]),
}


def main() -> int:
    import app.main  # noqa: F401  (the whole application must import)
    from app import dependencies
    from app.routers.v1 import internal_oauth_client_scopes, oauth_clients
    from app.schemas.oauth_client import OAuthClientCreate

    checks = [
        (
            "key check uses compare_digest",
            "compare_digest" in inspect.getsource(dependencies.verify_internal_api_key),
        ),
        (
            "scope grant checks the reservation registry",
            "reserved_fields(scopes=[body.scope])"
            in inspect.getsource(internal_oauth_client_scopes.grant_client_scope),
        ),
    ]
    has_guards = hasattr(oauth_clients, "_key_converge_admin_fields") and hasattr(
        oauth_clients, "_key_create_admin_fields"
    )
    checks.append(("registration key checks present", has_guards))
    if has_guards:
        existing = SimpleNamespace(**EXISTING)
        for label, (change, expected) in CONVERGES.items():
            data = OAuthClientCreate(**{**EXISTING, **change})
            answer = oauth_clients._key_converge_admin_fields(existing, data)
            checks.append(
                (f"re-registration {label} -> {expected}", answer == expected)
            )
        for label, (change, expected) in CREATES.items():
            data = OAuthClientCreate(
                **{**EXISTING, "name": "acme-row-21-probe", **change}
            )
            answer = oauth_clients._key_create_admin_fields(data)
            checks.append((f"create {label} -> {expected}", answer == expected))

    failed = 0
    for label, ok in checks:
        print(("PASS " if ok else "FAIL ") + label)
        failed += 0 if ok else 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
