# Panal publisher scope reserved: hotfix image (owner exception)

**Status (2026-12-06): built and pinned.** Production runs this row,
`janua-api@sha256:eeef7c28…`, on top of row 16. The full list of what production runs is in
[`../README.md`](../README.md).

## Why

janua#882 (merged 2026-12-04 as `cd7c54fa`) reserved the OAuth scope
`nauta-plinth-alerts:publish`, which Nauta accepts from org-bound Panal
publishers, by adding it to `NAUTA_SCOPES` in
`apps/api/app/core/reserved_oauth_boundaries.py` (and so to `RESERVED_SCOPES`,
the union built from it). `promote-to-prod.yml` is held, so production does not
have it: until it does, any organization admin can register or edit a client of
their organization carrying that scope, and Nauta's own checks (the token's
signed `org_id` and the approved client-to-module and organization binding) are
the only gate. The registry's own rule is that a machine scope is reserved and
deployed **before** any client carrying it is provisioned.

## What

[`Dockerfile`](Dockerfile) starts from the exact image production runs (row 16)
and adds one layer: `apps/api/app/core/reserved_oauth_boundaries.py` at
`SOURCE` (`cd7c54fa`, janua#882's merge; the file on `main` is still exactly
that copy, while other files under `apps/api/app` have moved on and are not
shipped). Production's copy is the same file at `ae191e86` (`PREVIOUS`): row 14
laid `apps/api/app` at `ae191e86` and does not keep this file at an older copy
(it is not in row 14's `kept_files.txt`), and rows 15 and 16 shipped other files.

Re-verified on 2026-12-06 from `origin/main` `acac3322`:

- `git log ae191e86..origin/main -- apps/api/app/core/reserved_oauth_boundaries.py`
  lists one commit, `cd7c54fa` (janua#882);
- `git diff ae191e86 cd7c54fa^ -- <file>` is empty, so `git diff ae191e86 cd7c54fa -- <file>`
  is janua#882's own hunk: 10 lines added, 6 removed, the `NAUTA_SCOPES` comment
  rewritten and `"nauta-plinth-alerts:publish"` added to the set.

Nothing else changes: no other file, package, migration or setting.

**What it changes in behaviour.** Registering a client with
`nauta-plinth-alerts:publish` in `allowed_scopes`, or editing a client so that
it carries it, or editing or rotating a client that already carries it, needs a
platform admin (`services/oauth_client_authority.py`); an organization admin
gets 403. Token issuance is unchanged: a client that already holds the scope
keeps getting tokens with it, and grants through the internal-key scope route
are unaffected. One side effect: a public client marked for silent sign-in that
asks for this scope would need the person's consent once (reserved scopes are
never pre-consented); no such client is expected for a machine scope. No
migration.

## Proof (the workflow, before signing)

1. The Dockerfile is the `FROM` and the one `COPY`, nothing else.
2. The module on `main` is `SOURCE`'s; between `PREVIOUS` and `SOURCE` only
   `SOURCE` itself touched it, `SOURCE`'s parent still had `PREVIOUS`'s copy,
   and the difference is 10 added and 6 removed lines that add the scope once.
3. The base is signed by row 16's workflow on `main` and carries `PREVIOUS`'s
   copy of the module.
4. The built image has one added layer and differs from the base by that one
   file (`diff -r` of `/app/app`); migrations unchanged.
5. [`check_panal_scope.py`](check_panal_scope.py) runs in both images (importing
   the whole application and the registration check) and then compares the two
   snapshots on the runner: discovery builds and its modules do not name the
   registry; (a) every public frozenset of the base is a subset of the same set
   in the hotfix and none disappears or appears; (b) the only gain is
   `nauta-plinth-alerts:publish`, in `NAUTA_SCOPES` and in every set that
   contained all of `NAUTA_SCOPES` on the base (`RESERVED_SCOPES`), and every
   other public value, name and function source is unchanged; (c)
   `is_reserved_scope`, `reserved_fields` and `client_is_reserved` say reserved
   for the scope on the hotfix and not on the base, and give identical answers
   for a fixed sample of scopes, audiences and names from
   `tests/unit/core/test_reserved_oauth_boundaries.py`.

Locally, against the two copies of the file:

```bash
git show ae191e86:apps/api/app/core/reserved_oauth_boundaries.py > /path/to/scratch/base.py
git show cd7c54fa:apps/api/app/core/reserved_oauth_boundaries.py > /path/to/scratch/new.py
cd apps/api
PYTHONPATH=. python ../../deployment/hotfix/janua-api-panal-scope/check_panal_scope.py --module-file /path/to/scratch/base.py > /path/to/scratch/base.txt
PYTHONPATH=. python ../../deployment/hotfix/janua-api-panal-scope/check_panal_scope.py --module-file /path/to/scratch/new.py > /path/to/scratch/new.txt
python3 ../../deployment/hotfix/janua-api-panal-scope/check_panal_scope.py --compare /path/to/scratch/base.txt /path/to/scratch/new.txt
```

(The snapshots need the API's dependencies and the same environment variables
the workflow passes to `docker run`; the compare is standard library only.
`tests/unit/core/test_hotfix_janua_api_panal_scope.py` runs the same proof.)

## Caution before any publisher client is registered

Production has not reserved this scope so far, so an organization admin could
already have registered a client carrying it. Before any Panal publisher client
is registered (and before or right after this row is pinned), someone must run
the existing read-only audit `apps/api/scripts/audit_reserved_oauth_clients.py`
against production; it lists this scope since janua#882. Any client it reports
carrying `nauta-plinth-alerts:publish` that a platform admin did not register
must be reviewed before Nauta accepts its snapshots. Pinning this row does not
remove the scope from an existing client; it only stops a non-admin from adding
it or editing such a client.

## Steps (only after the owner's decision)

1. Build: `gh workflow run hotfix-janua-api-panal-scope.yml --repo madfam-org/janua --ref main -f reason="..."`.
2. Pin: a separate PR changes only the `janua-api` digest in
   `k8s/overlays/production/kustomization.yaml` to the digest the run's
   "Sign image with cosign" step prints, and fills in this record. After it
   rolls: the pods run the pinned digest, discovery and readiness answer, and a
   sign-in still works.

## Exception record

| | |
|---|---|
| Approved by | Owner, 2026-12-06 (in session): asked «Ship the publisher scope to production Janua as hotfix row 17 (janua#889)?», answered «Yes, row 17». Scope: janua#882's one file, on top of production's row 16 |
| Built by | [run 47696550241](https://github.com/madfam-org/janua/actions/runs/47696550241) from `main` `4b5c4b1e` (janua#889); every proof step passed |
| Hotfix digest | `sha256:eeef7c28e7b2fb3e948296b6c656452dfa84bdb1d06ec6581705ddbc3b437379` |
| Replaces | `sha256:a56710072741383901904b79d35ac08367e7afaf3e94337b5d86d9a21ac00337` (row 16, janua#862) |
| Delta | `apps/api/app/core/reserved_oauth_boundaries.py` at `cd7c54fa` |

## Rollback

Re-pin row 16's digest, `sha256:a56710072741383901904b79d35ac08367e7afaf3e94337b5d86d9a21ac00337`,
in `k8s/overlays/production/kustomization.yaml`. The row adds no migration, so
nothing else needs undoing.

## Remove

Delete this folder, `.github/workflows/hotfix-janua-api-panal-scope.yml` and
`apps/api/tests/unit/core/test_hotfix_janua_api_panal_scope.py` in the first
normal promotion after the hold lifts.
