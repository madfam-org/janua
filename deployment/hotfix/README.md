# What production runs: base promotion plus hotfix images

`promote-to-prod.yml` is held until isolated staging is proven
(`scripts/staging/promotion_runtime_guard.py`,
[`docs/runbooks/isolated-staging-activation.md`](../../docs/runbooks/isolated-staging-activation.md)).
Since 2026-11-11 every change that reached production did so as an
**owner-exception hotfix image**: the image production ran, plus only the
reviewed files of one change, proven by its workflow before signing. Each
folder here is one such image; its README holds the reason, the proof steps
and the exception record (who approved it, the build run, the digest it
replaced). This page is the index: read it to answer "what code is in
production?" without walking the chain record by record.

**Current production pin** for `janua-api` in the production overlay
is `ghcr.io/madfam-org/janua-release@sha256:b9d1f54fb9327dad5d7a9b91da594f362b144abd746fd9cb28ff75020b284ca2`
([private release 16](janua-api-private-16/README.md), based on private release 15).
Private release 11 was built and never pinned; release 13 is its six files, built again on release 12.
Rebuild any successor on the current pin.

## The chain, oldest first

**Base.** The last normal promotion, 2026-11-03 (`4d0b8ef1`, "promote
8dc7029"): `janua-api@sha256:7c9076615ad8345c88b8093e660a4484dd3ff6f0b9d43b11c28a9d85c5884676`,
whose application code and migrations are the tree at `b16869d7` (janua#757).
Every hotfix workflow re-proves this (`BASE_SOURCE` in its `env`).

Each row starts from the image of the row above it. "Source" is the commit the
files are taken from (the workflow's `*_SOURCE`); "Files" are paths under
`apps/api/app/` unless marked.

| # | Folder | Change(s) | Source | Files | Digest | Pinned by |
|---|---|---|---|---|---|---|
| 1 | [`janua-api-reserved-boundaries`](janua-api-reserved-boundaries/README.md) | #758, #775, #781, #782, #788; #762's discovery fix | `ee7668b8` | `core/reserved_oauth_boundaries.py`, `core/oauth_metadata.py` | `sha256:b6e16fa5…` | #789 (2026-11-11) |
| 2 | [`janua-api-map-chatgpt`](janua-api-map-chatgpt/README.md) | #792 | `ae7a3f50` | `core/protected_resources.py`, `services/client_id_metadata.py` | `sha256:ae28948d…` | #794 (2026-11-12) |
| 3 | [`janua-api-org-bound-login`](janua-api-org-bound-login/README.md) | #795 | `6f3b9b1a` | `auth/tenant_login_context.py`, `auth/hosted_security.py` | `sha256:f97bddd8…` | #797 (2026-11-13) |
| 4 | [`janua-api-org-role-shape`](janua-api-org-role-shape/README.md) | #801, #802 | `0742d02a` | `services/org_claims_service.py`, `services/role_service.py`, `services/organization_member_service.py` | `sha256:99f354a9…` | #805 (2026-11-15) |
| 5 | [`janua-api-entitlement-source`](janua-api-entitlement-source/README.md) | #811 | `7c6150ff` | `models/__init__.py` | `sha256:cf723284…` | #812 (2026-11-15) |
| 6 | [`janua-api-reservations-2`](janua-api-reservations-2/README.md) | #798, #799, #800, #801, #806 | `393a95b2` | `core/reserved_oauth_boundaries.py`, `services/client_privacy_notices.py`, `auth/hosted_locale.py`, `routers/v1/auth.py`, `config.py` | `sha256:78efc789…` | #813 (2026-11-15) |
| 7 | [`janua-api-json-encoding`](janua-api-json-encoding/README.md) | #815 | `e9442f2f` | `models/types.py` | `sha256:9bac9212…` | #816 (2026-11-16) |
| 8 | [`janua-api-webhooks`](janua-api-webhooks/README.md) | #817 | `505683db` | `services/webhooks.py`, `routers/v1/webhooks.py` | `sha256:1b1e28de…` | #818 (2026-11-16) |
| 9 | [`janua-api-primary-organization`](janua-api-primary-organization/README.md) | #822 | `54fbf9bf` | `models/user_primary_organization.py`, `schemas/primary_organization.py`, `routers/v1/internal_primary_organization.py`, `services/org_claims_service.py`, `services/audit_logger.py`, `main.py` (the folder's copy), `alembic/versions/022_user_primary_organization.py` | `sha256:cd6e19df…` | #824 (2026-11-16) |
| 10 | [`janua-api-contain-roles-guest`](janua-api-contain-roles-guest/README.md) | #826 | `35a37b6f` | `core/reserved_oauth_boundaries.py`, `routers/v1/guest.py` | `sha256:507e76f5…` | #828 (2026-11-16) |
| 11 | [`janua-api-hosted-locale`](janua-api-hosted-locale/README.md) | #814, #820 | `dbacd843` | `auth/hosted_locale.py`, `routers/v1/auth.py`; `routers/v1/oauth_provider.py` from the folder's `oauth_provider.py.shipped` | `sha256:b9396f85…` | #831 (2026-11-17) |
| 12 | [`janua-api-public-silent-auth`](janua-api-public-silent-auth/README.md) | #833 | `85f3e832` | `routers/v1/oauth_provider.py` from the folder's `oauth_provider.py.shipped` | `sha256:44c4310d…` | #835 (2026-11-18) |
| 13 | [`janua-api-login-double-submit`](janua-api-login-double-submit/README.md) | #841 | `75dd0eea` | `auth/hosted_locale.py`, `auth/tenant_login_context.py`, `routers/v1/auth.py` | `sha256:2bbee189…` | janua#843 (2026-11-19) |
| 14 | [`janua-api-edge-hardening`](janua-api-edge-hardening/README.md) | #844, #845, #846, #847, #848, #850, #851, #852, #853 | `ae191e86` | `apps/api/app` at the source (40 files: 30 added, 10 modified, the folder's `shipped_files.txt`) except seven files kept at production's copies (`kept_files.txt`); `routers/v1/oauth_provider_shared.py` from the folder's `oauth_provider_shared.py.shipped` (without janua#801's `roles` filter) | `sha256:046d4686…` | pin PR of 2026-11-21 |
| 15 | [`janua-api-roles-filter`](janua-api-roles-filter/README.md) | janua#801's filter in the OIDC handler (the hunk row 14 left out) | `ae191e86` | `routers/v1/oauth_provider_shared.py` | `sha256:0b8b5cfd…` | pin PR of 2026-11-21 |
| 16 | [`janua-api-expires-in`](janua-api-expires-in/README.md) | #860 | `2dc62eeb` | `routers/v1/oauth_provider_grants.py` | `sha256:a5671007…` | pin PR of 2026-11-24 |
| 17 | [`janua-api-panal-scope`](janua-api-panal-scope/README.md) | #882 | `cd7c54fa` | `core/reserved_oauth_boundaries.py` | `sha256:eeef7c28…` | pin PR of 2026-12-06 |
| 18 | [`janua-api-depot-membership`](janua-api-depot-membership/README.md) | #898 | `cc55b8dc` | `routers/v1/oauth_provider_data_api.py`, two registration lines in `routers/v1/oauth_provider.py` | `sha256:81187bcc…` | pin PR of 2026-12-09 |
| 19 | [`janua-api-jwt-bearer`](janua-api-jwt-bearer/README.md) | #902 (owner approval 2026-12-10); #883's additive `require_human_platform_admin` it imports | #902's merge (content: the folder's `files.sha256`); `a095134c` | `core/reserved_oauth_grants.py`, `models/oauth_client_jwt_bearer.py`, `routers/v1/oauth_client_jwt_bearer.py`, `routers/v1/oauth_provider_jwt_bearer.py`, `services/jwt_bearer_grant.py`, `core/oauth_metadata.py`, `core/redis_circuit_breaker.py`, `main_routers.py`, `routers/v1/oauth_provider_token.py`, `schemas/oauth_client.py`, `services/oauth_client_authority.py`, `dependencies.py`; `routers/v1/oauth_clients.py`, `routers/v1/oauth_provider_shared.py` and `services/oauth_client_service.py` from the folder's `.shipped` copies (production's copy plus only #902's hunks); `alembic/versions/023_oauth_client_jwt_bearer.py` (file only) | `sha256:7273f462…` | pin PR of 2026-12-11 |
| 19a | [Private release 01](janua-api-private-01/README.md) | API maintenance | Private | One file | `sha256:616a4f23…` | Private release pin |
| 19b | [Private release 02](janua-api-private-02/README.md) | API maintenance | Private | Private | `sha256:4fc3b677…` | Private release pin |
| 19c | [Private release 03](janua-api-private-03/README.md) | #919 | `e3bf38b2` | `core/protected_resources.py` | `sha256:a44646f4…` | Private release pin |
| 19d | [Private release 04](janua-api-private-04/README.md) | API maintenance | Private | One file | `sha256:2d235690…` | Private release pin |
| 19e | [Private release 05](janua-api-private-05/README.md) | #925 | `6d37d1a7` | `routers/v1/organization_members.py` | `sha256:4aa39fd8…` | Private release pin |
| 19f | [Private release 06](janua-api-private-06/README.md) | API maintenance | Private | `routers/v1/invitations.py` | `sha256:8c17e0c0…` | Private release pin |
| 19g | [Private release 07](janua-api-private-07/README.md) | #931 | `c0a913e8` | `services/auth_service.py`, `auth/authentication_assurance.py`, `routers/v1/oauth_provider_grants.py`, `routers/v1/oauth_provider_resource_tokens.py` | `sha256:566e6310…` | Private release pin |
| 19h | [Private release 08](janua-api-private-08/README.md) | #933 | `c5de0189`; `routers/v1/admin.py` is production's copy with #933's hunk | `services/token_revocation.py`, `services/auth_account_methods.py`, `routers/v1/sessions.py`, `routers/v1/devices.py`, `routers/v1/admin.py` | `sha256:6a02da29…` | Private release pin |
| 19i | [Private release 09](janua-api-private-09/README.md) | API maintenance | Private | `routers/v1/guest.py`, `routers/v1/guest_invites.py` | `sha256:d4c45393…` | Private release pin |
| 19j | [Private release 10](janua-api-private-10/README.md) | #941 | `553937a0` | `routers/v1/organization_members.py` | `sha256:38d104d2…` | Private release pin |
| 19k | [Private release 12](janua-api-private-12/README.md) | API maintenance | Private | `services/webhooks.py`, `routers/v1/webhooks.py` | `sha256:725cea00…` | Private release pin |
| 19l | [Private release 13](janua-api-private-13/README.md) | What the dashboard's passkey, roles, people and billing screens ask of the API | #955, #956, #957, #960 | `routers/v1/roles.py`, `routers/v1/passkeys.py`, `routers/v1/checkout_dhanam.py`, `routers/v1/organizations/schemas.py`; `routers/v1/admin.py` and `routers/v1/organizations/core.py` are production's copies with the new change only | `sha256:36ffc392…` | Private release pin |
| 19m | [Private release 14](janua-api-private-14/README.md) | `user.created` says which app and organization a new account came through and whether the person said they are 18 or older | #967, #969 | `routers/v1/auth_signin.py`, `routers/v1/auth_schemas.py`; `routers/v1/auth.py` is production's copy with the renamed import only | `sha256:9c084f57…` | Private release pin |
| 19n | [Private release 15](janua-api-private-15/README.md) | The audit log clean-up route is removed; a purge of sessions that ended long ago, off by default | #972, #974 | `routers/v1/audit_logs.py`, `services/session_purge.py`, `services/token_revocation.py` | `sha256:f483f28a…` | Private release pin |
| 19o | [Private release 16](janua-api-private-16/README.md) | The password recovery pages lead back to the dashboard or the admin app | #979 | `routers/v1/auth_recovery.py`, `auth/hosted_locale.py`; `routers/v1/auth_shared.py` and `config.py` are production's copies with the new change only | `sha256:b9d1f54f…` | Private release pin |
| 20 | [`janua-api-brand-scopes`](janua-api-brand-scopes/README.md) | #908 (owner approval LG-13, 2026-12-12) | `070ea486` | `core/reserved_oauth_boundaries.py` | superseded; shipped in private release 02 (row 19b) | — |

Row 19 (owner approval 2026-12-10) was built and pinned on 2026-12-11: production
serves the jwt-bearer grant, and no client can use it until a human platform admin registers one.

A later row overrides an earlier one for the same path (row 2, re-laid
identically by row 14, then row 19c, for `core/protected_resources.py`;
row 1, then row 6,
then row 10, then row 14's whole-tree lay, then row 17, for
`core/reserved_oauth_boundaries.py`; row 4, then row 9, for
`services/org_claims_service.py`; row 6, then row 11, then row 13, for
`routers/v1/auth.py` and `auth/hosted_locale.py`; row 3, then row 13, for
`auth/tenant_login_context.py`; row 11, then row 12, for
`routers/v1/oauth_provider.py`; row 14, then row 15, then row 19 once pinned, for
`routers/v1/oauth_provider_shared.py`; row 14's whole-tree lay, then row 19e, then row 19j,
for `routers/v1/organization_members.py`; row 14's whole-tree lay, then row 19f, for
`routers/v1/invitations.py`; row 14's whole-tree lay, then row 19g, for
`services/auth_service.py`, `auth/authentication_assurance.py` and
`routers/v1/oauth_provider_resource_tokens.py`; row 16, then row 19g, for
`routers/v1/oauth_provider_grants.py`; row 14's whole-tree lay, then row 19h, for
`services/token_revocation.py` (which row 19n replaces again), `services/auth_account_methods.py`,
`routers/v1/sessions.py`, `routers/v1/devices.py` and `routers/v1/admin.py` (which row 19l
replaces again); row 14's whole-tree lay, then row 19n, for `routers/v1/audit_logs.py`; row 14's whole-tree lay, then row 19o, for the four files of that row; row 14's whole-tree lay, then row 19l, for the other five files of that row;
row 14's whole-tree lay, then row 19m, for `routers/v1/auth.py`, `routers/v1/auth_signin.py`
and `routers/v1/auth_schemas.py`; row 8, then row 19k, for `services/webhooks.py` and `routers/v1/webhooks.py`; row 14's
whole-tree lay, then row 19i, for `routers/v1/guest.py` and
`routers/v1/guest_invites.py`; row 14 lays the whole of `apps/api/app` at
its source over row 13, so every file it does not keep at production's copy is
the source's). The exact replay, in this order, is the step
"Base image is BASE_SOURCE plus the earlier hotfix files" of
[`.github/workflows/hotfix-janua-api-edge-hardening.yml`](../../.github/workflows/hotfix-janua-api-edge-hardening.yml),
which `diff -r`s it against the running image before every build. The next
hotfix copies that step and adds its own row.

[`janua-api-762`](janua-api-762/README.md) was never pinned on its own (no
production pin between the base and row 1): its one file (`core/oauth_metadata.py`) shipped inside row 1.

**Database.** Migrations are not run by these images (promote runs no
alembic; rows 9 and 19 carry their migration as a file only). Production records `022_user_primary_organization`, applied by hand
on 2026-11-16 (janua#825,
[`apps/api/alembic/PROD_ALEMBIC_STATE.json`](../../apps/api/alembic/PROD_ALEMBIC_STATE.json)).
Row 19 needs `023_oauth_client_jwt_bearer`, applied by hand with
[`docs/ops/sql/023_oauth_client_jwt_bearer.sql`](../../docs/ops/sql/023_oauth_client_jwt_bearer.sql)
(either order is safe; its README recommends the SQL first).

**Not in production.** Everything merged to `main` that no pinned row above
lists, including janua#792's
comment and janua#801's `roles` claim filter in
`routers/v1/oauth_provider.py` (rows 11 and 12 ship production's own copy
of that file plus only their merge's hunks, not `main`'s; row 14 ships
`routers/v1/oauth_provider_shared.py`, where the filter lives after the split,
without it), and the seven files row 14 keeps at production's copies (its
`kept_files.txt`).

## Remove

When the hold lifts, the first normal promotion ships `main` and supersedes
every row; delete each folder, its workflow and its guard test in that
promotion (each README's "Remove" section), and this index with them.
