# RFC 7523 jwt-bearer grant: hotfix image, production API row 19 (owner exception)

**Status (2026-12-11): built, signed and pinned in production
(`janua-api@sha256:7273f462…`).** Migration 023 was applied by hand and read
back on 2026-12-11, before the image. Row 18 (`sha256:81187bcc…`) is the
rollback. The full list of what production runs is in
[`../README.md`](../README.md).

## Why

janua#902 adds the RFC 7523 `urn:ietf:params:oauth:grant-type:jwt-bearer`
grant: one machine holding a registered P-256 private key obtains, with no
browser and no secret, a 15-minute access token for the one technical account
bound to its client ([`docs/jwt-bearer-grant.md`](../../../docs/jwt-bearer-grant.md)).
`promote-to-prod.yml` is held (`scripts/staging/promotion_runtime_guard.py`),
and promoting `main` would ship far more than this change, so the owner chose
this route on 2026-12-10: «Go with the hotfix row for janua#902».

**Nothing is provisioned by building or pinning this.** No jwt-bearer client,
account or key exists until a human platform admin registers one.

## What

[`Dockerfile`](Dockerfile) starts from the exact image production runs (row 18)
and adds ten layers, sixteen files. Their digests are in
[`files.sha256`](files.sha256).

| File in the image (`/app/…`) | Source | Production's copy (`PREVIOUS` = `ae191e86`, row 14's source) |
|---|---|---|
| `app/core/reserved_oauth_grants.py` | janua#902 | none (new) |
| `app/models/oauth_client_jwt_bearer.py` | janua#902 | none (new) |
| `app/routers/v1/oauth_client_jwt_bearer.py` | janua#902 | none (new) |
| `app/routers/v1/oauth_provider_jwt_bearer.py` | janua#902 | none (new) |
| `app/services/jwt_bearer_grant.py` | janua#902 | none (new) |
| `app/core/oauth_metadata.py` | janua#902 | the copy janua#902 changed |
| `app/core/redis_circuit_breaker.py` | janua#902 | the copy janua#902 changed |
| `app/main_routers.py` | janua#902 | the copy janua#902 changed |
| `app/routers/v1/oauth_provider_token.py` | janua#902 | the copy janua#902 changed |
| `app/schemas/oauth_client.py` | janua#902 | the copy janua#902 changed |
| `app/services/oauth_client_authority.py` | janua#902 | the copy janua#902 changed |
| `app/dependencies.py` | janua#883 (`a095134c`) | janua#883's parent's; differs by 27 added lines, none removed |
| `app/routers/v1/oauth_clients.py` | [`oauth_clients.py.shipped`](oauth_clients.py.shipped) | differs by exactly [`oauth_clients.diff`](oauth_clients.diff) |
| `app/routers/v1/oauth_provider_shared.py` | [`oauth_provider_shared.py.shipped`](oauth_provider_shared.py.shipped) | differs by exactly [`oauth_provider_shared.diff`](oauth_provider_shared.diff) |
| `app/services/oauth_client_service.py` | [`oauth_client_service.py.shipped`](oauth_client_service.py.shipped) | differs by exactly [`oauth_client_service.diff`](oauth_client_service.diff) |
| `alembic/versions/023_oauth_client_jwt_bearer.py` | janua#902 | none (new); a file only, see "Database" |

Why the three folder copies. On `main`, `oauth_clients.py` and
`oauth_client_service.py` also carry janua#885 (a public client gets no
secret) and `oauth_provider_shared.py` carries a docstring of janua#874;
production runs neither. So each folder copy is production's own file plus only
janua#902's hunks. The lines each `.diff` adds and removes are the lines
janua#902 adds and removes in that file, with one adaptation: in
`oauth_client_service.py` janua#902 edits a line janua#885 wrote. On
production's line the same rule is applied (a jwt-bearer client never receives
the plaintext of its placeholder secret: `return client, None if jwt_bearer else plain_secret`),
and the create signature becomes `Tuple[OAuthClient, Optional[str]]`, janua#885's
line verbatim, because the function can now return no secret.

Why `dependencies.py`. janua#902's admin routes import
`require_human_platform_admin`, which janua#883 added and production does not
have. Without it `app.main` fails to import and the pods never become ready.
janua#883's change to this file is additive (27 lines: the dependency and a
`human_only` flag that defaults to off), and `main`'s copy is exactly
production's plus those lines. Nothing else of janua#883 ships (not its route,
not its setting).

Verified on 2026-12-10 by rebuilding production's tree from git (row 14's
replay, then rows 15 to 18) and laying this row on it: `app.main` imports, the
discovery document gains exactly the grant, the route table gains exactly the
three admin routes, janua#902's 102 unit tests
(`tests/unit/routers/test_oauth_jwt_bearer_grant.py`,
`tests/unit/core/test_reserved_oauth_grants.py`) pass on that tree, and 31
related OAuth test files fail identically (3 failures and 10 errors, all of
them tests of `main`-only changes) with and without the row. Without
`dependencies.py` the same tree fails to import.

## What it changes in behaviour, before anyone registers a client

- Discovery (`/.well-known/openid-configuration` and
  `/.well-known/oauth-authorization-server`) lists
  `urn:ietf:params:oauth:grant-type:jwt-bearer` in `grant_types_supported`.
  Every other field is unchanged.
- `POST /api/v1/oauth/token` with that grant type answers
  `400 invalid_grant: assertion refused` for every request, since no client can
  hold the grant yet. A malformed assertion is refused before any database or
  Redis access. Every other grant type takes the same path as before.
- `PATCH /api/v1/oauth/clients/{id}` with an unknown grant type in
  `grant_types` now gets 422 (it accepted any string before). Registration
  already validated grant types.
- New admin routes `PUT`/`GET /api/v1/oauth/clients/{id}/jwt-bearer` and
  `DELETE …/jwt-bearer/keys/{kid}`, for a human platform admin only.
- A token with `token_use: jwt_bearer` presented as the SSO session is refused.
  No such token exists before a client is registered.
- Sign-in, the code, refresh and client-credentials grants, and the tokens
  they mint do not change.

## Database and the order

Migration 023 creates one new, empty table, `oauth_client_jwt_bearer_bindings`,
and changes no existing table, column, index or grant. Promote runs no alembic,
and this image runs none either. The entrypoint runs `alembic heads`, which
needs exactly one head: with 023 in the image the head is 023. The schema change
is the reviewed operator SQL
[`docs/ops/sql/023_oauth_client_jwt_bearer.sql`](../../../docs/ops/sql/023_oauth_client_jwt_bearer.sql),
applied by hand like 017 to 022.

Either order is safe for availability:

- this image on a database without 023: only the grant and its admin routes
  read the table. The grant refuses (`binding_unavailable`, proven in the
  image by the workflow and by janua#902's missing-table test), and the admin
  routes answer 503. Every other flow is unchanged.
- 023 on a database whose image is row 18: nothing reads the table.

Recommended: **SQL first, then the image**. The image then arrives on a
database where the grant it advertises can work, and the only production
change that touches existing tables (the short foreign-key locks the
`CREATE TABLE` takes on `oauth_clients` and `users`, bounded by the file's 5 s
`lock_timeout`) happens on its own, while row 18 is still running, where it
is easiest to read and retry.

## Proof (the workflow, before signing)

1. The Dockerfile is the `FROM` and the ten reviewed `COPY` layers.
2. Every shipped file matches `files.sha256`. janua#902's merge commit is on
   `main` (found by its subject; a squash or merge commit, not a rebase), and
   `main`'s copies are still its copies. The six in-place files at `PREVIOUS`
   are the copies janua#902 changed (`MAIN_BEFORE`, `17dff178`).
   `dependencies.py` is `PREVIOUS`'s plus janua#883's 27 added lines. The five
   new modules and 023 are absent at `PREVIOUS`. Each folder copy differs from
   `PREVIOUS`'s file by exactly its `.diff`.
3. The base is signed by row 18's workflow on `main`. Production still pins it.
   Its copies of the ten modified files are `PREVIOUS`'s, and the new files and
   023 are absent from it.
4. The built image has ten more layers and is the base plus exactly the sixteen
   files (`diff -r` of `/app/app` and of the migrations).
5. [`check_jwt_bearer.py`](check_jwt_bearer.py) runs in both images (`--network none`,
   read-only) and the runner compares the two snapshots. Both import
   `app.main`. Discovery gains exactly the grant and nothing else changes. The
   route table gains exactly the three admin routes and loses none. An
   unsupported grant gets the base's answer. A garbage assertion gets
   `400 invalid_grant: assertion refused` with the database and Redis
   untouched. The binding read on a database without the table refuses
   (`binding_unavailable`).
6. janua#902's unit tests run on the image's own `/app/app` (production's tree
   with this row), not on `main`'s.

## Steps

The full owner runbook, with readbacks, is in the pull request that prepared
this folder. In short, after janua#902 and this folder are merged:

1. Readback, then the operator SQL, then readback (owner, in the database pod).
2. Build: `gh workflow run hotfix-janua-api-jwt-bearer.yml --repo madfam-org/janua --ref main -f reason="..."`.
3. Pin: a separate PR changes only the `janua-api` digest in
   `k8s/overlays/production/kustomization.yaml` to the digest the run's
   "Sign image with cosign" step prints, and fills in this record.
4. Check after it rolls: the pods run the pinned digest, discovery lists the
   grant, a garbage assertion gets the 400, readiness answers, and a person's
   sign-in still works.
5. Ledger: a reviewed PR moves `apps/api/alembic/PROD_ALEMBIC_STATE.json` to
   `023_oauth_client_jwt_bearer` with the SQL's readback.

## Exception record

| | |
|---|---|
| Approved by | Owner, 2026-12-10 (in session): «Go with the hotfix row for janua#902». Scope: janua#902's application files and migration file, with janua#883's additive dependency it imports, on top of production's row 18 |
| Built by | [run 48702389149](https://github.com/madfam-org/janua/actions/runs/48702389149), built, verified and signed from `main` at `bcb9c4d0a` on 2026-12-11 |
| Hotfix digest | `sha256:7273f462f035b8aaa0010d414e813fb969dee742af46fa97203614a1d0d96a8f` |
| Replaces | `sha256:81187bcccd25d83606bf34f485d472726f8924f3b0fd704c417f0829af744e41` (row 18) |
| Delta | sixteen files, `files.sha256`: janua#902's, `dependencies.py` at `a095134c` (janua#883), three folder copies, `023_oauth_client_jwt_bearer.py` |

## Rollback

Re-pin row 18's digest, `sha256:81187bcccd25d83606bf34f485d472726f8924f3b0fd704c417f0829af744e41`,
in `k8s/overlays/production/kustomization.yaml`. Leave the table: row 18 never
reads it. Tokens the grant already issued stay valid at their consumers until
they expire (15 minutes at most); row 18 issues no new ones. To stop a client
before the re-pin rolls, a platform admin removes its keys
(`DELETE …/jwt-bearer/keys/{kid}`) or deactivates the client. Do not drop the
table while any image carrying this row runs.

## Remove

Delete this folder, `.github/workflows/hotfix-janua-api-jwt-bearer.yml` and
`apps/api/tests/unit/core/test_hotfix_janua_api_jwt_bearer.py` in the first
normal promotion after the hold lifts.
