# Dhanam brand directory scopes reserved: hotfix image (owner exception)

**Status (2026-12-16): superseded; shipped in private release 02 (row 19b).** This image
was never built or pinned: its base, row 19, is no longer production's image, so building on
it would have dropped changes production already runs. janua#908's change reached production
in private release 02, built on production's image. This folder's build workflow has been
removed. The rest of this page records the change as
approved; the proof script stays as the reference check for it.

Owner approval: ruling
LG-13 of 2026-12-12 («Approve row 20»), recorded in internal-devops
`decisions/2026-12-07-provider-logos-rfc-0083-owner-rulings.md`. The full list of what
production runs is in [`../README.md`](../README.md).

## Why

janua#908 (merged 2026-12-12 as `070ea486`) reserved the OAuth scopes `dhanam-brands:read`
and `dhanam-brands:propose`, which open Dhanam's brand directory (RFC 0083, provider logos),
by adding them to `DHANAM_SCOPES` in `apps/api/app/core/reserved_oauth_boundaries.py` (and so
to `RESERVED_SCOPES`, the union built from it). `promote-to-prod.yml` is held, so production
does not have it. The directory is global and has no grant table: Dhanam never reads the
token's organization to scope these, so the Janua scope is the whole right. Until production
reserves them, any organization admin could register a client carrying them, and
`dhanam-brands:propose` can CREATE directory entries. The registry's rule is that a machine
scope is reserved and deployed **before** any client carrying it is provisioned
(Tulana's `tulana-dhanam-cogs` gets both under ruling LG-16).

## What

[`Dockerfile`](Dockerfile) starts from the exact image production runs (row 19) and adds one
layer: `apps/api/app/core/reserved_oauth_boundaries.py` at `SOURCE` (`070ea486`, janua#908's
merge; the file on `main` is still exactly that copy). Production's copy is the same file at
`cd7c54fa` (`PREVIOUS`, row 17's source); rows 18 and 19 shipped other files.

Verified on 2026-12-12 from `origin/main`:

- `git log cd7c54fa..070ea486 -- apps/api/app/core/reserved_oauth_boundaries.py` lists one
  commit, `070ea486` (janua#908);
- `git diff cd7c54fa 070ea486 -- <file>` is janua#908's own hunk: 13 lines added, 1 removed,
  the `DHANAM_SCOPES` comment extended and the two scopes added to the set.

Nothing else changes: no other file, package, migration or setting.

**What it changes in behaviour.** Registering a client with either scope in
`allowed_scopes`, or editing a client so that it carries one, needs a platform admin
(`services/oauth_client_authority.py`); an organization admin gets 403. Token issuance is
unchanged. No client carries either scope yet. No migration.

## Proof (the workflow, before signing)

1. The Dockerfile is the `FROM` and the one `COPY`, nothing else.
2. The module on `main` is `SOURCE`'s; between `PREVIOUS` and `SOURCE` only `SOURCE` itself
   touched it, `SOURCE`'s parent still had `PREVIOUS`'s copy, and the difference is 13 added
   and 1 removed lines.
3. The base is signed by row 19's workflow on `main` and carries `PREVIOUS`'s copy.
4. The built image has one added layer and differs from the base by that one file; migrations
   unchanged.
5. [`check_brand_scopes.py`](check_brand_scopes.py), run inside the base and the new image:
   discovery untouched; every registry set of the base is a subset of the new one; the only
   gains are `dhanam-brands:propose` and `dhanam-brands:read`, in `DHANAM_SCOPES` and the sets
   built from it; every other public value and function unchanged; the registration path
   reserves both scopes on the new image and neither on the base, with identical answers for a
   fixed sample.

Then cosign signs it. Nothing is pinned by the workflow: production changes only through the
reviewed PR that sets this digest as the production `janua-api` pin.

## Exception record

| Field | Value |
|---|---|
| Approved by | the owner, ruling LG-13, 2026-12-12 |
| Change | janua#908 (`070ea486`) |
| Base | row 19, `sha256:7273f462…` |
| Build run | none (superseded) |
| Digest | none (superseded) |
