# Janua Integration Guide

**Last Updated**: 2026-05-06
**Audience**: Any developer integrating Janua as their OAuth2/OIDC identity provider

---

## 1. Quick Start (5 min)

### Register an OAuth Client

Create an OAuth client for your application using one of these methods.

For MADFAM ecosystem apps, the preferred method is product-owned zero-touch bootstrap:

```bash
curl -X POST https://auth.madfam.io/api/v1/oauth/clients/register \
  -H "X-Internal-API-Key: $JANUA_INTERNAL_API_KEY" \
  -H "Content-Type: application/json" \
  -d @infra/oauth-redirect-uris.json
```

The bootstrap endpoint is idempotent and convergent. If the client already exists, Janua reconciles non-secret fields and returns the client without re-exposing `client_secret`.

**Via Dashboard UI** (preferred):

1. Sign in at [app.janua.dev](https://app.janua.dev).
2. Navigate to **Settings > OAuth Clients**.
3. Click **Create Client** and fill in your app name, redirect URIs, and audience string.
4. Copy the generated `client_id` and `client_secret`.

**Via CLI (recommended for consumer repos)**:

```bash
# janua.client.yaml in your app repo — see examples/consumer-bootstrap/
janua provision apply -f janua.client.yaml
```

Requires `JANUA_INTERNAL_API_KEY` (from Enclii/Vault). Idempotent by client name.

**Via register API (CI/scripts)**:

```bash
curl -X POST https://api.janua.dev/api/v1/oauth/clients/register \
  -H "X-Internal-API-Key: $JANUA_INTERNAL_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "your-app-name",
    "redirect_uris": ["https://your-app.example.com/api/auth/callback"],
    "audience": "your-app-api",
    "allowed_scopes": ["openid", "profile", "email"]
  }'
```

**Via admin API** (operators with a user token):

```bash
curl -X POST https://api.janua.dev/api/v1/oauth/clients \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  ...
```

> **Interactive login vs. service client — register the right one.** A client is
> either for **browser logins** (grant `authorization_code`, PKCE, and one or more
> `redirect_uris`) or for **machine-to-machine** calls (grant `client_credentials`,
> no `redirect_uris`). They are not interchangeable: point a browser flow at a
> `client_credentials` client and `/oauth/authorize` returns "Not Found" — there is
> no authorize flow to serve without a redirect URI and the authorization-code grant.
> Note that `enclii secrets provision oidc` mints a **service** (`client_credentials`)
> client; a surface with an interactive login must register a **separate**
> authorization-code client (with its callback URIs) for its browser sessions.
>
> **`allowed_scopes` bounds every token the client can obtain.** How a scope
> outside the set is handled depends on the grant:
>
> - **`client_credentials`** rejects the request with `400 invalid_scope: <scope>`
>   (`_parse_requested_scopes`). A service client's `allowed_scopes` must be a
>   superset of what it requests.
> - **`authorization_code`** (both `/oauth/authorize` endpoints) **narrows** the
>   request to the allowed set (RFC 6749 §3.3) before anything is stored, and the
>   token response's `scope` field reports what was granted. The standard OIDC
>   scopes `openid profile email offline_access` are always grantable on this
>   flow. Only a request of which nothing is allowed is refused, with a redirect
>   carrying `error=invalid_scope`. The code exchange narrows again to the
>   client's *current* `allowed_scopes`.
> - **`refresh_token`** re-narrows the scope carried by the refresh token to the
>   current `allowed_scopes`. It never widens: the request's `scope` parameter is
>   not read for this grant.
>
> So a custom scope (`ns:action`) an app needs in a user's access token must be
> in the client's `allowed_scopes`; add it with an admin
> `PATCH /api/v1/oauth/clients/{id}`. Otherwise it is dropped from the token, and
> Janua logs `oauth.scope_not_allowed_for_client` with the dropped scope names.
> Scopes that cannot be registered at all (for example `roles`) are always
> dropped; the `roles` *claim* does not depend on the scope.

### Add Environment Variables

Copy the credentials into your application's environment:

```bash
JANUA_CLIENT_ID=<client_id from registration>
JANUA_CLIENT_SECRET=<client_secret from registration>
JANUA_ISSUER_URL=https://api.janua.dev
JANUA_AUDIENCE=your-app-api
```

You are now ready to implement the authorization flow.

---

## 2. Environment Variables

The full set of variables available to consumer applications.

| Variable | Required | Description | Default |
|----------|----------|-------------|---------|
| `JANUA_CLIENT_ID` | Yes | OAuth client identifier from registration | -- |
| `JANUA_CLIENT_SECRET` | Confidential clients | OAuth client secret. Not required for public clients using PKCE only. | -- |
| `JANUA_ISSUER_URL` | Yes | Base URL of the Janua identity provider | `https://api.janua.dev` |
| `JANUA_AUDIENCE` | Yes | Audience string registered for your client. Must match the `aud` claim in issued tokens. | -- |
| `JANUA_JWKS_URL` | No | JWKS endpoint for token signature verification. Auto-derived from `JANUA_ISSUER_URL` if omitted. | `${JANUA_ISSUER_URL}/.well-known/jwks.json` |

Add these to your `.env.example` so other developers on your team know they are required.

---

## 3. Authorization Code Flow with PKCE

All clients should use the Authorization Code flow with Proof Key for Code Exchange (PKCE). This applies to both public clients (SPAs, mobile apps) and confidential clients (server-side apps).

```
1. App generates code_verifier + code_challenge (S256)
2. App redirects to: https://api.janua.dev/oauth/authorize
     ?response_type=code
     &client_id=YOUR_CLIENT_ID
     &redirect_uri=YOUR_CALLBACK_URL
     &scope=openid profile email
     &code_challenge=...
     &code_challenge_method=S256
     &state=RANDOM_STATE
3. User authenticates on Janua
4. Janua redirects to YOUR_CALLBACK_URL?code=AUTH_CODE&state=...
5. App exchanges code + code_verifier for tokens at /oauth/token
6. App validates the returned JWT and creates a local session
```

**Discovery endpoints**:

- OIDC Configuration: `https://api.janua.dev/.well-known/openid-configuration`
- JWKS: `https://api.janua.dev/.well-known/jwks.json`

---

## 4. Token Validation

Every consumer application must validate JWTs issued by Janua before trusting their claims.

The full contract (issuer selection, JWKS, `kid` rotation, audience per token type) is in [`docs/reference/ISSUER_AND_JWKS.md`](../reference/ISSUER_AND_JWKS.md).

### Required Checks

| Check | Expected Value |
|-------|----------------|
| Algorithm | `RS256`, from a fixed allow-list in your code (never from the token header) |
| `iss` (issuer) | The `issuer` from your deployment's `/.well-known/openid-configuration` (`https://<JANUA_CUSTOM_DOMAIN>` on a white-label deployment, else `https://api.janua.dev`) |
| `aud` (audience) | Your registered audience string (e.g., `dhanam-api`) |
| `exp` (expiry) | Must be in the future |
| `type` | Must equal `access`; refresh, guest, SSO-cookie and other token kinds share the issuer and key |
| Signature | Valid against the JWKS key with the token's `kid`; a first-party session token has no `kid`, so try each RS256 key ([key selection](../reference/ISSUER_AND_JWKS.md#selecting-the-key)) |

### Audience Claim

The `aud` claim prevents cross-application token reuse. Each consumer application registers an audience string when creating its OAuth client (for example, `dhanam-api`, `enclii-api`, `stratum-tcg-api`). During token validation, your application must reject any token whose `aud` value does not exactly match your registered audience. This is a case-sensitive comparison.

Janua does not enforce that an audience belongs to one client: several clients can carry the same value. An audience is limited to clients a platform admin registered only when it is reserved in `apps/api/app/core/reserved_oauth_boundaries.py`; otherwise also check `client_id`. See [Audience](../reference/ISSUER_AND_JWKS.md#audience).

Without audience validation, a token issued for one application could be replayed against another, bypassing authorization boundaries.

### Standard JWT Claims

| Claim | Type | Description |
|-------|------|-------------|
| `sub` | string | Unique user identifier |
| `email` | string | User's email address |
| `roles` | string[] | Assigned roles; application roles (`<app>:<role>`) only of the primary organization |
| `tier` | string | Subscription tier (community, pro, scale, enterprise) |
| `orgs` | object[] | Every **active** membership at mint: `{id, slug, role}` |
| `org_id` | string | The primary organization; **absent** for a person with several organizations and none chosen (see below) |

### People in several organizations: `org_id` and `roles`

Read this before you compare `org_id` with anything. The full rules are in
[`CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md` §3](../architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md#3-forma-de-los-claims).

- `org_id` (with `tenant_id`, `org_slug`, `madfam_org_roles`) names **one**
  organization: the only active membership, or, with several, the one
  `users.tenant_id` names, or the **primary organization** an operator set
  (`POST /api/v1/internal/primary-organization/set`). With several memberships
  and none of those, Janua does not guess: the token carries `orgs` and
  **nothing else** — no `org_id` and no application role.
- **If your product adds a membership, set the primary in the same flow.**
  Adding a person to a second organization without it silently strips `org_id`
  and every application role from their next token (sign-in or refresh). No
  error is raised anywhere; the person simply stops passing your role checks.
  In November 2026 eighteen people were in that state at once. See
  [API Reference → Internal API — Primary Organization](../api/API_REFERENCE.md#internal-api--primary-organization).
- **A foreign `org_id` is not by itself a tenant mismatch.** An advisor or a
  firm serving several clients carries the `org_id` of *their own* primary
  organization. When they open a client's workspace, check the workspace's
  organization against `orgs[].id` (active membership at mint) before you
  refuse. Decide what they may do in that organization from your own records
  for that organization, never from `roles`, which belong to the primary
  organization only. A resource
  server that compared a multi-organization advisor's `org_id` with a client
  workspace's organization refused a legitimate member (2026-11-18).
- Membership in `orgs` is evidence at mint, not a live check: re-read it at
  refresh, as for any claim.

### A person with no organization

Only Janua creates organizations (owner ruling V14: checkout requires the buyer
to create or pick an organization before paying). When a signed-in person's
token has no `org_id` and an empty or absent `orgs`, send the browser to
Janua's hosted page instead of creating anything yourself:

```
GET https://auth.madfam.io/api/v1/auth/organization/new
    ?client_id=<your OAuth client_id>
    &return_to=<one of your client's registered redirect_uris, byte for byte>
    &state=<opaque value you can correlate, optional>
    &ui_locales=es-MX            (optional; English otherwise)
```

**One-time setup.** Register the page you want the person to come back to as
an extra entry in your client's `redirect_uris` (in `janua.client.yaml`, then
`janua provision apply`), for example
`https://app.example.com/checkout/organization-ready`. It must be an `https`
page on your own host (`http` only on `localhost`/`127.0.0.1` for
development). Your client must be registered by a platform admin (every
provisioning path does this), must have the `authorization_code` grant, and
must not be bound to an organization.

**Sequence.**

1. Your product sees a token without an organization and stops before payment
   (Dhanam answers `no_organization`).
2. It redirects the browser to the URL above. The person is already signed in
   to Janua in this browser; if not, Janua's hosted login runs first and comes
   back to the page. A person who must use a second factor (as at
   `/oauth/authorize`) goes through the hosted second-factor step first.
3. Janua shows one field (the organization's name), creates the organization
   with the person as its active `admin`, records an `org.create` audit entry,
   and redirects the browser to `return_to` with:
   `organization_status=created&state=<your state>&iss=<issuer>`.
4. Your return page gets a **fresh token**: a refresh-token grant, or a new
   authorization request (`prompt=none` only if your public client is marked for
   silent sign-in; otherwise a normal authorize, which a first-party client
   completes without a consent screen). Both mint the organization claims
   again, so `org_id` and `orgs` now name the new organization.
5. Read the organization from that token's `org_id`, never from the URL, then
   continue to payment.

The return URL carries **no token and no organization id**: nothing in it
grants anything, and `organization_status` is only a hint for which screen to
show. Other values:

| `organization_status` | Meaning |
|---|---|
| `created` | An organization was created. Get a fresh token. |
| `existing` | The person already holds an active membership; nothing was created. Get a fresh token and let them pick (with several memberships, `orgs` lists them). |
| `cancelled` | The person pressed «Cancel». Nothing was created. |
| `email_verification_required` | Their email address is not verified yet; nothing was created. |

A `client_id` or `return_to` that does not pass these checks gets a «this link
can't be used» page with nothing to follow; Janua never redirects to it.
The page posts the form to itself and then redirects to your return page; that
redirect is part of the form submission, so your return origin must be in the
API's central CSP `form-action` list (`app/middleware/security_headers.py`).
MADFAM product domains already are. Implementation:
`apps/api/app/auth/hosted_organization.py`.

### Code Examples

The Node.js and Python examples look the signing key up by `kid`. That covers
OAuth/OIDC and `client_credentials` access tokens, which always carry one. A
service that also accepts first-party session tokens (no `kid`) selects keys as
in [ISSUER_AND_JWKS.md](../reference/ISSUER_AND_JWKS.md#example-python-pyjwt).

**Node.js**

```typescript
import jwt from "jsonwebtoken";
import jwksClient from "jwks-rsa";

const client = jwksClient({
  jwksUri: "https://api.janua.dev/.well-known/jwks.json",
  cache: true,
  rateLimit: true,
});

function getKey(header: jwt.JwtHeader, callback: jwt.SigningKeyCallback) {
  client.getSigningKey(header.kid, (err, key) => {
    callback(err, key?.getPublicKey());
  });
}

export function verifyJanuaToken(token: string): Promise<jwt.JwtPayload> {
  return new Promise((resolve, reject) => {
    jwt.verify(
      token,
      getKey,
      {
        issuer: "https://api.janua.dev",
        audience: process.env.JANUA_AUDIENCE,
        algorithms: ["RS256"],
      },
      (err, decoded) => {
        if (err) reject(err);
        else if ((decoded as jwt.JwtPayload).type !== "access") reject(new Error("not an access token"));
        else resolve(decoded as jwt.JwtPayload);
      }
    );
  });
}
```

**Python**

```python
import jwt
import os

JWKS_URL = os.environ.get("JANUA_JWKS_URL", "https://api.janua.dev/.well-known/jwks.json")
ISSUER = os.environ.get("JANUA_ISSUER_URL", "https://api.janua.dev")
AUDIENCE = os.environ["JANUA_AUDIENCE"]

jwks_client = jwt.PyJWKClient(JWKS_URL)

def verify_janua_token(token: str) -> dict:
    signing_key = jwks_client.get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        issuer=ISSUER,
        audience=AUDIENCE,
    )
    if claims.get("type") != "access":
        raise jwt.InvalidTokenError("not an access token")
    return claims
```

**Go**

```go
package auth

import (
	"context"
	"fmt"
	"os"
	"time"

	"github.com/lestrrat-go/jwx/v2/jwk"
	"github.com/lestrrat-go/jwx/v2/jws"
	"github.com/lestrrat-go/jwx/v2/jwt"
)

type Verifier struct {
	cache    *jwk.Cache
	issuer   string
	audience string
	jwksURL  string
}

func NewVerifier() (*Verifier, error) {
	issuer := os.Getenv("JANUA_ISSUER_URL")
	if issuer == "" {
		issuer = "https://api.janua.dev"
	}

	jwksURL := os.Getenv("JANUA_JWKS_URL")
	if jwksURL == "" {
		jwksURL = issuer + "/.well-known/jwks.json"
	}

	audience := os.Getenv("JANUA_AUDIENCE")
	if audience == "" {
		return nil, fmt.Errorf("JANUA_AUDIENCE is required")
	}

	ctx := context.Background()
	cache := jwk.NewCache(ctx)
	err := cache.Register(jwksURL, jwk.WithMinRefreshInterval(1*time.Hour))
	if err != nil {
		return nil, fmt.Errorf("failed to register JWKS: %w", err)
	}

	// Force an initial fetch to verify connectivity.
	_, err = cache.Refresh(ctx, jwksURL)
	if err != nil {
		return nil, fmt.Errorf("failed to fetch JWKS: %w", err)
	}

	return &Verifier{
		cache:    cache,
		issuer:   issuer,
		audience: audience,
		jwksURL:  jwksURL,
	}, nil
}

func (v *Verifier) Verify(ctx context.Context, tokenString string) (jwt.Token, error) {
	keySet, err := v.cache.Get(ctx, v.jwksURL)
	if err != nil {
		return nil, fmt.Errorf("failed to get JWKS: %w", err)
	}

	token, err := jwt.Parse(
		[]byte(tokenString),
		jwt.WithKeySet(keySet),
		jwt.WithValidate(true),
		jwt.WithIssuer(v.issuer),
		jwt.WithAudience(v.audience),
		jwt.WithAcceptableSkew(30*time.Second),
	)
	if err != nil {
		return nil, fmt.Errorf("token validation failed: %w", err)
	}

	// Verify the algorithm is RS256.
	msg, err := jws.Parse([]byte(tokenString))
	if err != nil {
		return nil, fmt.Errorf("failed to parse JWS: %w", err)
	}
	for _, sig := range msg.Signatures() {
		if sig.ProtectedHeaders().Algorithm() != jws.RS256 {
			return nil, fmt.Errorf("unexpected algorithm: %s", sig.ProtectedHeaders().Algorithm())
		}
	}

	// Only access tokens: refresh, guest and cookie tokens share the issuer and key.
	if typ, _ := token.Get("type"); typ != "access" {
		return nil, fmt.Errorf("not an access token")
	}

	return token, nil
}
```

---

## 5. JWKS Caching Best Practices

Fetching the JWKS on every request adds latency and puts unnecessary load on the identity provider. Follow these guidelines for production deployments.

**Cache responses aggressively.** A TTL of 1 hour is a reasonable default. JWKS key sets change infrequently (only during key rotation events).

**Refresh on a miss.** If a token arrives with a `kid` that is not in your cached key set, or a token without a `kid` verifies against none of the cached keys, fetch the JWKS again before rejecting the token, at most once per minute. This handles key rotation without downtime.

**Use stale-while-revalidate.** When a cache refresh fails (network error, temporary outage), continue using the stale key set for a bounded period rather than rejecting all tokens. This keeps your service available during transient Janua outages.

**Avoid per-request fetches.** Libraries like `jwks-rsa` (Node.js) and `PyJWKClient` (Python) include built-in caching. The Go example above uses `jwk.Cache` from the `lestrrat-go/jwx` library with a 1-hour minimum refresh interval. Use these built-in mechanisms rather than implementing your own.

---

## 6. SDK Options

| SDK | Package | Best For |
|-----|---------|----------|
| React | `@janua/react-sdk` | React SPAs (Vite, CRA) |
| Next.js | `@janua/nextjs-sdk` | Next.js App Router apps |
| Vue | `@janua/vue-sdk` | Vue 3 apps |
| TypeScript | `@janua/typescript-sdk` | Low-level client, Node.js backends |
| Python | `@janua/python-sdk` (`janua-sdk` on PyPI) | Python backend services |

### Basic React Integration

```tsx
import { JanuaProvider, useJanua } from "@janua/react-sdk";

function App() {
  return (
    <JanuaProvider
      clientId={import.meta.env.VITE_JANUA_CLIENT_ID}
      issuerUrl="https://api.janua.dev"
      redirectUri={`${window.location.origin}/api/auth/callback`}
    >
      <YourApp />
    </JanuaProvider>
  );
}

function Profile() {
  const { user, isAuthenticated, login, logout } = useJanua();

  if (!isAuthenticated) {
    return <button onClick={login}>Sign in</button>;
  }

  return <p>Hello, {user.email}</p>;
}
```

The SDKs handle PKCE, token refresh, and session management automatically.

---

## 7. CORS

CORS origins are auto-provisioned from the `redirect_uris` you register with your OAuth client. When Janua processes a client registration or update, it extracts the origins from the redirect URIs and adds them to the allowed CORS list for that client.

No manual CORS configuration or admin intervention is needed. If your application makes cross-origin requests to Janua and receives CORS errors, verify that your redirect URIs are correctly registered and that the request origin matches one of them.

---

## 8. Troubleshooting

### CORS Errors

**Symptom**: Browser console shows `Access-Control-Allow-Origin` errors when calling Janua endpoints.

**Fix**: Verify that your application's origin matches one of the registered `redirect_uris` for your OAuth client. Update the client registration if your origin has changed.

### Token Audience Mismatch

**Symptom**: Token validation fails with "audience invalid" even though the user authenticated successfully.

**Fix**: Confirm that the `audience` value in your OAuth client registration matches exactly what your token validation code expects. These are case-sensitive strings. Check both the client registration in the Dashboard and your `JANUA_AUDIENCE` environment variable.

### A multi-organization person loses access

**Symptom**: A person who used to pass your role check is refused after being
added to another organization, or an advisor is refused on a client workspace
with a "tenant mismatch".

**Fix**: For the first, set their primary organization (see
[People in several organizations](#people-in-several-organizations-org_id-and-roles));
their next token carries `org_id` and the roles again. For the second, match the
workspace's organization against `orgs[].id`, not `org_id`.

### Expired Tokens

**Symptom**: API calls return `401` after a period of inactivity.

**Fix**: Implement token refresh. User access tokens expire after `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (default 480 minutes). Use the refresh token to obtain a new access token:

```
POST https://api.janua.dev/oauth/token
Content-Type: application/x-www-form-urlencoded

grant_type=refresh_token
&refresh_token=YOUR_REFRESH_TOKEN
&client_id=YOUR_CLIENT_ID
```

The Janua SDKs handle this automatically when configured.

### PKCE Failures

**Symptom**: Token exchange returns `invalid_grant` error.

**Fix**: Ensure the `code_verifier` sent to the token endpoint matches the `code_challenge` sent during the authorization request. Common causes:

- Using a different `code_verifier` than the one used to generate the `code_challenge`.
- URL-encoding issues with the base64url-encoded challenge.
- Reusing an authorization code (codes are single-use).

### JWT Signature Verification Fails

**Symptom**: Token validation throws "invalid signature" errors.

**Fix**: Ensure you are fetching keys from the correct JWKS endpoint (`<issuer>/.well-known/jwks.json`, the `jwks_uri` from discovery). If Janua recently rotated its signing keys, clear your JWKS cache and re-fetch. See [JWKS Caching Best Practices](#5-jwks-caching-best-practices) for cache invalidation strategies.

---

## Appendix A: Client registration paths

**Preferred for new consumer services:** `janua provision apply` (`@janua/cli`) or
`POST /api/v1/oauth/clients/register` from the service's own CI — no Janua repo changes.

**What the internal key may register.** With `X-Internal-API-Key` alone, `/register` creates an ordinary
client and re-registers an existing one with its current security values (description and links reconcile;
ordinary scopes may be added). A reserved name, audience, scope or grant, an organization binding, and any change
to an existing client's redirect URIs, audience or confidentiality, a pinned `client_id` on create, adding
`client_credentials`, and any scope or grant change on a client that already holds a reserved value, are a signed-in
platform admin's: `POST /api/v1/oauth/clients` and its update route, or a new client registered by an admin for a
confidentiality or organization change (`enclii` does this when run with an admin session instead of the internal
key). The internal scope-grant route likewise adds ordinary scopes only.

**Legacy operator bootstrap:** the seed script below remains for break-glass and initial
environment setup only.

### Running the Seed Script

```bash
cd apps/api
python scripts/seed_ecosystem_clients.py
```

The script is **idempotent** — it skips clients that already exist (matched by name or pre-assigned `client_id`) and only creates missing ones. Newly created clients print their credentials to stdout:

```
================================================================
  Client:  enclii-switchyard
  ID:      jnc_aBcDeFgHiJkLmNoPqRsTuVwXyZ012345
  Secret:  [stored — view prefix via DB or admin API]
================================================================
```

The full plaintext secret is printed **once** at creation time in the return value of the service call, then discarded. Copy the `ID` and secret into the corresponding application's `.env` file immediately — **the plaintext secret is not stored and cannot be retrieved later**. The secret prefix is stored in the `client_secret_prefix` DB column for identification.

### Credential Format

| Prefix | Meaning | Example |
|--------|---------|---------|
| `jnc_` | Janua Client ID | `jnc_aBcDeFgHiJkLmNoPqRsTuVwXyZ012345` |
| `jns_` | Janua Client Secret | `jns_aBcDeFgHiJkLmNoPqRsTuVwXyZ...` |

These prefixes match the format used by `OAuthClientService` when creating clients via the API. Production clients created through either path are interchangeable.

### Registered Ecosystem Clients

The seed script (`apps/api/scripts/seed_ecosystem_clients.py`) defines the following clients:

| Client Name | Audience | Description |
|-------------|----------|-------------|
| `janua-dashboard` | `janua.dev` | Janua user management dashboard |
| `enclii-dispatch` | `enclii-api` | Enclii platform administration console |
| `enclii-switchyard` | `enclii-api` | Enclii Switchyard platform UI |
| `tezca-web` | `tezca-api` | Tezca web application |
| `dhanam-web` | `dhanam-api` | Dhanam web application |
| `yantra4d-studio` | `yantra4d-api` | Yantra4D studio application |
| `yantra4d-admin` | `yantra4d-api` | Yantra4D admin panel |
| `stratum-tcg-client` | `stratum-tcg-api` | Stratum TCG client application |

Note: `enclii-dispatch` and `enclii-switchyard` share the `enclii-api` audience because both are Enclii services consuming the same backend. Similarly, `yantra4d-studio` and `yantra4d-admin` share `yantra4d-api`.

### Pre-assigned Client IDs

Some ecosystem clients have **pre-assigned `client_id` values** — these are hardcoded in both the seed script and the consumer app's deployed configuration. This avoids a chicken-and-egg problem: the consumer app ships with a known `client_id`, and the seed script registers that exact ID in the Janua database.

Clients with pre-assigned IDs: `enclii-dispatch`, `enclii-switchyard`, `dhanam-web`.

### Adding a New Ecosystem Client

1. Add `infra/oauth-redirect-uris.json` to the consumer repo.
2. Include both production and localhost `redirect_uris` for dev/prod parity.
3. Set `is_confidential=false` for browser/mobile public PKCE clients and `true` only for server-side clients that can hold a secret.
4. Add a consumer-owned bootstrap script that posts the file to `/api/v1/oauth/clients/register` with `X-Internal-API-Key`.
5. Run the bootstrap script against the target Janua environment.
6. Store the generated `jnc_*` client ID in public build env only when appropriate; store `jns_*` secrets only in server-side secret stores.
7. Update the app's `.env.example` with the required Janua variables and audience.

Do not add ordinary products to Janua seed scripts. Seed scripts are only for core bootstrap and disaster recovery.

For client management operations (rotation, deactivation), see `docs/guides/PROVIDER_OPERATIONS.md`.

---

## Appendix B: MADFAM Ecosystem Apps

This section lists the known MADFAM ecosystem applications and their Janua client configurations. If you are building a new application outside the MADFAM ecosystem, you do not need this section.

| Application | Status | Audience | Redirect URI(s) |
|-------------|--------|----------|-----------------|
| **Janua Dashboard** (app.janua.dev) | Fully integrated (dogfooding). See `apps/dashboard/lib/janua-client.ts`. | `janua.dev` | `https://app.janua.dev/api/auth/callback` |
| **Enclii Switchyard** (app.enclii.dev) | Working end-to-end. | `enclii-api` | `https://api.enclii.dev/v1/auth/callback`, `https://app.enclii.dev/auth/callback` |
| **Enclii Dispatch** (admin.enclii.dev) | OAuth client registered. Needs deployment with secret. | `enclii-api` | `https://admin.enclii.dev/auth/callback` |
| **Dhanam** (app.dhan.am) | OAuth client registered. Needs CORS fix in Dhanam repo. | `dhanam-api` | `https://app.dhan.am/auth/callback` |
| **Tezca** (tezca.mx) | SDK integrated. No sign-in UI yet (public-access MVP). | `tezca-api` | `https://tezca.mx/api/auth/callback/janua`, `https://tezca.mx/auth/callback` |
| **Yantra4D Studio** (4d-app.madfam.io) | Missing env vars in CI. Needs `JANUA_BASE_URL` + `JANUA_CLIENT_ID` secrets. | `yantra4d-api` | `https://4d-app.madfam.io/auth/callback` |
| **Yantra4D Admin** (4d-admin.madfam.io) | Admin panel. | `yantra4d-api` | `https://4d-admin.madfam.io/auth/callback` |
| **Stratum-TCG** (stratum-tcg.dev) | Auth disabled. Needs integration. | `stratum-tcg-api` | `https://stratum-tcg.dev/api/auth/callback` |
| **Coupler** (tools plane, TBD domain) | Planned — Phase 0 bootstrap. See [Appendix C](#appendix-c-coupler-agent-tool-plane). | `coupler-api` | TBD (`coupler` repo `janua.client.yaml`) |

---

## Appendix C: Coupler (Agent Tool Plane)

Coupler is the fourth MADFAM platform for **delegated SaaS tool execution** (Composio-class). Janua provides ConnectedAccount storage and OAuth; Coupler executes tools.

**Janua responsibilities:**

- Implement ADR-002 `ConnectedAccount` (P1 blocker)
- OAuth broker for GitHub, Slack, Google, Notion, Linear (v1 seed list)
- `POST /api/v1/connections/:id/token` for Coupler service delegation
- Audit ingest for connection and delegation events

**Janua MUST NOT:** host connector API logic, MCP for SaaS, or tool execution logs.

**Registration:** add `coupler-api` client via `janua provision apply` from `madfam-org/coupler` (not seed script).

**Docs:** [COUPLER_PROGRAM.md](../COUPLER_PROGRAM.md) · [enclii AGENT_TOOL_PLANE](https://github.com/madfam-org/enclii/blob/main/docs/strategy/AGENT_TOOL_PLANE.md)
