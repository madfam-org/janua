# Registration limits for the internal key: row 21 (owner exception)

**Status (2026-12-15): prepared, not built or pinned.** Owner approval, in session on 2026-12-15:
«Yes, build P1a», then «Yes, merge both» (janua#913 and janua#914), then «Yes, prepare it» (this
row). The image is built in the private release channel, on the current production pin, as a
private release. Building, pinning and promoting each take the owner's word. The full list of what
production runs is in [`../README.md`](../README.md).

## What the row ships

The current production pin plus three files from janua#913 and janua#914 (merged 2026-12-15):

| File under `apps/api/app/` | Shipped from |
|---|---|
| `dependencies.py` | janua#913's merge (`74b9e6cc`): `verify_internal_api_key` compares with `hmac.compare_digest` |
| `routers/v1/internal_oauth_client_scopes.py` | janua#914's merge (`855d38ed`): the internal scope-grant route adds ordinary scopes only |
| `routers/v1/oauth_clients.py` | this folder's [`oauth_clients.py.shipped`](oauth_clients.py.shipped): row 19's shipped copy plus only janua#914's hunks |

With the internal key alone, `POST /api/v1/oauth/clients/register` creates ordinary clients and
re-registers existing ones with their current security values. Reserved or organization-bound
clients, pinned ids, and changes to an existing client's redirect URIs, audience, confidentiality,
reserved scopes or grants, or `client_credentials`, are made by a signed-in platform admin
(`POST /api/v1/oauth/clients` and its update route; `enclii` uses that path with an admin session).
Callers that re-register their own manifest unchanged keep converging. Token issuance is unchanged.
No migration.

[`files.sha256`](files.sha256) holds the three files' hashes at the merges.

## Proof

- [`test_hotfix_janua_api_registration_limits.py`](../../apps/api/tests/unit/core/test_hotfix_janua_api_registration_limits.py)
  pins each file to production's copy plus only its merge's hunks: the merges are on `main` with
  their PRs' subjects, each merge's parent still had production's copy, and janua#914's diff applied
  to row 19's shipped copy gives `oauth_clients.py.shipped` byte for byte.
- [`check_registration_limits.py`](check_registration_limits.py) runs inside the built image (no
  network) and checks the three properties, answering a fixed sample of re-registrations and creates
  as janua#914 specifies.
- The private channel's build also proves that the image differs from the production pin by exactly
  these three files, with migrations and image configuration unchanged, before it signs.

## Exception record

| Field | Value |
|---|---|
| Approved by | the owner, in session, 2026-12-15 |
| Change | janua#913 (`74b9e6cc`), janua#914 (`855d38ed`) |
| Built as | a private release on the current production pin (filled in by the pin PR) |
| Hotfix digest | (filled in by the pin PR) |

## Remove

When the hold lifts, the first normal promotion ships `main` and supersedes this row: delete this
folder and its guard test in that promotion.
