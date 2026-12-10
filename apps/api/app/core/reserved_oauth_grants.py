"""Reserved OAuth grant types: grants only a platform admin may put on a client.

The companion of `core/reserved_oauth_boundaries.py`, which reserves client
names, audiences and scopes. A grant type listed here is authority in itself,
whatever the client's audience or scopes, so registering a client that names
it, or editing a client to or from it, is a platform-admin action
(`services/oauth_client_authority.py` enforces both registries together).

It lives in its own module because `reserved_oauth_boundaries.py` is shipped to
production file-for-file by the hotfix chain (`deployment/hotfix/README.md`)
and pinned by its guard tests; a new kind of reservation is added here without
moving that file.

Reserved in the same change that makes the token endpoint honour the grant.
Before it, client registration refused the value outright
(`schemas/oauth_client.py`), and the token endpoint honoured no such grant, so
no row could carry usable authority. Unlike a new scope or audience (free-form
strings any organization admin could already register), there is therefore no
window to close first, and no separate "reserve, deploy, then provision" step.

This module is pure (no database, no FastAPI) so any layer can import it.
"""

from __future__ import annotations

from typing import Any, Optional

#: RFC 7523 §2.1. A client holding this grant presents an assertion signed with
#: a private key and receives a person-shaped access token for the ONE technical
#: account bound to it (`services/jwt_bearer_grant.py`,
#: `docs/jwt-bearer-grant.md`). Consumers take that token for the account
#: itself.
JWT_BEARER_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"

RESERVED_GRANT_TYPES: frozenset[str] = frozenset({JWT_BEARER_GRANT})


def is_reserved_grant_type(grant_type: Optional[str]) -> bool:
    return isinstance(grant_type, str) and grant_type.strip() in RESERVED_GRANT_TYPES


def reserved_grant_fields(grant_types: Any) -> list[str]:
    """``["grant_types"]`` when the value names a reserved grant, else ``[]``.

    Same contract as ``reserved_oauth_boundaries.reserved_fields``: field names
    only, never values. A stored value that is not a JSON array of names names
    no grant (the token endpoint honours none from it either).
    """
    if not isinstance(grant_types, (list, tuple, set, frozenset)):
        return []
    return ["grant_types"] if any(is_reserved_grant_type(g) for g in grant_types) else []


def client_grants_reserved(client: Any) -> bool:
    """True when a stored client row already names a reserved grant."""
    return bool(reserved_grant_fields(getattr(client, "grant_types", None)))


__all__ = [
    "JWT_BEARER_GRANT",
    "RESERVED_GRANT_TYPES",
    "client_grants_reserved",
    "is_reserved_grant_type",
    "reserved_grant_fields",
]
