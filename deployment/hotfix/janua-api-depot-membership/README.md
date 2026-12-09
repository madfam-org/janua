# Depot human membership reader, production API row 18

The owner authorized this API-only release after green checks on 9 December 2026.
The exception covers the new Depot membership read and its registration in the
OAuth router, on top of row 17. The regular promotion is held by Janua's
[isolated staging guard](../../../scripts/staging/promotion_runtime_guard.py).

The reviewed [source change](https://github.com/madfam-org/janua/pull/898)
at `cc55b8dcafd1039b8e3e55859b70bfe01a06d5d1` defines the [membership contract](../../../docs/reference/PROTECTED_RESOURCES_AND_MCP_CLIENTS.md#enclii-depot-data-api).
The base image is `ghcr.io/madfam-org/janua-api@sha256:eeef7c28e7b2fb3e948296b6c656452dfa84bdb1d06ec6581705ddbc3b437379`.
The Dockerfile adds `app/routers/v1/oauth_provider_data_api.py` and updates
`app/routers/v1/oauth_provider.py` to register that route. No migration or
tenant provisioning is required.

## Reproduce the release

1. Confirm the source and workflow PRs are green and merged. Dispatch the
   [reviewed workflow](../../../.github/workflows/hotfix-janua-api-depot-membership.yml)
   from `main`, supplying the owner-authorized reason. For a fresh checkout,
   run the following after authenticating GitHub CLI with release access.

   ```sh
   gh workflow run hotfix-janua-api-depot-membership.yml --repo madfam-org/janua --ref main -f reason="Approved Depot membership row 18 after green source and release checks"
   ```
2. The workflow checks the current production API pin, the row-17 signature and
   the router in the pulled base image. It compares the candidate image's
   application tree and migrations with the allowed two-file delta. An offline
   test inside the candidate uses a synthetic RSA-signed access token, actual
   SQLAlchemy membership rows and an in-memory revocation fixture. The tests
   cover a current member, membership removal, an absent bearer and token
   revocation. The workflow signs the image after these checks.
3. In a separate PR, set only the API digest in the production overlay and
   record the workflow run and digest below. After green checks and merge,
   verify the API deployment and ready pod digest through Enclii. An anonymous
   request to the new endpoint must answer 401 with `Cache-Control: no-store`.
   Check the existing OIDC discovery and readiness routes.

   ```sh
   enclii ops apps status janua-services --json
   enclii ops pods diagnose janua-api --namespace janua --json
   ```

   Compare the Ready API container’s registry image ID with the signed digest.
   The separate `janua-staging` application and its qualification guard keep
   their own deployment state.

## Release record

- The build receipt and production digest are recorded by the pin PR.
- To roll back this API change, restore the row-17 digest above. The schema
  has no rollback step.
