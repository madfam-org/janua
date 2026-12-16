# Protected resources and MCP clients

Janua can mint access tokens for a **protected resource**: an API, including an
MCP server, that a third-party client names in the RFC 8707 `resource`
parameter. The token's `aud` is that resource's URI, its scopes are the
resource's own, and it lives at most 15 minutes. This is how the center's
Director connects the MAP of Crea Tu Mundo to Claude (claude.ai, Desktop,
mobile), how Claude Code connects to it, and (owner decision 2026-11-12) how
ChatGPT connects to it. The same clients connect to Nauta's people-facing MCP
on its two hosts (see [Nauta's people-facing MCP](#nautas-people-facing-mcp)).

A request **without** `resource`, from a registered (`jnc_…`) client, behaves
exactly as before. The only change every client sees is the `iss` parameter on
authorization responses (RFC 9207).

Code: `apps/api/app/core/protected_resources.py` (registry and policy),
`apps/api/app/services/client_id_metadata.py` (CIMD),
`apps/api/app/services/resource_tokens.py` (tokens),
`apps/api/app/routers/v1/oauth_provider.py` (the endpoints, section
"Protected resources"), `apps/api/app/auth/resource_consent_page.py` (consent).
Tests: `apps/api/tests/unit/routers/test_oauth_protected_resources.py`,
`tests/unit/services/test_client_id_metadata.py`,
`tests/unit/core/test_protected_resources.py`.

## The registry

The list is code, reviewed in a PR, never runtime configuration: adding a
resource, a scope, a CIMD host or a redirect URI widens who can get a token for
whose data. Anything not listed is refused with `invalid_target`.

| Field | MAP de Crea Tu Mundo |
| --- | --- |
| `resource` (= token `aud`, byte for byte) | `https://map.creatumundo.mx/api/mcp` |
| `display_name` (consent screen) | «MAP de Crea Tu Mundo» |
| scopes | `map.ops:read` «Consultar la operación del MAP, sin nombres ni datos clínicos»; `map.cobro:read` «Consultar la cobranza del MAP por clave de familia» |
| access token lifetime | 15 minutes (the registry refuses more) |
| refresh token | rotates on every use; ends after 7 days unused or 30 days after consent, whichever is first |
| CIMD hosts | `claude.ai`, `chatgpt.com` |
| CIMD client_ids (pinned) | `https://claude.ai/oauth/mcp-oauth-client-metadata` (claude.ai, Desktop, mobile, Cowork); `https://claude.ai/oauth/claude-code-client-metadata` (Claude Code); `https://chatgpt.com/oauth/client.json` (ChatGPT, added 2026-11-12) |
| exact redirect URIs | `https://claude.ai/api/mcp/auth_callback`; `https://chatgpt.com/connector_platform_oauth_redirect` |
| loopback redirects | allowed (`127.0.0.1`, `[::1]`, `localhost`, any port) |
| first login method offered | emailed link (`magic_link`) |

### Nauta's people-facing MCP

Nauta serves one read-only MCP route at `/api/mcp` on two hosts. Each host is
its own protected resource: a token's `aud` is exactly one of the two URIs, and
a token minted for one host never authorizes the other host, the MAP or the
training resource. One request names one resource; naming both is
`invalid_target`. The route checks the person's workspace membership and role
for the token's `sub` on every call; the token itself carries no workspace.
`client_credentials` is refused for both, as for every protected resource.

| Field | ERP de Crea Tu Mundo | Nauta |
| --- | --- | --- |
| `resource` (= token `aud`, byte for byte) | `https://erp.creatumundo.mx/api/mcp` | `https://app.nauta.quest/api/mcp` |
| `display_name` (consent screen) | «ERP de Crea Tu Mundo» | «espacio de Nauta» (the consent screen reads «… quiere acceder al espacio de Nauta») |
| scope | `nauta.slice:read` «Consultar el espacio de trabajo de tu organización en Nauta, sólo lectura» | the same |
| access / refresh lifetime | 900 seconds / rotation, 7-day idle and 30-day maximum | the same |
| clients | the MAP's: the Claude, Claude Code and ChatGPT CIMD client_ids, their exact callbacks, loopback allowed | the same |
| first login method offered | emailed link (`magic_link`) | the deployment default (`HOSTED_LOGIN_DEFAULT_METHOD`, `password` unless an operator changes it), as the cockpit's own sign-in |

Nauta's machine MCP at `/mcp` is not a protected resource here: it keeps its
machine tokens, and neither `https://erp.creatumundo.mx/mcp` nor
`https://app.nauta.quest/mcp` is registered.

As for the MAP, the route must verify `typ` `at+jwt`, `iss`, `aud` (its own
host's URI) and `exp`, and refuse any token with a Janua `type` claim (see
[Tokens](#tokens)).

### Isolated Crea Tu Mundo training resource

The training resource is separate from the production MAP. Its declaration
does not provision a service, client, organization, invitation or role grant.
The MAP training endpoint and portal must be released before anyone can use it.

| Field | Simulador de Crea Tu Mundo |
| --- | --- |
| `resource` (= token `aud`) | `https://map-sim.creatumundo.mx/api/simulacion/mcp` |
| scopes | `map.sim:read` «Consultar ejercicios del MAP con datos sintéticos»; `map.sim:write` «Practicar acciones del MAP con datos sintéticos según el rol del ejercicio» |
| access / refresh lifetime | 900 seconds / existing rotation, 7-day idle and 30-day family maximum |
| clients | pre-registered Janua clients whose **every** callback matches the policy |
| exact callback | `https://sim.creatumundo.mx/auth/mcp/callback` |
| CIMD / loopback | none / refused |
| first login method | emailed link (`magic_link`); initiated by the person through Janua |

The portal uses two separate confidential registrations. Reviewed templates
are in `examples/crea-sim/`; they intentionally contain no organization UUID,
client ID or secret. An operator resolves the CTM organization and adds its
actual UUID as `spec.organization_id` in the private provisioning input before
applying either declaration. Binding a client to CTM does **not** turn a login
into a CTM membership or grant an application role.

| Logical registration name | Normal access-token audience | Sole callback | Grants |
| --- | --- | --- | --- |
| `crea-sim` | `crea-sim` | `https://sim.creatumundo.mx/auth/callback` | `authorization_code`, `refresh_token` |
| `crea-sim-mcp` | `crea-sim-mcp` | `https://sim.creatumundo.mx/auth/mcp/callback` | `authorization_code`, `refresh_token` |

The second authorization uses S256 PKCE, the exact training `resource`, and an
explicit `map.sim:read` / `map.sim:write` request. Adding `offline_access` requests
the existing rotating refresh token. Resource authorization always shows
consent; no silent-auth grant is added by these declarations. A UI access token
has `type=access` and `aud=crea-sim`; an MCP resource token has `typ=at+jwt` and
the exact URI as `aud`. Neither token may authorize the other's surface, the
production MAP resource, or Selva inference.

Start UI login through the authorization-code flow with the actual UI client
ID. The native magic-link helper currently selects its session audience by
redirect **host** (`auth.py:_oauth_client_for_redirect`), and both portal
callbacks share that host. A direct magic-link handoff to either portal
callback therefore does not deterministically select the UI audience. Janua's
hosted login may complete inside the code flow; the ensuing exchange is bound
to the explicit client's registered audience. Do not change that contract into
a direct token handoff or treat native MAP login as a training registration.

`map.sim:write` authorizes only training operations. The isolated MAP still
binds the actual human `sub` to the owned lesson and active local `Member`,
checks that lesson's selected native role and RLS on each operation, and
blocks writes for the technical and preschool read-only roles. Operations
support remains outside clinical data. Consent never creates a Director actor
or overrides native permissions. The existing production scopes, clients,
callback policy and read-only `/api/mcp` contract remain unchanged.

#### Invited CTM membership gate

Initial access is for invited CTM users through Janua, with no public
self-registration in the portal. Use the operator-resolved CTM organization
UUID, never an email suffix, mailbox comparison, organization name or guessed
primary tenant. On a freshly minted/refreshed, signature/issuer/audience/expiry
verified **human UI access token**, require an exact matching `orgs[].id`.
`services/org_claims_service.py` resolves that list from **active** organization
memberships at every code exchange and refresh. Inactive/pending/removed rows
do not contribute; the portal must fail closed if mint or refresh emits no
matching membership. Also check `type=access`, the actual registered UI
`client_id`, and refuse `is_service_account=true` or
`grant_type=client_credentials` before allocating a lesson.
A membership claim is evidence of active membership at mint, not proof of how
that person joined or an instantly revocable entitlement. Keep portal session
rechecks tied to mint/refresh; do not keep a stale membership claim indefinitely.

Application access, if later narrowed, must come from explicit CTM app grants
such as an operator-approved `crea-sim:<role>`; organization `admin`/`owner`
must never imply a training or MAP role. Namespaced app grants appear under
`roles` only for an unambiguous primary organization. A multi-organization
person can have CTM in `orgs` without CTM being primary: match that membership
explicitly and do not interpret another organization's `roles` as CTM grants.
Equally, a non-CTM `org_id` on a person who is an active CTM member (an
external advisor whose primary organization is their own firm) is not a
tenant mismatch: the `orgs[].id` match above decides, and a refusal based on
`org_id` alone is the bug. Adding a CTM membership to someone who already has
one elsewhere strips their `org_id` and application roles until an operator
sets a primary organization; see
[Integration Guide → People in several organizations](../guides/ECOSYSTEM_INTEGRATION.md#people-in-several-organizations-org_id-and-roles).
The training lesson's MAP role remains a separate authorization decision.

The existing authenticated `GET /api/v1/organizations/{org_id}/app-roles`
rechecks active membership and returns the caller's live grants, but currently
accepts Janua's default session audience, not the `crea-sim` UI audience.
`GET /api/v1/oauth/userinfo` accepts a registered client's audience but returns
profile claims without memberships or grants. The organization listing lacks
an active-status filter. None is a substitute live membership-introspection
API for a `crea-sim` token; adding such a surface requires its own reviewed
Janua change. No tenant records were queried to produce these declarations.

#### Registration and credential custody

1. Resolve the CTM organization and the portal's Enclii/Vault custody targets;
   add the UUID to private copies of each template. Plan and verify with Janua's
   existing idempotent registration-by-name API/CLI. Do not run the legacy MAP
   bootstrap helper, which prints the first returned secret.
2. Register each client separately through the supported internal registration
   adapter. Capture the actual returned `client_id`; the logical name is **not**
   the generated `jnc_…` identifier. Store each secret only in its dedicated
   portal custody target. Never give the kernel the OAuth client secret.
3. Pin the actual UI client ID in the portal's UI OAuth configuration. Pin the
   actual MCP client ID in the portal's independent MCP OAuth configuration and
   the kernel's `MAP_SIMULATION_MCP_CLIENT_ID` allowlist. The kernel's UI
   audience remains `crea-sim`, and its MCP audience remains the exact resource
   URI. Keep generated IDs out of example declarations and do not guess them.
4. Janua CLI `provision apply` can write a mode-0600 secrets file. If used by an
   authorized operator, use **one manifest per invocation**, the default table
   format, `--quiet` and a fresh private `--secrets-file` path; import through the
   custody adapter and remove the temporary file. Do not select JSON/YAML output:
   the current CLI emits the returned secret there even with `--quiet`. A list
   manifest overwrites the same secrets-file path for each client. An idempotent
   200 response has no secret; preserve existing custody and never overwrite it
   with an ID-only file. These commands are not a deployment or permission grant.
5. Keep inference independent: a dedicated organization-bound machine client
   edge named `crea-sim-selva`, audience `selva-office`, scope `selva:infer`, grant
   `client_credentials`, no redirect URIs. Its `organization_id` must be the
   operator-resolved CTM UUID and its credentials must be held only by the
   gateway's inference adapter. Do not reuse another product's org, identity or
   generic worker token. Do not pass a trainee UI/MCP token to Selva or use the
   machine identity as a human MAP actor. No inference client is provisioned by
   the two human-client templates.

### Registering a new resource

1. Add a `ProtectedResource` to `_REGISTRY` in
   `apps/api/app/core/protected_resources.py`:
   - `resource`: the canonical URI (lowercase scheme and host, no default port,
     no trailing slash, no fragment). It must equal the `resource` field of the
     MCP server's protected-resource metadata (RFC 9728), because Claude sends
     exactly that value.
   - `display_name` and every scope `description`: plain Spanish for the
     person who reads the consent screen.
   - scopes: namespaced `area.thing:verb` names; never `offline_access`.
   - `client_policy`: the CIMD hosts, the exact CIMD client_id URLs Janua may
     fetch (each on one of those hosts), the exact https callback URIs, and
     whether loopback redirects are allowed.
   - `access_token_ttl_seconds` at most 900; the module refuses to import
     otherwise (`check_registry`).
2. Add the entry's expectations to `tests/unit/core/test_protected_resources.py`
   (including the exact set of registered resources), and its audience and
   isolation checks to `tests/unit/routers/test_oauth_protected_resources.py`.
3. Nothing else to wire: discovery lists the new scopes, and the CSP
   `form-action` directive picks up new callback origins from the registry
   (without it the browser silently blocks the redirect after «Permitir»).
4. Merge, promote (manual, `promote-to-prod.yml`), then run
   [the post-promote checks](../runbooks/mcp-connector-post-promote.md).

## What Claude needs, and what Janua answers

### ChatGPT (added 2026-11-12)

From OpenAI's authentication guide (https://developers.openai.com/plugins/build/auth),
checked 2026-11-12, and its published document at `https://chatgpt.com/oauth/client.json`:

| ChatGPT does / needs | Janua |
| --- | --- |
| Prefers a Client ID Metadata Document when `client_id_metadata_document_supported: true`; with servers that meet RFC 9207 it uses the stable `https://chatgpt.com/oauth/client.json` and redirect `https://chatgpt.com/connector_platform_oauth_redirect` | Advertised; `authorization_response_iss_parameter_supported: true` and `iss` on every authorization response, so the stable pair is used and pinned |
| Its document says `token_endpoint_auth_method: private_key_jwt` and lists `["none", "private_key_jwt"]` | A document qualifies when it says or supports `none`; Janua records it as `none` and treats it as public (PKCE, no secret). Janua advertises `none`, not `private_key_jwt` |
| PKCE `S256`; requires `code_challenge_methods_supported` | `["S256"]` |
| Appends `resource` to authorization and token requests | Required for CIMD clients |
| Per-callback ids `https://chatgpt.com/oauth/{callback_id}/client.json` for servers without RFC 9207 | Not pinned: refused |

Not verified from Janua's side: that the CIMD fetch from the production pods to
`chatgpt.com` succeeds (egress and the host's bot protection). The post-promote
probe in `docs/runbooks/mcp-connector-post-promote.md` checks it the same way as
for `claude.ai`.

Claude's connector client is stricter than the MCP specification in a few
places (https://claude.com/docs/connectors/building/authentication):

| Claude does / needs | Janua |
| --- | --- |
| Reads RFC 8414 metadata at `/.well-known/oauth-authorization-server` first, then OIDC discovery | Both paths serve the same document |
| Uses a Client ID Metadata Document only when the metadata has `client_id_metadata_document_supported: true` **and** `none` in `token_endpoint_auth_methods_supported`; otherwise falls back to DCR | Both advertised |
| Hosted apps identify as `https://claude.ai/oauth/mcp-oauth-client-metadata`, redirect `https://claude.ai/api/mcp/auth_callback` | Fetched (allowlisted host), exact match |
| Claude Code identifies as `https://claude.ai/oauth/claude-code-client-metadata`, redirects to `http://localhost:<port>/callback` or `http://127.0.0.1:<port>/callback` | Loopback matched with the port ignored |
| PKCE S256 on every authorization request; checks `code_challenge_methods_supported` | `["S256"]`; `plain` and missing PKCE are refused |
| Sends `resource` on authorization and token requests | Required for CIMD clients; must name a registered resource |
| Appends `offline_access` when the metadata lists it | Issues a refresh token only then |
| Token requests are `application/x-www-form-urlencoded` | Read as form fields |
| Refresh: needs RFC 6749 `invalid_grant` for a dead refresh token, and the new refresh token in the same response | Yes, both |
| 10 s for discovery, registration and token; 30 s for refresh | No outbound call on the token endpoint; the only outbound call (CIMD fetch, cached 5 minutes) happens at `/authorize` and is capped at 5 s |
| Calls from `160.79.104.0/21` | `auth.madfam.io` must not challenge that range (Cloudflare WAF / bot rules) |

The resource side (the MCP server) must answer an unauthenticated call with
`401` and `WWW-Authenticate: Bearer resource_metadata="…"`, and serve
protected-resource metadata whose `authorization_servers` lists
`https://auth.madfam.io` first and whose `resource` is the registered URI.

## Tokens

**Access token** (RFC 9068 JWT, RS256, verify with `https://auth.madfam.io/.well-known/jwks.json`):

| Part | Value |
| --- | --- |
| header `typ` | `at+jwt` |
| `iss` | `https://auth.madfam.io` (the discovery issuer) |
| `aud` | the resource URI exactly |
| `sub` | the person's Janua user id: the same `sub` as their ID token and as their MAP session token, i.e. what crea-map stores in `Member.januaSubject` |
| `client_id` | the CIMD URL (`https://claude.ai/oauth/…`) or the registered `jnc_…` id |
| `scope` | the granted resource scopes, space-separated (never `offline_access`) |
| `iat`, `exp`, `jti` | `exp - iat` = the resource's lifetime (900 s for the MAP) |

It deliberately has no Janua `type` claim, no email, roles or organization
claims. Every Janua verifier of its own session tokens requires
`type == "access"`, so a resource token is never a Janua session. A MAP session
token (`aud` `crea-map`, `type` `access`) is not a resource token either: the
resource must check `typ`, `iss`, `aud` and `exp`. In Python:

```python
header = jwt.get_unverified_header(token)
assert header.get("typ", "").lower() in ("at+jwt", "application/at+jwt")
claims = jwt.decode(
    token,
    PyJWKClient("https://auth.madfam.io/.well-known/jwks.json").get_signing_key_from_jwt(token).key,
    algorithms=["RS256"],
    issuer="https://auth.madfam.io",
    audience="https://map.creatumundo.mx/api/mcp",
    options={"require": ["exp", "iat", "iss", "aud", "sub", "jti"]},
)
```

With `jose` (Node): `jwtVerify(token, createRemoteJWKSet(jwksUrl), { issuer,
audience, algorithms: ["RS256"], typ: "at+jwt" })`. Find the member by `sub`
only; mailbox equality must not establish identity.

**Refresh token**: read only by Janua. Single use: the first redemption wins;
presenting an already-used one is treated as theft and revokes the whole
family (that connection must be authorized again), and the answer is
`invalid_grant`. A refresh may narrow the scope (`scope=` a subset) but never
widen it; the rotated refresh token keeps the original grant.

**Revocation**: `POST /api/v1/oauth/revoke` with `token` and `client_id` (a
CIMD client sends no secret). A refresh token revokes its family. Access tokens
are verified offline and expire within 15 minutes, so revoking one has no
effect. Introspection answers `{"active": false}` for resource tokens: the
resource verifies them offline against the JWKS.

## Clients

- **Client ID Metadata Documents** (draft-ietf-oauth-client-id-metadata-document):
  an `https` client_id is fetched only when it is one of the resource's
  pinned client_id URLs, on its host allowlist; the URL fetched is the
  registry's string, never the request's (a new Claude client URL needs a
  registry change). The URL must be `https`, default port, no user info, query or
  fragment, a real path without dot segments, a host name (not an IP). Every
  address the host resolves to must be public; the connection goes to the
  checked address (TLS still verified against the host name); no redirects;
  `200`, JSON, at most 10 KB, within 5 s overall. The document must name
  itself (`client_id` equal to the URL), be a public client
  (`token_endpoint_auth_method: none`), list `redirect_uris`, and carry no
  secret. Valid documents are cached per process for their `max-age` (at most
  an hour, 64 entries); failures are never cached.
- **Registered clients** (`jnc_…`, created through the admin API; this is
  also what Claude's "use your own OAuth client" option uses): allowed when
  every registered redirect URI is inside the resource's policy
  (the production MAP uses `https://claude.ai/api/mcp/auth_callback` or loopback;
  training uses its sole portal callback), and the request uses
  one of them. A confidential client authenticates at the token endpoint as
  usual. Prefer the CIMD path: Janua's CORS layer trusts the origin of every
  registered redirect URI, with credentials, so a registered loopback client
  also opens the API to that local origin.
- **Dynamic Client Registration**: Janua has no RFC 7591 endpoint, and
  discovery does not advertise a `registration_endpoint`. Until 2026-11 it
  listed `/api/v1/oauth/register`, which answered 404, so an MCP client that
  tried registration before CIMD failed before sign-in started. Use CIMD or a
  registered client. A unit test fails if the discovery document names a URL
  the app does not serve.

## Consent

A resource-bound request always shows the consent screen, in Spanish, and
nothing is remembered: no client is pre-consented, so a program on the same
computer cannot obtain a code silently by posing as Claude Code. The page names
the resource, the app by host (the CIMD URL's host, or the redirect host for a
registered client; the self-declared name only as a secondary line), where the
browser goes next, each scope in plain words, the refresh-token lifetime when
one is requested, and the signed-in account. When the redirect is a loopback
address it says the authorization goes to «una aplicación en esta computadora»
and warns that any local program could pose as the app.

## Errors

At `/authorize`, problems with the client or its redirect URI render a `400`
page and never redirect (RFC 6749 §4.1.2.1): unknown or refused client, CIMD
fetch or validation failure, unregistered redirect URI. After that, errors go
back to the redirect URI with `error`, `error_description`, `state` and `iss`:

| `error` | When |
| --- | --- |
| `invalid_target` | `resource` missing (CIMD client), malformed, unknown, or more than one |
| `unsupported_response_type` | anything but `code` |
| `unauthorized_client` | the client or redirect URI is outside the resource's policy |
| `invalid_request` | no `code_challenge`, method not `S256`, malformed challenge |
| `invalid_scope` | no requested scope belongs to the resource |
| `login_required` / `consent_required` | `prompt=none` (consent is always interactive) |
| `access_denied` | the person pressed «Cancelar» |

The token endpoint answers RFC 6749 §5.2 JSON (`{"error", "error_description"}`,
`Cache-Control: no-store`) on this path: `invalid_client` (401),
`invalid_grant` (bad, expired, reused, revoked or foreign code or refresh
token; inactive account), `invalid_target` (a `resource` different from the
grant's, or a default-flow code), `invalid_scope` (a refresh that adds scopes),
`invalid_request`, `unauthorized_client`. Redis unavailable is `503` with
`Retry-After`, never `invalid_grant`.

## Known limits

- One resource per request (RFC 8707 allows several).
- `http://[::1]` redirects match, but CSP `form-action` cannot list an IPv6
  literal, so a browser may block the redirect after the consent POST. Claude
  Code uses `localhost` and `127.0.0.1`.
- `sub` is whichever Janua account the person signs in with at
  `auth.madfam.io`. If one email exists in more than one user pool, the hosted
  login may pick a different account than the one the MAP knows, and the MAP
  will not recognize the token.
- The access token carries no email, so a MAP member who has never signed in
  to the MAP (provisional `pending:` subject) is not recognized until they do.
- A connection is not tied to a Janua session: signing out, "sign out
  everywhere" or a password change does not end it. It ends when the client
  revokes it (removing the connector), when the account stops being active, or
  at the latest 30 days after consent. There is no operator switch for one
  connection yet; suspending the account ends all of them at the next refresh
  (access tokens already issued run out within 15 minutes).
- Consent grants are logged (`oauth.resource_consent.granted`,
  `oauth.resource_token.issued`) but not written to `audit_logs`: the audit
  event type is a database enum and a new value needs a migration.

## Enclii Depot Data API

For each Data API request, the Depot gateway sends the original human access token to
`GET /api/v1/oauth/data-api/membership` on its configured Janua issuer using the
`Authorization: Bearer` header. The route accepts no parameters. Its response is
marked `Cache-Control: no-store`. The gateway must deny access on a non-200 response,
a redirect, an unavailable service, or any mismatch with its expected subject, tenant,
registered client or addon audience.

Janua validates the access-token signature, issuer, expiry and revocation. A Depot token
has one audience, `urn:enclii:depot:<canonical lowercase addon UUID>`, the granted
`data-api` scope, and the scalar `authenticated` role. Janua rechecks the enabled
OAuth registration, its current audience, owning organization, allowed scope and human
authorization-code grant. A database join must find the same enabled human user and
an active membership in that client's organization. This also applies when the person
has several memberships. Session cookies, technical logins and machine tokens cannot
satisfy the check. No client or membership is created here.

A successful response has exactly `active: true`, `sub` (user UUID), `tenant_id`
(organization UUID), `client_id` and `aud` (the full addon URN). A malformed or
ineligible bearer receives 401, a missing active grant or membership receives 403,
and an unavailable authority receives 503. Requests with parameters receive 400.
This approval is limited to the current request and exposes no roster, user profile
or roles for other applications.
