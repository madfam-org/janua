# The jwt-bearer grant: one machine key, one technical account

`grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer` (RFC 7523 §2.1) lets
one machine that holds a P-256 private key obtain, with no browser and no
secret, a short-lived access token for the one technical account bound to its
client.

It exists for automated callers of applications that accept a signed-in account
and refuse machine tokens, such as an acceptance harness that drives a training
simulator. It is not a replacement for `client_credentials`
([service tokens](service-tokens.md)): use that whenever the resource server
accepts a machine token.

| | `client_credentials` | `jwt-bearer` |
|---|---|---|
| Credential | client secret (in Vault and in the consumer) | private key on one machine; Janua holds the public half |
| `sub` | `service-account:<client_id>` | the UUID of a technical account (`is_service_account: true`) |
| Token shape | machine (`token_use: client_credentials`, `actor_type`) | person-shaped (`type: access`, `orgs`), `token_use: jwt_bearer` |
| Who registers | organization admin for unreserved values | platform admin only, always |
| Lifetime | 3600 s | 900 s |

Code: `apps/api/app/services/jwt_bearer_grant.py` (rules),
`routers/v1/oauth_provider_jwt_bearer.py` (token endpoint),
`routers/v1/oauth_client_jwt_bearer.py` (admin routes),
`core/reserved_oauth_grants.py` (the reservation),
`models/oauth_client_jwt_bearer.py` and migration 023 (the binding table).
Tests: `tests/unit/routers/test_oauth_jwt_bearer_grant.py`,
`tests/unit/core/test_reserved_oauth_grants.py`,
`tests/unit/test_oauth_client_jwt_bearer_postgres.py`.

## The request

```
POST /api/v1/oauth/token
Content-Type: application/x-www-form-urlencoded

grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer&assertion=<JWS>
```

`client_id` may be sent and must then equal the assertion's `iss`. A
`client_secret`, a Basic header or a `resource` parameter refuses the request.

The assertion is a compact JWS:

| Part | Rule |
|---|---|
| Header `alg` | `ES256`, nothing else |
| Header `kid` | the RFC 7638 SHA-256 thumbprint of a key registered on the client |
| Header | no `jwk`, `jku`, `x5u`, `x5c`, `x5t` or `crit`; `typ` absent or `JWT` |
| `iss` | the client's `client_id` |
| `sub` | the UUID of the client's bound account (`principal_sub`) |
| `aud` | exactly `<issuer>/api/v1/oauth/token` (a string, or a one-element array) |
| `iat`, `exp` | integers; `exp - iat` at most 120 s; 30 s of clock tolerance |
| `jti` | 16 to 128 characters; accepted once per client until the assertion expires |
| Size | at most 4096 bytes |

## The token

```json
{
  "iss": "<issuer>", "aud": "<the client's audience>", "type": "access",
  "sub": "<principal_sub>", "email": "<client_id>@jwt-bearer.janua.invalid",
  "client_id": "jnc_…", "azp": "jnc_…", "token_use": "jwt_bearer",
  "is_service_account": true, "is_admin": false, "scope": "openid",
  "orgs": [{"id": "<organization>", "slug": "…", "role": "member"}],
  "org_id": "<organization>", "tenant_id": "<organization>",
  "iat": 0, "exp": 900, "jti": "…"
}
```

plus the entitlement claims every person-shaped token carries (`tier`, `roles`,
`madfam_org_roles`, `madfam_entitled_products`, product tiers). The response
has `expires_in: 900`, no `refresh_token` and no `id_token`.

**It never carries `auth_time`, `amr`, `acr`, `mfa_time`, `sid` or `nonce`.**
Those claims say a person presented credentials in a browser session. A
consumer that requires a fresh `auth_time` at interactive sign-in therefore
refuses this token by construction, and a consumer must never treat it as proof
of an interactive sign-in. Recognise it by `token_use: "jwt_bearer"` together
with `is_service_account: true` and the expected `client_id` and `sub`.

**Why 900 seconds.** The first caller re-presents its token on every request to
the consumer and replaces it every 10 minutes. A 10-minute token would expire
at the moment of renewal; 15 minutes leaves 5 for a retry. There is no refresh
token: renewing is signing a new assertion, which re-runs every check below.

## What Janua checks at every request

In this order. Every refusal answers `400 invalid_grant: assertion refused`,
whatever failed; the reason is in the audit row and the log.

1. The assertion parses and names an issuer; the issuer is a known client.
2. Rate limit: 60 requests an hour per client, refused ones included (`429`).
3. The client row: active, grants exactly `[jwt-bearer]`, confidential, bound
   to an organization, no redirect URIs, `allowed_scopes` exactly `["openid"]`,
   an audience of its own (never the platform default `JWT_AUDIENCE`), and
   registered by a platform admin.
4. The binding exists and has at least one key (a database without migration
   023 refuses here).
5. Header rules, the key named by `kid`, the ES256 signature, then the claims.
6. `jti` not seen before (Redis `SET NX`; Redis unavailable is a `503`, never a
   skipped check).
7. The account: exists, active, `is_service_account`, not a platform admin, no
   password, no MFA enrolment, not in a tenant identity pool, and exactly one
   membership row of any status, which is an active non-admin membership in the
   client's organization. One membership more or less refuses the token.
8. Invite-only rules of the client, as for any sign-in.
9. The assembled `orgs` claim names that one organization.

## Registration (platform admin only)

The grant type is reserved (`core/reserved_oauth_grants.py`):

- `POST /api/v1/oauth/clients` with `grant_types: [jwt-bearer]` needs a platform
  admin; anyone else gets 403. Required shape: no other grant,
  `is_confidential: true`, no `redirect_uris`, `allowed_scopes: ["openid"]`, an
  `audience`, an `organization_id`. The response carries no `client_secret`.
- `POST /api/v1/oauth/clients/register` (internal API key) refuses the grant.
- An edit cannot add or remove the grant (400), and only a platform admin may
  edit a client that holds it. It has no secret to rotate (400).

Then bind it (human platform admin: not an organization admin, the internal
key, a machine token or a jwt-bearer token):

| Route | Effect |
|---|---|
| `PUT /api/v1/oauth/clients/{id}/jwt-bearer` with `{"keys": [<public JWK>, …]}` | First call: creates the account (technical, no password, an address under `.invalid`, one `member` membership in the client's organization) and stores the keys; `201`. Later calls replace the key set; `200`. |
| `GET /api/v1/oauth/clients/{id}/jwt-bearer` | `client_id`, `organization_id`, `principal_sub`, key ids. |
| `DELETE /api/v1/oauth/clients/{id}/jwt-bearer/keys/{kid}` | Revokes one key at once. |

`{id}` is the client's database UUID. Keys are public EC P-256 JWKs (`kty`,
`crv`, `x`, `y`); a JWK with `d` or any unknown member is refused; `kid` is
assigned by Janua as the key's thumbprint. One or two keys.

**Rotation.** `PUT` the old and the new key together, switch the caller to the
new key, `PUT` the new key alone. **Revocation.** `DELETE` the key (or `PUT`
without it): no new token. Tokens already issued live at most 15 minutes and
are accepted only by consumers of the client's audience. To stop those too,
turn off the consumer's switch or set the account's membership to `removed`.
Deactivating the client (`is_active: false`) also stops issuance at once.

## Audit

`audit_logs`, `resource_type: oauth_client`, never an assertion, token or key:

| `action` | When | `details` |
|---|---|---|
| `oauth.token.jwt_bearer.issued` | every token | `client_id`, `kid`, `principal`, `organization_id`, `token_jti`, `expires_in`; IP and user agent |
| `oauth.token.jwt_bearer.refused` | every refusal for a known client | `client_id`, `kid`, `reason`; IP and user agent |
| `oauth_client_jwt_bearer_bound` / `_keys_set` / `_key_revoked` | admin routes | acting admin, key ids before and after |

A request naming an unknown client writes a log line only, so an
unauthenticated caller cannot fill the table; a known client's requests are
bounded by the rate limit.

## Threat model

**Someone who holds the private key** (and knows the client id and account id,
which are not secret) can:

- obtain 15-minute tokens for that one account, at most 60 requests an hour;
- do with them what the consumers of the client's audience allow that account
  in its one organization, as a non-admin member.

They cannot:

- obtain a token for any other account, organization, audience or scope: the
  binding fixes all four, and the account's memberships are re-checked at every
  request;
- obtain a refresh token, an ID token or a longer-lived token;
- pass an interactive sign-in check: the token has no `auth_time` or `amr`, and
  the authorization-code flow of the applications cannot be fed a token;
- use the token as a Janua session (`_verify_own_access_token` refuses
  `token_use: jwt_bearer`, so it never becomes an authorization code) or
  against Janua's own API (the audience is never the platform's);
- sign in as the account any other way: it has no password, no passkey, and an
  address no mail reaches;
- change the client, its keys or the account: those routes need a human
  platform admin;
- keep access after the key is revoked: at most 15 minutes of already issued
  tokens.

**Someone who can write to the Janua database** is outside this model, as for
every other credential. Note what the checks still give: a client row edited
out of shape, or a binding whose account gained a membership, issues nothing.

**Someone who steals a token** (not the key) has at most 15 minutes of the
above. Consumers that keep their own session on top should re-verify the token
on each use rather than trust it once.

**A replayed assertion** is refused by `jti` for as long as it would verify.
**A forged assertion** needs the private key: the verification key is always
the one stored for the client, never one the assertion names.

**Denial of service.** 61 bad requests in an hour lock the client's token
issuance until the hour turns. That is the accepted cost of counting refusals;
the caller's tokens already issued keep working for their lifetime.

## Deployment

Migration `023_oauth_client_jwt_bearer` adds one empty table. Promotion runs no
migrations: the reviewed operator SQL is
[`docs/ops/sql/023_oauth_client_jwt_bearer.sql`](ops/sql/023_oauth_client_jwt_bearer.sql),
then the ledger PR (`apps/api/alembic/PROD_ALEMBIC_STATE.json`). Order does not
matter for availability: without the table the grant refuses and the admin
routes answer 503; nothing else reads it.

No client, account or key is created by deploying this. Provisioning is a
separate, platform-admin act (Enclii: `enclii secrets provision oidc` for a
`jwt-bearer` registry entry with `--public-jwk`).
