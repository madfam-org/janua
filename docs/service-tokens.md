# Janua Service Tokens (machine-to-machine auth)

Cross-service identity for the RFC 0024 §P4 consolidations:

| Flow | Service client | Scope | Token audience | Resource server |
|---|---|---|---|---|
| Zavlo → Karafiel CFDI bridge (§P4.2) | `zavlo-cfdi-emitter` | `cfdi:issue` | `karafiel-api` | Karafiel API |
| RouteCraft → Dhanam billing (§P4.3) | `routecraft-billing-relay` | `billing:events` | `dhanam-api` | Dhanam API |
| Karafiel bank mirror → Dhanam bank-ledger read (one business space, bound by a Dhanam reader grant; org-bound) | `karafiel-dhanam-bank-ledger` | `dhanam-bank-ledger:read` (reserved) | `dhanam-api` | Dhanam bank-ledger API |
| Karafiel tax obligations → Dhanam planned payments (RFC 0055 Phase 1.5, bound by a Dhanam scheduled-payments writer grant; org-bound) | `karafiel-dhanam-scheduled-payments` | `dhanam-scheduled-payments:write` (reserved) | `dhanam-api` | Dhanam scheduled-payments API |
| Selva inference usage → Dhanam cost events (source `selva`, bound by a Dhanam writer grant; org-bound) | `selva-dhanam-cost-events` | `dhanam-cost-events:write` (reserved) | `dhanam-api` | Dhanam cost-events API |
| Nauta → Karafiel legal drafts (D3.5) and fiscal edge | `nauta-legal-drafts` | `legal:draft`, `legal:client-profile`, `fiscal:invoice`, `fiscal:csf-intake` | `karafiel-api` | Karafiel API |
| Nauta → PhyndCRM cockpit reads (engagements + contacts, read only; org-bound to the organization phynd-crm pins as `PHYND_CRM_MACHINE_JANUA_ORG_ID`) | `nauta-phynd-crm` | `phynd-crm-engagements:read` (reserved) | `phynd-crm` (reserved; the staff SSO audience `phynd-crm-api` is not) | PhyndCRM tRPC |
| Forj → Yantra4D catalog render | `forj-catalog-materializer` | `yantra4d:render` | `yantra4d-api` | Yantra4D render API |
| Pravara MES → Yantra4D STEP export | `pravara-yantra4d-step-reader` | `yantra4d:render` | `yantra4d-api` | Yantra4D render API |
| Yantra4D → asset-shells type shells | `yantra4d-asset-shells-publisher` | `asset-shells:publish-types` | `asset-shells-api` | asset-shells publish API |
| Fashion Cabinet → asset-shells type shells | `fashion-cabinet-asset-shells-publisher` | `asset-shells:publish-types` | `asset-shells-api` | asset-shells publish API |
| Pravara MES → asset-shells instances and passports (per organization) | `pravara-asset-shells-publisher.<org-slug>` | `asset-shells:publish-instances`, `asset-shells:read` | `asset-shells-api` | asset-shells publish and read APIs |
| Forj → Pravara MES order intake (per organization) | `forj-pravara-intake.<org-slug>` | `pravara-mes:jobs` | `pravara-api` | Pravara MES API |
| Cotiza → Pravara MES job intake (per organization) | `cotiza-pravara-intake.<org-slug>` | `pravara-mes:jobs` | `pravara-api` | Pravara MES API |
| creator-census API → Janua token exchange (user present) | `creator-census` | `connections:delegate` | `janua-connections` | Janua connections API (see [Purpose-scoped provider consent](#purpose-scoped-provider-consent)) |
| creator-census re-verification job → Janua offline delegation (user absent) | `creator-census-reauth` | `connections:delegate` | `janua-connections` | Janua connections API |

Both migration plans (`zavlo/docs/karafiel-cfdi-migration-plan.md`,
`routecraft/docs/dhanam-payments-migration-plan.md`) are gated on this
decision. This document is the decision record + integration contract.

**Decision**: service-to-service calls authenticate with Janua-issued
OAuth 2.0 `client_credentials` tokens (RFC 6749 §4.4). One confidential
OAuth client per producer→consumer edge, scoped to exactly the capability
that edge needs. Resource servers verify tokens locally against Janua's JWKS
(RS256). Introspection answers only for the calling client's own tokens (see
[Introspection (RFC 7662)](#introspection-rfc-7662)).

The general verification contract (issuer, key selection, the `type` check,
audiences) is [`docs/reference/ISSUER_AND_JWKS.md`](./reference/ISSUER_AND_JWKS.md).
Organization, role and tier claims on human tokens are in
[`docs/architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md`](./architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md)
(Spanish).

Janua's `client_credentials` support (token endpoint, per-client scope
allowlist, introspection, JWKS) **already exists** — see
[`docs/guides/machine-to-machine-authentication-guide.md`](./guides/machine-to-machine-authentication-guide.md)
for the general pattern. This page pins down the concrete service→service
clients (the RFC 0024 §P4 consolidations plus the Forj→Yantra4D catalog
render edge) and how each side integrates.

## Endpoints

Issuer (production): `https://auth.madfam.io`

| Purpose | Endpoint |
|---|---|
| Discovery | `GET /.well-known/openid-configuration` |
| JWKS (public keys) | `GET /.well-known/jwks.json` |
| Token | `POST /api/v1/oauth/token` |
| Introspection (RFC 7662), for the caller's own tokens | `POST /api/v1/oauth/introspect` |
| Client registration (internal) | `POST /api/v1/oauth/clients/register` |

## Service clients

Provisioned by an operator with `apps/api/scripts/seed_service_clients.py`
(or zero-touch via `POST /api/v1/oauth/clients/register` +
`X-Internal-API-Key`).

**One client per consumer edge, keyed by `name`.** Registration identity is the
client **`name`** — the stable consumer-edge identifier declared in the
consumer's `janua.client.yaml` (or in `seed_service_clients.py`). Re-registering
the same name reconciles non-secret fields and returns 200 with **no** secret; a
new name creates a new client (201 + `client_secret`, shown once) **even when it
shares an `audience`**. Audience names the API being *called*, and several edges
legitimately call one API: `zavlo-cfdi-emitter` and `nauta-legal-drafts` both
target `karafiel-api`. Per ADR-006 each edge gets its own client scoped to
exactly what it calls. Internal-key registrations are recorded in `audit_logs`
(`oauth_client_registered_internal_created` / `..._updated`), attributed to the
`internal-api-key` principal and carrying no secret material.

**Who may register or change a client** (`POST`/`PATCH /api/v1/oauth/clients`,
`POST /{id}/rotate`). A platform admin (`is_admin`) may do anything. Anyone
else:

- binds a client to an organization only as its owner or an active
  `admin`/`owner` member; changing `audience`, `allowed_scopes` or
  `grant_types` of an organization-bound client needs the same;
- cannot use a reserved name, audience or scope. The registry is
  `apps/api/app/core/reserved_oauth_boundaries.py`: every `janua-*` audience,
  the sibling-service audiences and scopes in the table above, consent-purpose
  client names and subject audiences, `admin` and `<product>:admin`,
  `madfam:silent_auth` (silent sign-in and no consent screen; on a public
  client only under the conditions in
  [SILENT_SSO_SESSION.md → B8](architecture/SILENT_SSO_SESSION.md#b8--marked-public-first-party-clients-2026-11-18)),
  and the `madfam-*` / `selva-office*` first-party names. It also reserves every machine scope a consumer honours without binding it
  to the token's own organization: all of Karafiel's (`cfdi:issue`,
  `legal:draft`, `legal:employment-draft`, `legal:contractor-draft`,
  `legal:client-profile`, `fiscal:invoice`, `fiscal:csf-intake`,
  `familia:documents`; Karafiel pins every service token holding one to
  MADFAM's own RFC), Dhanam's (`billing:events`,
  `dhanam-scheduled-payments:write`, `dhanam-cost-events:write`,
  `dhanam:merchant-read`, `dhanam-bank-ledger:read`; the writer
  scope's never-registrable two-colon form `dhanam:scheduled-payments:write`
  stays reserved too), HCM's
  `hcm-benchmarks:read` and tlacuilo's `tlacuilo:extract`, plus the audiences `karafiel-app`,
  `karafiel-staging-api`, `dhanam-money-moves` and `tlacuilo`. Every native COGS MCP
  read scope (RFC 0051, `<platform>-cogs:read`: `dhanam-cogs:read`,
  `karafiel-cogs:read`, `converge-dash-cogs:read`, `pravara-cogs:read`,
  `nauta-cogs:read`, `enclii-cogs:read`, `selva-cogs:read`,
  `symbiosis-hcm-cogs:read`) and Nauta's other machine reads
  (`nauta-labor-hours:read`, HCM's labor client only, and
  `nauta-engagements:read`) are reserved too, with the audiences
  `converge-dash` and `nauta-api`. PhyndCRM's native MCP read scope
  `phynd-crm-pipeline:read` (audience `phynd-crm`; contacts, leads, open
  tasks, deals and pipelines, read only) is reserved like
  `phynd-crm-engagements:read`: PhyndCRM matches it exactly, pins the token's
  `org_id` to its own configured organization and also requires the client on
  its own readers allowlist (`PHYND_CRM_MCP_READ_CLIENTS`). Its two consumer
  clients, `selva-phynd-crm-pipeline` and `ops-agents-phynd-crm-pipeline`
  (RFC 0051 M3, org-bound), are declared in enclii and not provisioned yet.
  Enclii's API accepts Janua's default
  audience `janua.dev`, which cannot be reserved (every client without an
  audience gets it), so its reserved scope is the gate there.
  A scope of the one-colon shape `<namespace>:<role>`
  (`^[a-z][a-z0-9-]*:[a-z][a-z0-9_-]*$`, `APP_ROLE_SCOPE_SHAPE`) whose
  namespace is a MADFAM product namespace (`RESERVED_SCOPE_NAMESPACES`, for
  example `hcm`, `kalya`, `selva`, `yantra4d`) is reserved as well, because an
  organization-bound client's scopes of that shape reach its token's `roles`
  as application roles. The exceptions are the tenant-bound scopes in
  `TENANT_BOUND_MACHINE_SCOPES` (`hcm:hr`, `selva:infer`), which the consumer
  authorizes on the token's own `org_id`. Other shapes (two colons, for
  example) are not covered by this rule;
- cannot create a `client_credentials` client without an organization, or pin
  a `client_id`;
- cannot edit or rotate a client that already holds a reserved value.

These checks run only when a client is registered or edited
(`apps/api/app/services/oauth_client_authority.py`). Token issuance does not
re-check them, a newly reserved value does not change rows that already carry
it, and the operator route that adds one scope with `X-Internal-API-Key`
(`POST /api/v1/internal/oauth-clients/{client_id}/scopes`) is not subject to
them.

**A new machine edge is reserved before it is provisioned.** A consumer that
starts honouring a new machine scope or audience is open to every
organization admin until Janua reserves it. Reserve it in
`reserved_oauth_boundaries.py` (or, when the consumer authorizes it on the
token's own `org_id`, list it in `TENANT_BOUND_MACHINE_SCOPES` /
`TENANT_BOUND_SERVICE_AUDIENCES` with the reason), add the edge to
`apps/api/tests/unit/core/test_ecosystem_machine_edges_reserved.py`, deploy,
and only then provision the client. Reserving a value does not touch rows
that already carry it: run the audit script below after the deploy.

`/register` converges only onto rows a platform admin registered (it answers
409 otherwise). Janua's own service boundaries (payment notices, white-label
branding, provider-token delegation under `janua-connections`) also refuse a
client whose `created_by` is not a platform admin; use
`client_registered_by_platform_admin` from
`app/services/oauth_client_authority.py` in any new one.
`apps/api/scripts/audit_reserved_oauth_clients.py` lists existing clients
against these rules, read-only.

Product tier claims on a `client_credentials` token (`<product>_tier`) come
from two sources only: a client registered by a platform admin gets
`madfam` for each product it holds a namespaced scope for (for example
`yantra4d:render` gives `yantra4d_tier: "madfam"`), and an organization-bound
client gets its organization's `product_tiers`, which win. Any other client
carries no tier claim for a product its organization is not entitled to, and
consumers read an absent claim as their lowest authenticated tier.
`apps/api/scripts/audit_client_credentials_tier_claims.py` lists, read-only,
the clients these rules change.

Registration properties:

```jsonc
// zavlo-cfdi-emitter
{
  "name": "zavlo-cfdi-emitter",
  "audience": "karafiel-api",
  "allowed_scopes": ["cfdi:issue"],
  "grant_types": ["client_credentials"],
  "redirect_uris": [],
  "is_confidential": true
}

// routecraft-billing-relay
{
  "name": "routecraft-billing-relay",
  "audience": "dhanam-api",
  "allowed_scopes": ["billing:events"],
  "grant_types": ["client_credentials"],
  "redirect_uris": [],
  "is_confidential": true
}

// forj-catalog-materializer
{
  "name": "forj-catalog-materializer",
  "audience": "yantra4d-api",
  "allowed_scopes": ["yantra4d:render"],
  "grant_types": ["client_credentials"],
  "redirect_uris": [],
  "is_confidential": true
}
```

```jsonc
// nauta-janua-branding — janua is BOTH the issuer and the API being called
{
  "name": "nauta-janua-branding",
  "audience": "janua-white-label",
  "allowed_scopes": ["white-label:branding"],
  "grant_types": ["client_credentials"],
  "redirect_uris": [],
  "is_confidential": true,
  "organization_id": "<the tenant's organization uuid>"
}
```

`nauta-janua-branding` is ORG-BOUND on purpose. Its token may read and write
the white-label branding (`GET`/`PUT /white-label/branding/{org}`,
`POST /white-label/branding?organization_id=`) of exactly the organization in
`organization_id`, and no other; the client row is re-read on every call
(`apps/api/app/services/branding_service_auth.py`) and must have been
registered by a platform admin, like the payment-notice client. It may not
send `custom_css` at all (not even `null`), because the public
`/white-label/css/{org}` endpoint appends that field verbatim. People keep the path they had: any signed-in user reads, a platform
admin writes. A second tenant needs its own client.

The `yantra4d:render` scope namespace is what makes Yantra4D emit a
`yantra4d_tier` claim high enough to clear its `pro`-tier GLB export gate
(`yantra4d/apps/api/middleware/auth.py`, `RENDER_SCOPE`). This is the same
render edge `fashion-cabinet/apps/api/body_render.py` already mints against
(`FC_YANTRA4D_CLIENT_ID/SECRET`) — forj's materializer is a second producer
on it, holding `FORJ_YANTRA4D_CLIENT_ID` / `FORJ_YANTRA4D_CLIENT_SECRET`.

The `client_secret` is shown **once** at provisioning. Store it in the
approved secret store (Enclii/Vault) and mount it into the calling
service's runtime environment. Placeholders only in code and docs —
never commit real `jnc_`/`jns_` values.

## Fabrication edges (Pravara MES, asset-shells)

Reserved in `apps/api/app/core/reserved_oauth_boundaries.py`, so only a platform
admin can register a client that carries them:

| Audience | Scope | Capability |
|---|---|---|
| `pravara-api` | `pravara-mes:jobs` | Order and job intake. |
| `pravara-api` | `pravara-mes:nodes` | Producer-node registry, heartbeats and telemetry. |
| `pravara-api` | `pravara-mes:passports` | Passport and genealogy writes. |
| `pravara-api` | `pravara-mes:read` | Read-only access to Pravara's machine-facing resources. |
| `pravara-api` | `pravara-mes:terminal` | A shared shop-floor terminal's own token. Held only by device clients (see [Shared devices](#shared-devices-client-kind-device)). |
| `asset-shells-api` | `asset-shells:publish-types` | Publish tenant-less type shells. |
| `asset-shells-api` | `asset-shells:publish-instances` | Publish one tenant's instance shells and passport events. |
| `asset-shells-api` | `asset-shells:read` | Read one tenant's instance shells and passport events. |
| `fabrication-prep-api` | `fabrication-prep:slice` | Submit slice jobs and download their signed artifacts. |

Scopes are independent: none implies another. Pravara MES lets a write scope
read back its own resource family; that is its rule, not Janua's.

**Organization-bound or platform-admin.** Pravara MES and the instance side of
asset-shells take the tenant from the token's `tenant_id`, which Janua sets only
on a client bound to an organization (`tenant_id` = the organization id). A
client carries one organization, so these edges get **one client per
organization**, named `<template>.<organization slug>`:

| Edge | Binding | Why |
|---|---|---|
| `pravara-yantra4d-step-reader` | platform-admin | Yantra4D renders carry no tenant. Gets `yantra4d_tier: "madfam"` from its `yantra4d:` scope. |
| `yantra4d-asset-shells-publisher` | platform-admin | Type shells are tenant-less. |
| `fashion-cabinet-asset-shells-publisher` | platform-admin | Type shells are tenant-less. |
| `pravara-fabrication-prep` | platform-admin | Slice jobs belong to the calling client and carry no tenant data. |
| `pravara-asset-shells-publisher.<org-slug>` | organization-bound | Instance shells and passports belong to one tenant. |
| `forj-pravara-intake.<org-slug>` | organization-bound | Pravara needs `tenant_id` to file the order. |
| `cotiza-pravara-intake.<org-slug>` | organization-bound | Pravara needs `tenant_id` to file the job. |

Organization-bound clients also receive the organization's `product_tiers`.

Provisioning in production goes through Enclii, as a platform admin, with no
person holding a secret: run `enclii secrets provision oidc` with `--platform`
set to the client's edge name exactly as it appears in enclii's
`config/ecosystem-oidc-provision.yaml`, and a `--reason` saying why the client
is being created or rotated. `--dry-run` shows the plan first. The edge name is
chosen per run, so no ready-to-paste command is written here.

It creates the client (or rotates an existing client's secret) and files the
pair into the consumer's Vault path through Switchyard secret intake. Values
are never printed; the consumer reads them through its ExternalSecret. The
edge registry is enclii's `config/ecosystem-oidc-provision.yaml`.

On a local or test database the seed script does the same without Vault:

```bash
cd apps/api
# platform-admin clients (idempotent; a secret prints once per NEW client)
python scripts/seed_service_clients.py
# one organization-bound client per (edge, organization)
python scripts/seed_service_clients.py --org-bound forj-pravara-intake --organization <org-slug>
```

The organization is looked up by slug and must exist. Re-running converges
non-secret fields; a client whose stored organization differs from the
requested one is never re-bound (the run stops instead).

## Shared devices (client kind `device`)

A shared shop-floor terminal is a confidential client of kind `device`
(`apps/api/app/core/device_clients.py`). Nobody provisions it: the device
enrols itself and a person approves it.

1. The device generates 32 random bytes (64 hex or 43 base64url characters),
   keeps them, and sends them once:
   `POST /api/v1/device-enrolments` with `{"organization": "<slug>", "label":
   "...", "secret": "..."}`. Janua stores a bcrypt hash and answers with an
   `enrolment_id` and an eight-letter `user_code` for the device's screen.
   Public, limited per address and per organization in Redis (refused with
   503 when the counters cannot be read), with a cap on pending enrolments.
   Only organizations listed in `DEVICE_ENROLMENT_ORGANIZATIONS` enrol devices.
2. An owner or admin of that organization, signed in as a person, approves
   the code: `POST /api/v1/organizations/{org_id}/devices/enrolments/approve`
   with `{"user_code": "..."}`. Janua creates the client from a
   platform-defined template (`nauta-edge-terminal`: audience `pravara-api`,
   scope `pravara-mes:terminal`, `client_credentials` only).
3. The device polls `GET /api/v1/device-enrolments/{enrolment_id}` until it
   reads `approved` and its `client_id` (`jnd_…`). Never a secret.
4. It asks for tokens with its own secret and a `boot_id`, a random value it
   draws at every start and keeps in memory:

```bash
curl -s -X POST https://auth.madfam.io/api/v1/oauth/token \
  -d grant_type=client_credentials \
  -d client_id="$DEVICE_CLIENT_ID" -d client_secret="$DEVICE_SECRET" \
  -d boot_id="$BOOT_ID"
```

The token has the same claims as any service token (`token_use:
client_credentials`, `actor_type: service_account`, `sub:
service-account:<client_id>`, `org_id`/`tenant_id`), plus `client_kind:
"device"`, and no email. It lives **fifteen minutes** (`expires_in: 900`).
Scope and audience always come from the template.

Organization administrators list pending enrolments
(`GET …/devices/enrolments`), list devices (`GET …/devices`) and disable one
(`POST …/devices/{device_id}/disable`): it then gets no new token, and the one
it holds expires within fifteen minutes. Enrolling again with
`device_client_id` set and approving it rotates that device's secret under the
same `client_id`.

If a device's token requests alternate between boot identifiers, which one
device that restarts never does, Janua flags the device, writes an audit row
and emails the organization's administrators once. It keeps issuing tokens: a
person decides whether to disable the device.

## How Zavlo / RouteCraft obtain tokens

`POST /api/v1/oauth/token` with `grant_type=client_credentials`. Client
authentication is `client_secret_basic` or `client_secret_post`.

```bash
curl -sS https://auth.madfam.io/api/v1/oauth/token \
  -u "$JANUA_CLIENT_ID:$JANUA_CLIENT_SECRET" \
  -d grant_type=client_credentials \
  -d scope="cfdi:issue"          # routecraft: scope="billing:events"
```

Response:

```json
{
  "access_token": "<RS256 JWT>",
  "token_type": "Bearer",
  "expires_in": 3600,
  "refresh_token": null,
  "scope": "cfdi:issue"
}
```

Rules for callers:

- Tokens live **1 hour** (`expires_in` matches the JWT `exp`). There is no
  refresh token — request a new token when the old one is near expiry.
  Cache the token in memory and re-request ~60s before expiry; do not
  request a fresh token per call (the token endpoint is rate-limited).
- Omitting `scope` grants **all** scopes on the client's allowlist; the
  seeded clients have exactly one scope, so both forms are equivalent.
- Requesting a scope outside the client's allowlist fails closed with
  `400 invalid_scope`.
- Send the token as `Authorization: Bearer <access_token>` on every
  Karafiel/Dhanam call.

TypeScript sketch for `zavlo-backend` (NestJS) / RouteCraft:

```ts
let cached: { token: string; exp: number } | null = null;

async function serviceToken(): Promise<string> {
  if (cached && cached.exp - 60_000 > Date.now()) return cached.token;
  const res = await fetch(`${JANUA_ISSUER}/api/v1/oauth/token`, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-www-form-urlencoded",
      Authorization:
        "Basic " +
        Buffer.from(`${CLIENT_ID}:${CLIENT_SECRET}`).toString("base64"),
    },
    body: new URLSearchParams({ grant_type: "client_credentials" }),
  });
  if (!res.ok) throw new Error(`janua token: ${res.status}`);
  const body = await res.json();
  cached = { token: body.access_token, exp: Date.now() + body.expires_in * 1000 };
  return cached.token;
}
```

## Token shape

Service tokens are RS256 JWTs (`kid` in the header, key published at
`/.well-known/jwks.json`), built by `_get_client_credentials_claims` and
`_handle_client_credentials_grant` in
`apps/api/app/routers/v1/oauth_provider.py`. Every service token carries:

```jsonc
{
  "iss": "https://auth.madfam.io",
  "sub": "service-account:jnc_...",     // stable machine identity
  "aud": "karafiel-api",                // the client's audience, else JWT_AUDIENCE
  "exp": 1780000000,                    // iat + 3600 (SERVICE_TOKEN_TTL_SECONDS)
  "iat": 1779996400,
  "jti": "...",
  "type": "access",
  "client_id": "jnc_...",
  "scope": "cfdi:issue",                // space-separated granted scopes
  "token_use": "client_credentials",
  "actor_type": "service_account",
  "roles": ["service_account"],         // see below
  "is_admin": false,                    // true only when `admin` was granted
  "tier": "community",                  // the organization's tier when org-bound
  "sub_status": "active",
  "madfam_org_roles": ["service_account"],
  "email": "zavlo-cfdi-emitter@service.auth.madfam.io"
}
```

Claims that depend on the client:

| Claim | When | Value |
| --- | --- | --- |
| `roles` | always | `service_account`; plus `admin` when the `admin` scope was granted; plus `<product>_admin` for each granted `<product>:admin` scope; plus, for an organization-bound client only, each granted scope of the application-role shape `<app>:<role>` that is in `allowed_scopes`, verbatim with the colon (`_service_client_app_roles`; never `owner`/`admin`/`member` and never a `*:admin` scope). Sorted and deduplicated |
| `org_id`, `tenant_id`, `org_slug` | the client has an `organization_id` | the organization's id (both `org_id` and `tenant_id`) and slug |
| `tier` | the client has an `organization_id` | the organization's `subscription_tier` (`community` when unset) |
| `product_tiers` | the client has an `organization_id` | the organization's `product_tiers` map (`{}` when unset) |
| `<product>_tier` | the client was registered by a platform admin | `madfam` for the namespace of each granted `<namespace>:…` scope |
| `<product>_tier` | the client has an `organization_id` | each entry of the organization's `product_tiers`; these win over the `madfam` values |

`<product>` in a claim name is lower-cased with every character outside
`[a-z0-9_]` replaced by `_` (for example `yantra4d_tier`). A token minted with
application roles in `roles` also writes a `service_token.app_roles` audit
event (`_audit_service_token_app_roles`).

## How Karafiel verifies (offline, JWKS)

Karafiel (FastAPI) verifies without calling Janua on the hot path:

1. Fetch + cache JWKS from `https://auth.madfam.io/.well-known/jwks.json`.
2. Verify signature (RS256), `iss == https://auth.madfam.io`,
   `aud == "karafiel-api"`, and `exp` (PyJWT does all four).
3. Enforce `type == "access"`, `token_use == "client_credentials"` and that
   the required scope is present in the `scope` claim.

Looking the key up by `kid` is enough here because service tokens always carry
one. A verifier that also accepts first-party session tokens, which carry no
`kid`, selects keys as in
[ISSUER_AND_JWKS.md](./reference/ISSUER_AND_JWKS.md#selecting-the-key).

```python
import jwt
from jwt import PyJWKClient

_jwks = PyJWKClient("https://auth.madfam.io/.well-known/jwks.json")

def verify_service_token(token: str, required_scope: str = "cfdi:issue") -> dict:
    key = _jwks.get_signing_key_from_jwt(token).key
    claims = jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        issuer="https://auth.madfam.io",
        audience="karafiel-api",
    )  # raises on bad signature / issuer / audience / expiry
    if claims.get("type") != "access":
        raise PermissionError("not an access token")
    if claims.get("token_use") != "client_credentials":
        raise PermissionError("not a service token")
    if required_scope not in (claims.get("scope") or "").split():
        raise PermissionError(f"missing scope {required_scope}")
    return claims  # claims["sub"] / claims["client_id"] for audit rows
```

Karafiel's CFDI billing bridge guards `POST` envelope ingestion with
`required_scope="cfdi:issue"` and attributes the envelope to
`claims["client_id"]` alongside the existing `source: "zavlo.*"`
discriminator and idempotency key.

Scope map on the Karafiel side:

- `cfdi:issue` — Zavlo's CFDI envelope ingestion (above).
- `legal:draft` — creates and compiles service-agreement drafts and reads
  generated-document metadata.
- `legal:client-profile` — creates and updates the calling client's **own**
  legal-entity profile (`ClientProfile`) at `/api/v1/legal/clients`
  (`POST`/`PUT`/`PATCH`/`GET`; `DELETE` is refused). Karafiel PR #148.
- `fiscal:invoice` — stamps a CFDI for a payment Nauta recorded and lists or
  streams the client's comprobantes (`/api/v1/cfdi/`, filtered by
  `client_id`). Karafiel `FISCAL_INVOICE_SCOPE`.
- `fiscal:csf-intake` — submits a constancia de situación fiscal at client
  onboarding and returns a proposal to confirm.

The fiscal scopes are on `nauta-legal-drafts` **in the seed list**, not by
hand: `scripts/seed_service_clients.py` rewrites `allowed_scopes` on every
existing client it seeds, so a scope added only in the database disappears
on the next seed run, and Nauta's stamping, CFDI listing and CSF intake then
fail with `invalid_scope`. Grant a machine scope by editing the seed list.

`legal:draft` and `legal:client-profile` are **independent**: neither
implies the other, and Karafiel enforces each separately on its own routes.
A `legal:client-profile` token grants no access to drafts or generated
documents, and a `legal:draft` token cannot write a client profile.
`nauta-legal-drafts` is allowlisted for both because Nauta's
`engagement.provision` needs both capabilities; each token still carries
only the scopes that request asked for (omitting `scope` grants both).

## How Dhanam verifies (offline, JWKS)

Dhanam (NestJS) uses the same pattern via `passport-jwt` + `jwks-rsa`
(mirrors `zavlo-backend/src/modules/janua/janua-jwt.strategy.ts`):

```ts
import { passportJwtSecret } from "jwks-rsa";
import { ExtractJwt, Strategy } from "passport-jwt";

export class JanuaServiceJwtStrategy extends PassportStrategy(Strategy, "janua-service") {
  constructor() {
    super({
      jwtFromRequest: ExtractJwt.fromAuthHeaderAsBearerToken(),
      algorithms: ["RS256"],
      issuer: "https://auth.madfam.io",
      audience: "dhanam-api",
      secretOrKeyProvider: passportJwtSecret({
        jwksUri: "https://auth.madfam.io/.well-known/jwks.json",
        cache: true,
        rateLimit: true,
      }),
    });
  }

  validate(claims: Record<string, unknown>) {
    if (claims.type !== "access") throw new UnauthorizedException();
    if (claims.token_use !== "client_credentials") throw new UnauthorizedException();
    const scopes = String(claims.scope ?? "").split(" ");
    if (!scopes.includes("billing:events")) throw new ForbiddenException();
    return claims; // claims.sub === "service-account:jnc_..."
  }
}
```

Scope map on the Dhanam side:

- `billing:events` — RouteCraft's signed `payment.succeeded` /
  attribution emission to `POST /v1/billing/madfam-events` and the
  delegated `POST /v1/billing/checkout` call. The existing HMAC envelope
  signature (`t=<ts>,v1=<hex>`) stays as content integrity on the event
  body; the Bearer token is the caller *identity*.

## Introspection (RFC 7662)

Introspection answers for the **calling client's own** tokens. The caller
authenticates with its client credentials, and a token whose `client_id` names
a different client is reported `{"active": false}`
(`apps/api/app/routers/v1/oauth_provider.py`: `introspect`,
`_verify_oauth_token`). A resource server cannot introspect a token that Janua
issued to another client, such as the producer that calls it; resource
servers verify locally against the JWKS as described above.

A client can introspect a token it holds, for example to check whether it has
been revoked:

```bash
curl -sS https://auth.madfam.io/api/v1/oauth/introspect \
  -u "$JANUA_CLIENT_ID:$JANUA_CLIENT_SECRET" \
  -d token="$ACCESS_TOKEN"     # a token issued to $JANUA_CLIENT_ID
# => {"active": true, "sub": "service-account:jnc_...",
#     "client_id": "jnc_...", "scope": "cfdi:issue", "exp": ...,
#     "iat": ..., "token_type": "access"}
```

Expired, revoked or otherwise invalid tokens return `{"active": false}`. When
the revocation store cannot be read, the endpoint answers `503` with
`Retry-After` instead of reporting the token active.

## Rotation & operations

- Rotate secrets via Janua's OAuth client secret-rotation endpoint;
  `CLIENT_SECRET_ROTATION_ENABLED` gives a dual-secret grace window so
  callers roll without downtime.
- One client per edge: do not reuse `zavlo-cfdi-emitter` for anything but
  Zavlo→Karafiel, nor `routecraft-billing-relay` for anything but
  RouteCraft→Dhanam. New edges get new clients with their own scopes.
- Widening a client's `allowed_scopes` is an operator action on the Janua
  side (seed script re-run or admin API) and must be reflected here.

## Purpose-scoped provider consent

Some services need to act on a user's **own** third-party account. For
example, a service may read a creator's own YouTube channel data through the
official API. Janua brokers this without handing the service a long-lived
credential:
- the user consents to a named **purpose**;
- Janua keeps the provider tokens in its encrypted ConnectedAccount vault;
- the service asks Janua for a short-lived provider access token each time it
  needs one.

### Purpose registry

Purposes are an allowlist in code (`apps/api/app/core/consent_purposes.py`),
not runtime configuration. Widening who may borrow a user's provider token, or
what it can do, is a reviewed change. Each purpose pins:

| Field | Meaning |
|---|---|
| `provider` | The only provider the purpose applies to. |
| `additional_scopes` | Provider scopes requested on top of sign-in. Keep this to the minimum in use today. |
| `exchange_clients` | Service clients, by registration **name**, allowed to use the user-bound [token exchange](#3-user-present-token-exchange). |
| `offline_clients` | Service clients allowed to use [offline delegation](#4-user-absent-offline-delegation), for background re-verification only. |
| `allowed_subject_audiences` | Audiences that the user's own Janua access token may carry to be accepted as the exchange subject. |

The registry holds one purpose today:

| Purpose | Provider | Extra scopes | Exchange clients | Offline clients | Subject audiences |
|---|---|---|---|---|---|
| `creator-census.youtube` | `google` | `https://www.googleapis.com/auth/youtube.readonly` | `creator-census` | `creator-census-reauth` | `creator-census-api` |

Unknown purposes are refused everywhere. A client listed for one path is
refused on the other.

**Purposes are immutable once shipped.** This is purpose limitation: the user
consented to exactly one provider and one scope set. A registered purpose's
`provider` and scopes therefore never change after it ships.

To need more scopes, register a **new** purpose id, for example
`creator-census.youtube-analytics`. Users grant it separately through its own
`?purpose=` link, and consumers request it by its own id.

Never widen a purpose in place. If you did, every existing grant would stop
covering the purpose, because every scope must be held. Those grants would then
answer `purpose_not_granted`. Consumers treat that reason as the user's
withdrawal and delete their data, although no user withdrew anything.

How the registry enforces this:
- `SHIPPED_PURPOSE_FINGERPRINTS` in `consent_purposes.py` is an append-only
  table. It records, for each shipped purpose, `sha256(provider + sorted scopes)`.
- A unit test fails when a registered purpose no longer matches its recorded
  fingerprint, or has no recorded fingerprint at all. The failure message says
  to register a new purpose id instead.

The client lists and subject audiences are not in the fingerprint. They
control *who* may act on a grant, not *what* the user consented to, so changing
them is an ordinary reviewed change.

### 1. The user grants the purpose

The user is signed in to Janua and starts a link for the purpose:

```http
POST /api/v1/auth/oauth/link/google?purpose=creator-census.youtube&redirect_uri=/settings/connections
Authorization: Bearer <user session token>
```

- The purpose must exist and belong to the provider in the path. Otherwise the
  call fails with `400 unknown_purpose` or `400 purpose_provider_mismatch`.
- The purpose's scopes are requested on top of the provider's sign-in scopes.
  For Google, Janua also sends:
  - `include_granted_scopes=true` (incremental authorization);
  - `access_type=offline` and `prompt=consent`, so that a refresh token is
    issued.
- If the provider is **already linked**, the purpose turns the link into a
  scope upgrade instead of failing with `400 already linked`. The upgrade must
  come back from the same provider account; otherwise it fails with
  `400 provider_account_mismatch`.
- On callback, Janua records the grant only if **every** purpose scope appears
  in the provider's token response. A partial grant (the user unticked a scope)
  records nothing and returns `purpose_scopes_not_granted`, as a `400` or as
  `?error=` on the redirect.
- The grant is stored on the user's ConnectedAccount for the provider, in the
  existing `oauth_scopes` and `account_metadata.purposes` JSON fields, so no
  schema change is needed. It is audited as `consent.purpose.granted`.

Without `purpose`, linking behaves exactly as before.

### 2. Service clients

Register one client per path (operator step). Both clients use the same
grant shape; only `name` differs.

```jsonc
{
  "name": "creator-census",          // and, separately, "creator-census-reauth"
  "audience": "janua-connections",
  "allowed_scopes": ["connections:delegate"],
  "grant_types": ["client_credentials"],
  "redirect_uris": [],
  "is_confidential": true
}
```

Mount each secret only where its path runs:
- the exchange client (`creator-census`) in the service's API;
- the offline client (`creator-census-reauth`) only in a job with no ingress.

Mint tokens with `grant_type=client_credentials`, as described above.

### 3. User present: token exchange

This is the default path. The service forwards the user's own Janua access
token (the *subject*), which it received on the user's request, together with
its own service token (the *actor*). The request is form-encoded, in
RFC 8693 shape:

```http
POST /api/v1/connections/token-exchange
Content-Type: application/x-www-form-urlencoded

grant_type=urn:ietf:params:oauth:grant-type:token-exchange
&subject_token=<the user's Janua access token, aud=creator-census-api>
&subject_token_type=urn:ietf:params:oauth:token-type:access_token
&actor_token=<service token, aud=janua-connections, scope=connections:delegate>
&actor_token_type=urn:ietf:params:oauth:token-type:access_token
&purpose=creator-census.youtube
&ttl_seconds=300
```

Janua then:
1. Verifies both tokens.
2. Picks the user's **active** connection that holds the purpose grant. No
   connection id is needed.
3. Refreshes the provider token if it is stale.
4. Returns `access_token` (the provider's), `issued_token_type`, `token_type`,
   `expires_in` and `expires_at` (never later than the provider token's own
   expiry), `scope` (space-separated), `scopes` (the same, as a list),
   `purpose`, `provider_type` and `connection_id`.

The actor authenticates **only** through `actor_token`. The exchange reads no
`Authorization` header, and one that is sent is ignored. `ttl_seconds` may be
sent as a string (form fields are strings) and must be 60–900; outside that
range the request is refused with `422`. A JSON body is refused with `422`.

The call is audited as `tool.delegation.issued` with `path: exchange`, the
actor client and the subject user.

Why the user's token is required: a service that could present only its own
credential and a claimed user id could borrow the token of *every* consenting
user (a confused deputy). With the subject token, a compromised API can reach
only the users whose requests it is handling, and only while their access
tokens last.

### 4. User absent: offline delegation

This path is for background re-verification only. A refresh at Google is the
only real check that a user's authorization still stands; a check against
Janua's own records would report "granted" for a grant the user has already
revoked at Google.

```http
POST /api/v1/connections/{connection_id}/token
Authorization: Bearer <service token from an offline client>
X-Acting-User-Id: <the consenting user's Janua id>
Content-Type: application/json

{"purpose": "creator-census.youtube", "ttl_seconds": 300}
```

- It is open only to the purpose's `offline_clients`. Any other service client
  gets `403 user_binding_required`.
- `connection_id` comes from an earlier exchange response.
- The call is audited with `path: offline`.
- A `409 reauthorization_required` answer means Google no longer honours the
  grant. Treat it as the user's revocation until they consent again.

### Refusals

Every rule fails closed with a specific reason in `error.message`. **Path**
names where the reason applies: exchange, offline, or both.

| Status | Reason | Path | When |
|---|---|---|---|
| 400 | `unsupported_grant_type` / `unsupported_token_type` | exchange | The request is not an RFC 8693 access-token exchange. |
| 401 | `service_token_requires_rs256` | both | Janua is not signing with RS256. |
| 401 | `invalid_service_token` | both | The actor token is malformed, expired, for the wrong audience, or not a `client_credentials` token. |
| 403 | `service_token_missing_scope` | both | The actor token lacks `connections:delegate`. |
| 403 | `service_client_grant_unavailable` | both | The client is deactivated, or its registration no longer carries the audience, scope or grant. |
| 403 | `unknown_purpose` | both | The purpose is not in the registry. |
| 403 | `client_not_permitted` | exchange | The client is not in the purpose's `exchange_clients`. |
| 403 | `user_binding_required` | offline | The client is not in `offline_clients`. The legacy static token also gets this reason for any purpose-scoped or non-GitHub/Slack credential. |
| 401 | `invalid_subject_token` | exchange | The subject token does not verify: malformed, bad signature, expired, or for an audience the purpose does not list. |
| 403 | `invalid_subject_token` | exchange | The subject token verifies but names no eligible person: it is a service token, or the user is inactive or a service principal. |
| 404 | `connection_not_found` | offline | No such connection. |
| 403 | `acting_user_mismatch` | offline | The connection does not belong to `X-Acting-User-Id`. |
| 403 | `purpose_provider_mismatch` | offline | The connection is for another provider. |
| 403 | `purpose_not_granted` | both | No active grant for the purpose: never granted, revoked, unlinked, or its scopes are no longer held. |
| 409 | `reauthorization_required` | both | The provider rejected the refresh token, there is none, or the refreshed grant no longer covers the purpose. The connection is marked `expired` until the user consents again. |
| 503 | `provider_refresh_unavailable` | both | The provider could not be reached to refresh. This is transient, and the consent is kept. |

### Wire contract

Consumers branch on these exact strings. Changing any of them, or a response
field listed above, is a breaking change and must be coordinated with the
consuming services first. `apps/api/tests/unit/routers/test_connections_census_contract.py`
pins the contract.

- Refusal reasons are in `error.message` (Janua's error envelope).
- The offline path returns the same body fields as the exchange response, with
  `connection_id` included. The legacy static-token body is unchanged.
- **User-withdrawal reasons.** A consumer may treat these as "the user withdrew
  consent" and delete the data it holds: `acting_user_mismatch`,
  `connection_revoked`, `connection_not_active`, `connection_not_found`,
  `purpose_provider_mismatch`, `purpose_not_granted`. Today a revoked or
  unlinked connection answers `purpose_not_granted`.
- Credential, configuration and transient failures never use a withdrawal
  reason. These include `invalid_service_token`, `invalid_subject_token`,
  `client_not_permitted`, `user_binding_required`, `reauthorization_required`
  and `provider_refresh_unavailable`.

**Freshness.** If the stored Google access token is expired or has less than
two minutes left, Janua refreshes it with the stored refresh token before
answering. Janua never returns a stale token.

### Revocation reaches the provider

Revocation is triggered by `DELETE /api/v1/connections/{id}` or by unlinking
Google (`DELETE /api/v1/auth/oauth/unlink/google`). Janua then:

1. **Revokes locally first, always.** The connection becomes `revoked` and
   every purpose on it ends (`consent.purpose.revoked`). Delegation is refused
   from then on, whatever happens next.
2. **Revokes at Google.** Janua calls `https://oauth2.googleapis.com/revoke`,
   preferring the refresh token, which ends the whole grant. Transient failures
   (network errors, HTTP 429, HTTP 5xx) are retried twice with backoff.
   `invalid_token` means the token was already revoked and counts as done.
3. **Audits every attempt** as `consent.provider.revoked`, with its outcome:
   - `revoked` or `already_invalid`: the vault copy of the tokens is wiped;
   - `failed`: the tokens are kept on the revoked, never-delegable row, and
     `account_metadata.provider_revocation` records the failure so that an
     operator can retry.

A Google failure never blocks or undoes Janua's own revocation. `DELETE`
returns the provider outcome in `provider_revocation`.

Revoking at Google ends Janua's whole Google grant for that user. Signing in
with Google still works afterwards, and asks for consent again. A service that
stores provider data should delete it once delegation starts answering
`purpose_not_granted`, or `409` without a later re-consent, according to its
own retention policy.

GitHub and Slack connections are revoked locally only; there is no
provider-side call for them.

### Legacy static service token

The shared `JANUA_SERVICE_TOKEN` (Coupler tool execute) works unchanged for
GitHub and Slack connections. It never reaches a registered purpose or any
other provider; those calls get `403 user_binding_required`.

### Google verification before production

Google classifies `https://www.googleapis.com/auth/youtube.readonly` as a
**sensitive** scope. The Google Cloud OAuth consent screen must pass Google's
OAuth app verification for this scope before the purpose is offered to users
outside the OAuth app's test-user list. Verification needs a privacy policy, a
justification for the scope, and a demo of the consent flow. Until the app is
verified, Google shows an "unverified app" warning and limits the app to test
users. A new purpose that needs another sensitive scope (for example, YouTube
Analytics) must be added to the verification before that purpose is offered.
