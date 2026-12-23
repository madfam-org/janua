# Janua API Reference

> **⚠️ DEPRECATED**: This file is deprecated and will be removed in a future release.
>
> **Please use the canonical API documentation:**
> - **Endpoint Reference**: [`/apps/api/docs/api/endpoints-reference.md`](/apps/api/docs/api/endpoints-reference.md)
> - **Rate Limiting**: [`/docs/api/RATE_LIMITING.md`](/docs/api/RATE_LIMITING.md)
> - **Error Handling**: [`/docs/guides/ERROR_HANDLING_GUIDE.md`](/docs/guides/ERROR_HANDLING_GUIDE.md)
> - **SDK Selection**: [`/docs/sdks/CHOOSE_YOUR_SDK.md`](/docs/sdks/CHOOSE_YOUR_SDK.md)

---

## Base URL

```
Production: https://api.janua.dev/v1
Development: http://localhost:8000/v1
```

## Authentication

All API requests require authentication using one of the following methods:

### API Key Authentication

Include your API key in the Authorization header:

```http
Authorization: Bearer YOUR_API_KEY
```

### JWT Authentication

After user login, use the JWT access token:

```http
Authorization: Bearer JWT_ACCESS_TOKEN
```

## Rate Limiting

- **Default**: 100 requests per minute per IP
- **Authenticated**: 1000 requests per minute per user
- **Enterprise**: Custom limits available

Rate limit headers:
```http
X-RateLimit-Limit: 1000
X-RateLimit-Remaining: 999
X-RateLimit-Reset: 1705590000
```

## Error Responses

All errors follow a consistent format:

```json
{
  "error": {
    "code": "INVALID_REQUEST",
    "message": "The request body is invalid",
    "details": {
      "field": "email",
      "reason": "Email is required"
    }
  },
  "request_id": "req_abc123"
}
```

### Error Codes

| Code | HTTP Status | Description |
|------|-------------|-------------|
| `UNAUTHORIZED` | 401 | Invalid or missing authentication |
| `FORBIDDEN` | 403 | Insufficient permissions |
| `NOT_FOUND` | 404 | Resource not found |
| `INVALID_REQUEST` | 400 | Invalid request parameters |
| `RATE_LIMITED` | 429 | Too many requests |
| `INTERNAL_ERROR` | 500 | Server error |

---

## Authentication Endpoints

### Sign Up

Create a new user account.

```http
POST /auth/signup
```

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "SecurePassword123!",
  "first_name": "John",
  "last_name": "Doe",
  "username": "johndoe"
}
```

**Response:**
```json
{
  "user": {
    "id": "usr_abc123",
    "email": "user@example.com",
    "email_verified": false,
    "username": "johndoe",
    "created_at": "2025-01-18T12:00:00Z"
  },
  "tokens": {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "refresh_token": "ref_xyz789",
    "expires_in": 3600
  }
}
```

### Sign In

Authenticate an existing user.

```http
POST /auth/signin
```

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "SecurePassword123!"
}
```

**Response:** Same as Sign Up

### Sign Out

Invalidate the current session.

```http
POST /auth/signout
```

**Headers:**
```http
Authorization: Bearer ACCESS_TOKEN
```

**Response:**
```json
{
  "success": true,
  "message": "Successfully signed out"
}
```

### Refresh Token

Get a new access token using a refresh token.

```http
POST /auth/refresh
```

**Request Body:**
```json
{
  "refresh_token": "ref_xyz789"
}
```

**Response:**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "refresh_token": "ref_new123",
  "expires_in": 3600
}
```

### Magic Link

Send a passwordless authentication link.

```http
POST /auth/magic-link
```

**Request Body:**
```json
{
  "email": "user@example.com",
  "redirect_url": "https://app.example.com/auth/callback"
}
```

**Response:**
```json
{
  "success": true,
  "message": "Magic link sent to email"
}
```

---

## User Management Endpoints

### Get Current User

```http
GET /users/me
```

**Response:**
```json
{
  "id": "usr_abc123",
  "email": "user@example.com",
  "email_verified": true,
  "username": "johndoe",
  "first_name": "John",
  "last_name": "Doe",
  "avatar_url": "https://cdn.janua.dev/avatars/usr_abc123.jpg",
  "metadata": {
    "preferences": {
      "theme": "dark",
      "language": "en"
    }
  },
  "created_at": "2025-01-18T12:00:00Z",
  "updated_at": "2025-01-18T14:00:00Z",
  "is_service_account": false,
  "spanish_formality": null
}
```

`spanish_formality` is how Spanish should address this person: `"tu"`,
`"usted"`, or `null` when they have not been asked yet. It is also reported on
`/users/{id}` and `/users/`, in `/oauth/userinfo` (profile scope), and as the
`spanish_formality` token claim once answered (absent before). Contract:
[`docs/EMAIL_SENDER_POLICY.md`](../EMAIL_SENDER_POLICY.md#tier-2-is-writable-2026-10-14).

`is_service_account` marks an identity as a technical/service account rather
than a person — a development access login, an importer, an integration
principal. Consuming apps read it to keep such identities out of rosters,
assignee pickers and document-signature fields. It is `false` for every person,
and reported on `/users/{id}`, `/users/` and
`/organizations/{id}/members` as well. Not to be confused with
`client_credentials` service tokens, which have no user row at all (see
`docs/service-tokens.md`). A technical account can also receive a token with no
browser through the RFC 7523 jwt-bearer grant: that token carries
`is_service_account: true` and `token_use: "jwt_bearer"` and never `auth_time`
or `amr` (see `docs/jwt-bearer-grant.md`, which also documents
`PUT`/`GET /api/v1/oauth/clients/{id}/jwt-bearer` and
`DELETE /api/v1/oauth/clients/{id}/jwt-bearer/keys/{kid}`). Full contract:
[`docs/architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md`](../architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md).

### Update User Profile

```http
PATCH /users/me
```

**Request Body:**
```json
{
  "first_name": "Jane",
  "last_name": "Smith",
  "metadata": {
    "preferences": {
      "theme": "light"
    }
  },
  "spanish_formality": "tu"
}
```

`spanish_formality` records the person's own answer to how Spanish should
address them. It must be exactly `"tu"` or `"usted"` (anything else is `422`).
Omit it to leave it unchanged. Unlike the other fields, an explicit `null` is
refused with `422`: `null` means "never asked", and an answer cannot be cleared
(send the other register instead). A change is audited (`audit_logs`, action
`user.update`, `details.field = "spanish_formality"`, old and new value) in the
same transaction as the write; repeating the stored value audits nothing.

### Delete User

```http
DELETE /users/me
```

**Response:**
```json
{
  "success": true,
  "message": "User account deleted"
}
```

### List User Sessions

```http
GET /users/me/sessions
```

**Response:**
```json
{
  "sessions": [
    {
      "id": "ses_123",
      "ip_address": "192.168.1.1",
      "user_agent": "Mozilla/5.0...",
      "device_info": {
        "browser": "Chrome",
        "os": "macOS",
        "device": "Desktop"
      },
      "location": {
        "city": "San Francisco",
        "country": "US"
      },
      "created_at": "2025-01-18T12:00:00Z",
      "last_active_at": "2025-01-18T14:00:00Z"
    }
  ],
  "total": 3
}
```

---

## Session Management

### Get Current Session

Retrieve information about the current user session.

```http
GET /sessions/current
```

**Headers:**
```http
Authorization: Bearer ACCESS_TOKEN
```

**Response:**
```json
{
  "session": {
    "id": "sess_abc123",
    "userId": "usr_xyz789",
    "createdAt": "2025-01-18T00:00:00Z",
    "expiresAt": "2025-01-18T01:00:00Z",
    "ipAddress": "192.168.1.1",
    "userAgent": "Mozilla/5.0...",
    "isActive": true
  }
}
```

### List User Sessions

Get all active sessions for the authenticated user.

```http
GET /sessions
```

**Headers:**
```http
Authorization: Bearer ACCESS_TOKEN
```

**Response:**
```json
{
  "sessions": [
    {
      "id": "sess_abc123",
      "createdAt": "2025-01-18T00:00:00Z",
      "lastActiveAt": "2025-01-18T00:30:00Z",
      "ipAddress": "192.168.1.1",
      "device": "Chrome on Windows",
      "isCurrent": true
    }
  ],
  "total": 3
}
```

### Revoke Session

Terminate a specific session.

```http
DELETE /sessions/:sessionId
```

**Headers:**
```http
Authorization: Bearer ACCESS_TOKEN
```

**Response:**
```json
{
  "success": true,
  "message": "Session revoked successfully"
}
```

### Revoke All Sessions

Terminate all sessions except the current one.

```http
POST /sessions/revoke-all
```

**Headers:**
```http
Authorization: Bearer ACCESS_TOKEN
```

**Response:**
```json
{
  "success": true,
  "revokedCount": 2,
  "message": "All other sessions revoked"
}
```

---

## Organization Management

### Create Organization

```http
POST /organizations
```

**Request Body:**
```json
{
  "name": "Acme Corporation",
  "slug": "acme-corp",
  "description": "Enterprise software solutions"
}
```

The creator becomes the organization's active `admin`. A product whose
signed-in person has no organization does not call this on their behalf: it
sends the browser to the hosted page `GET /api/v1/auth/organization/new`
(`client_id`, `return_to`, optional `state` and `ui_locales`), which creates
the organization with the same writer and returns to a registered redirect
URI. See [Ecosystem Integration → A person with no organization](../guides/ECOSYSTEM_INTEGRATION.md#a-person-with-no-organization).

### Get Organization

```http
GET /organizations/{org_id}
```

### Update Organization

```http
PATCH /organizations/{org_id}
```

### Delete Organization

```http
DELETE /organizations/{org_id}
```

### List Organization Members

```http
GET /organizations/{org_id}/members
GET /organizations/{org_id}/members?include_removed=true
```

Readers: the organization's owner, a member whose membership is active, and a
platform admin. Every refusal is the same `403`, an organization that does not
exist included.

The list holds the active memberships, oldest first. `include_removed=true`
adds every other state, so a console can show a suspended or removed account
apart from the active ones.

**Response:**
```json
[
  {
    "id": "5b0f6c1e-0000-4000-8000-000000000001",
    "user_id": "5b0f6c1e-0000-4000-8000-000000000002",
    "organization_id": "5b0f6c1e-0000-4000-8000-000000000003",
    "role": "admin",
    "status": "active",
    "joined_at": "2026-09-02T12:00:00",
    "metadata": null,
    "is_service_account": false
  }
]
```

A row carries ids, the role and the state. It has no name and no email.

### List Invitations

```http
GET /invitations/?organization_id={org_id}&status=pending
```

Readers: the owner and the active members of an organization read its
invitations. Without `organization_id` the list covers every organization the
caller belongs to; naming one narrows the list and never widens it.

| Query | Meaning |
|---|---|
| `organization_id` | One organization of the caller's |
| `status` | `pending`, `accepted`, `expired` or `revoked` |
| `email` | Part of the invited address |
| `skip`, `limit` | Paging; `limit` is 1 to 1000, 100 by default |

**Response:**
```json
{
  "invitations": [
    {
      "id": "5b0f6c1e-0000-4000-8000-000000000004",
      "organization_id": "5b0f6c1e-0000-4000-8000-000000000003",
      "email": "newmember@example.com",
      "role": "member",
      "status": "pending",
      "invited_by": "5b0f6c1e-0000-4000-8000-000000000002",
      "message": "Join our team!",
      "expires_at": "2026-12-29T12:00:00",
      "created_at": "2026-12-22T12:00:00",
      "invite_url": "https://app.example.com/invitations/accept?token=...",
      "email_sent": true,
      "email_status": "acknowledged"
    }
  ],
  "total": 1,
  "pending_count": 1,
  "accepted_count": 0,
  "expired_count": 0
}
```

`invite_url` is the link the invitation is accepted with. It is returned to the
owner and the active admins of the invitation's organization. Any other member
reads the same invitation with `"invite_url": ""`.

### Read an Invitation

```http
GET /invitations/{invitation_id}
```

The same readers and the same rule for `invite_url` as the list. An invitation
of an organization the caller does not belong to is a `404`.

### Invite Member

```http
POST /organizations/{org_id}/invitations
```

**Request Body:**
```json
{
  "email": "newmember@example.com",
  "role": "member",
  "message": "Join our team!"
}
```

---

## Multi-Factor Authentication

### Enable TOTP

```http
POST /mfa/totp/enable
```

**Response:**
```json
{
  "secret": "JBSWY3DPEHPK3PXP",
  "qr_code": "data:image/png;base64,...",
  "backup_codes": [
    "ABC123",
    "DEF456",
    "GHI789"
  ]
}
```

### Verify TOTP

```http
POST /mfa/totp/verify
```

**Request Body:**
```json
{
  "code": "123456"
}
```

### Disable MFA

```http
POST /mfa/disable
```

---

## Passkeys (WebAuthn)

### Register Passkey Options

```http
GET /passkeys/register/options
```

### Verify Passkey Registration

```http
POST /passkeys/register/verify
```

### Authentication Options

```http
GET /passkeys/authenticate/options
```

### Verify Passkey Authentication

```http
POST /passkeys/authenticate/verify
```

---

## Webhooks

### Create Webhook

```http
POST /webhooks
```

**Request Body:**
```json
{
  "url": "https://app.example.com/webhook",
  "events": [
    "user.created",
    "user.updated",
    "user.deleted",
    "session.created"
  ],
  "description": "Main webhook endpoint"
}
```

### List Webhooks

```http
GET /webhooks
```

### Update Webhook

```http
PATCH /webhooks/{webhook_id}
```

### Delete Webhook

```http
DELETE /webhooks/{webhook_id}
```

### Test Webhook

```http
POST /webhooks/{webhook_id}/test
```

---

## OAuth Providers

### Available Providers

- Google: `/auth/oauth/google`
- GitHub: `/auth/oauth/github`  
- Microsoft: `/auth/oauth/microsoft`
- Discord: `/auth/oauth/discord`
- Twitter: `/auth/oauth/twitter`

### OAuth Flow

1. **Initialize OAuth:**
```http
GET /auth/oauth/{provider}?redirect_url=https://app.example.com/callback
```

2. **Handle Callback:**
```http
GET /auth/oauth/{provider}/callback?code=AUTH_CODE&state=STATE_TOKEN
```

---

## Admin Endpoints

### List Users (Admin Only)

```http
GET /admin/users?page=1&limit=50
```

### Get User by ID

```http
GET /admin/users/{user_id}
```

### Suspend User

```http
POST /admin/users/{user_id}/suspend
```

### Audit Logs

```http
GET /admin/audit-logs?start_date=2025-01-01&end_date=2025-01-31
```

---

## SDK Usage Examples

### TypeScript/JavaScript

```typescript
import { JanuaClient } from '@janua/typescript-sdk';

const client = new JanuaClient({
  baseURL: 'https://api.janua.dev',
  apiKey: 'YOUR_API_KEY'
});

// Sign up
const { user, tokens } = await client.auth.signUp({
  email: 'user@example.com',
  password: 'SecurePassword123!'
});

// Get current user
const currentUser = await client.users.getCurrentUser();
```

### Python

```python
from janua import JanuaClient

client = JanuaClient(base_url="https://api.janua.dev")

# Sign in
response = await client.auth.sign_in(
    email="user@example.com",
    password="SecurePassword123!"
)

# Update profile
await client.users.update_profile(
    first_name="Jane",
    last_name="Smith"
)
```

### React

```jsx
import { useAuth } from '@janua/react-sdk';

function MyComponent() {
  const { signIn, user, isAuthenticated } = useAuth();

  const handleLogin = async () => {
    await signIn('user@example.com', 'password');
  };

  return (
    <div>
      {isAuthenticated ? (
        <p>Welcome, {user.email}!</p>
      ) : (
        <button onClick={handleLogin}>Sign In</button>
      )}
    </div>
  );
}
```

---

## Webhook Events

### Event Types

| Event | Description |
|-------|-------------|
| `user.created` | New user registered |
| `user.updated` | User profile updated |
| `user.deleted` | User account deleted |
| `user.email_verified` | Email address verified |
| `session.created` | New login session |
| `session.deleted` | User signed out |
| `organization.created` | New organization |
| `organization.member_added` | Member joined org |
| `mfa.enabled` | MFA activated |
| `passkey.created` | Passkey registered |

### Webhook Payload

```json
{
  "id": "evt_123",
  "type": "user.created",
  "created_at": "2025-01-18T12:00:00Z",
  "data": {
    "user": {
      "id": "usr_abc123",
      "email": "user@example.com"
    }
  }
}
```

### Webhook Security

Verify webhook signatures:

```typescript
import { verifyWebhookSignature } from '@janua/typescript-sdk';

const isValid = verifyWebhookSignature(
  payload,
  signature,
  secret
);
```

---

## Internal API — Spanish Register Relay

A product that asked a person how Spanish should address them (nauta does
during onboarding) relays the answer here, so every other surface — janua's
mail first — honours it instead of asking again. Authenticated with the
`X-Internal-API-Key` header like every `/api/v1/internal/*` endpoint: a missing
header is `422`, a wrong key `401`, an unconfigured key `503`.

```http
POST /api/v1/internal/users/spanish-formality
```

**Request Body** — address the person by `user_id` (the `sub` of their janua
token):
```json
{
  "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "spanish_formality": "tu",
  "source_app": "nauta"
}
```

…or by `email` within one organization:
```json
{
  "email": "persona@example.com",
  "organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "spanish_formality": "usted",
  "source_app": "phynd-crm"
}
```

| Field | Rule |
|---|---|
| `user_id` / `email` | exactly one. With `email`, `organization_id` is required and the person must hold a membership in that organization. With `user_id`, `organization_id` is optional; when sent, the same membership rule applies. |
| `spanish_formality` | required, exactly `"tu"` or `"usted"`. `null` is `422`: NULL means "never asked" and cannot be written back. |
| `source_app` | required, a lowercase product slug (`^[a-z0-9][a-z0-9._-]{0,63}$`). Recorded on the audit row: the key is shared, so this is the only record of which product relayed the answer. |

**Response** — always `200` when the person exists:
```json
{
  "id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "spanish_formality": "tu",
  "previous_spanish_formality": null,
  "changed": true
}
```

Idempotent: relaying the stored answer returns `changed: false` and writes no
audit row. A different answer is recorded (it is the person's own latest
answer), with an `audit_logs` row: action `user.update`, `user_id` NULL (a
service acted), `resource_id` the person, `details` = `field`, `old`, `new`,
`source: "product"`, `source_app`, `actor: "internal-api-key"`. `404` when there
is no such person for the caller (unknown, deleted, or not a member of the
organization named); `409` when an email matches people in more than one
identity pool.

Read the `spanish_formality` token claim first and relay only when it is absent.
Access tokens pick up a change at their next refresh; `/oauth/userinfo` and
`/users/me` read it live.

---

## Internal API — Sign-in Address Change

Changes the address a person signs in with, for a person the calling
organization holds, without changing who they are: the user id (the `sub`
relying parties store) stays. Same `X-Internal-API-Key` authentication as every
`/api/v1/internal/*` endpoint (missing header `422`, wrong key `401`,
unconfigured key `503`).

```http
POST /api/v1/internal/users/change-email
```

```json
{
  "organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "current_email": "persona@example.com",
  "new_email": "persona.nueva@example.com",
  "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
}
```

| Field | Rule |
|---|---|
| `organization_id` | required. The person must hold a membership there whose status is not `removed`. |
| `current_email`, `new_email` | required, validated as addresses (`422` otherwise), compared trimmed and case-insensitively; the new one is stored lower-cased. |
| `user_id` | optional. When sent, the resolved person must have this id (`409` otherwise). Callers that store the `sub` should send it. |

**What a change does**, in one transaction:

- `email` becomes the new address; `email_verified` becomes `false` and
  `email_verified_at` NULL. Password, MFA, passkeys and linked social accounts
  are not touched.
- Every open session is revoked (`revoked_reason = "email_changed"`), with its
  refresh-token family and current access/refresh JTIs on the revocation list,
  so first-party and OIDC refresh tokens bound to those sessions stop working.
  The revocation-list writes are strict: when Redis cannot take them the call
  answers `503` and nothing is changed.
- Outstanding password-reset links, magic links and verification links are
  spent: they were mailed to the old address.
- **No email is sent**, to either address.
- One `audit_logs` row: `event_type` `user.update`, `resource_id` the person,
  `details` = `field: "email"`, `actor: "internal-api-key"`,
  `via: "internal.users.change_email"`, masked forms
  (`pe***@example.com`) and keyed hashes (`hmac-sha256:` under `SECRET_KEY`) of
  both addresses, `sessions_revoked`. The addresses themselves are never
  written to the trail or the logs.

**Response** `200`:
```json
{
  "id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "email": "persona.nueva@example.com",
  "email_verified": false,
  "changed": true,
  "sessions_revoked": 2
}
```

Idempotent: when the organization's person already has `new_email` (a retry
after success, or `current_email` equal to `new_email`) the answer is `200` with
`changed: false`, `sessions_revoked: 0`, no audit row and no revocation.

**Refusals.** Each writes one `internal_user_change_email.refused` log line
with a `reason` (and the organization and user ids, never an address):

| Status | `reason` | When |
|---|---|---|
| `404` | `not_found` / `not_a_member` | No such address, or its holder is not this organization's person (same body for both). |
| `403` | `platform_admin` | The person is a platform administrator (`is_admin`). |
| `403` | `service_account` | The identity is a technical account (`is_service_account`). |
| `403` | `member_of_other_organization` | The person also holds an active membership in another organization: the address is their sign-in there too. |
| `409` | `email_in_use` / `email_in_use_other_pool` | Another identity holds `new_email`, in the person's pool or in any other (an address in two pools makes magic link and password reset refuse it as ambiguous). Same body for both. |
| `409` | `ambiguous_current_email` | More than one of the organization's people holds `current_email`. |
| `409` | `user_id_mismatch` | `user_id` was sent and is not the person's id. |
| `503` | `revocation_unavailable` | Redis could not record the revocations; nothing changed, retry. |

The person signs in next with the new address (magic link, or password if they
have one). Telling them is the caller's job: Janua sends nothing.

---

## Internal API — Application Roles

Service-to-service surface for sibling MADFAM apps. Authenticated with the
`X-Internal-API-Key` header (**not** a user JWT), the same trust boundary as the
other `/api/v1/internal/*` endpoints. A missing header is `422`; a wrong key is
`401`.

An **application role** is authority *inside a product* — `hcm:hr`, `hcm:admin` —
granted to one person in one organization. It is resolved into the token's
`roles` claim as `"<app>:<role>"`. It is deliberately NOT an organization role
(`owner`/`admin`/`member`), which describes authority over the janua account and
rides under `madfam_org_roles`. See
`docs/architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md` §5.

`app` and `role` are **opaque to janua**: there is no enum of valid apps and no
vocabulary of role names, so a new role in a consuming product needs no janua
deploy. Janua validates shape only — no blank strings, no whitespace, and no `:`
inside a component (the claim is `f"{app}:{role}"`, so a separator inside one
could fabricate a role string the resource server matches).

> Requires migration `016_org_member_app_roles`. `promote` runs no migrations —
> it must be applied by hand first.

### Grant an Application Role

```http
POST /api/v1/internal/app-roles/grant
```

**Request Body:**
```json
{
  "organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "app": "hcm",
  "role": "hr"
}
```

**Response** — `201` when this call created the grant, `200` when a live one
already existed (idempotent; the original `granted_at` is preserved):
```json
{
  "id": "9f8e7d6c-5b4a-4392-8180-7f6e5d4c3b2a",
  "organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "app": "hcm",
  "role": "hr",
  "claim_value": "hcm:hr",
  "granted_at": "2026-09-03T12:00:00Z",
  "revoked_at": null,
  "changed": true
}
```

`404` when the user has no **active** membership in that organization — the same
filter the claims resolver applies, so a grant that could never feed a token is
surfaced rather than silently accepted.

### Revoke an Application Role

```http
POST /api/v1/internal/app-roles/revoke
```

Same request body as grant. Always `200` when the membership exists; `changed`
reports whether this call was the one that revoked it. Revoking a role that was
never granted is success with `changed: false`, not an error.

The row is **retired, never deleted** (`revoked_at` is stamped), so the grant
history stays auditable. A later re-grant creates a NEW row. The revocation
reaches a live session at its next token refresh.

### List Application Roles

```http
GET /api/v1/internal/app-roles/{organization_id}/{user_id}
```

**Response:**
```json
{
  "organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "claim_values": ["hcm:hr"],
  "grants": [
    {
      "id": "9f8e7d6c-5b4a-4392-8180-7f6e5d4c3b2a",
      "app": "hcm",
      "role": "hr",
      "claim_value": "hcm:hr",
      "granted_by": "internal-api-key",
      "granted_at": "2026-09-03T12:00:00Z",
      "revoked_at": null,
      "revoked_by": null
    }
  ]
}
```

`claim_values` is the resolved **live** set — exactly what this person's next
token carries under `roles` — so an operator can answer "why can they not see
HR?" without decoding a JWT. `grants` includes revoked rows, because who removed
an authority and when is the question the table exists to answer. Scoped to one
membership, so it never reports another organization's grants.

## Internal API — Primary Organization

Service-to-service, same `X-Internal-API-Key` trust boundary as the application
roles above. A **primary organization** is the one organization a person's
tokens speak for when they hold several **active** memberships and
`users.tenant_id` names none of them. Code:
`apps/api/app/routers/v1/internal_primary_organization.py`; claim rules:
[`CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md` §2](../architecture/CLAIMS_DE_ORGANIZACION_Y_SERVICE_PRINCIPALS.md).

> **Adding a second membership changes the person's tokens.** With one active
> membership, `org_id` (and `tenant_id`, `org_slug`, `madfam_org_roles`) and the
> application roles of that organization are emitted. The moment a second
> active membership exists and neither `tenant_id` nor a primary organization
> names one of them, the resolver refuses to guess: the next token carries
> `orgs` **and nothing else** — no `org_id`, no application role under `roles`
> — and nothing reports an error. A product that adds a membership through
> Janua (an invitation, `internal_users` provisioning, a consumer's own
> onboarding) **must** call `set` in the same flow, or the person loses every
> application role at their next sign-in or refresh. On 2026-11-18 and 19
> production had 18 people in that state (two organizations, no primary); each
> needed `set`. Check with the `GET` below: for a person with several
> memberships, `primary_organization_id: null` and `token_org_id: null` is the
> symptom.

| Route | Effect |
|---|---|
| `POST /api/v1/internal/primary-organization/set` | Body `{"organization_id", "user_id"}`, both required. `404` with the app-role routes' message when the user has no **active** membership there. Idempotent (`changed: false` and no audit entry when unchanged); replacing a value records the previous one on the audit trail |
| `POST /api/v1/internal/primary-organization/clear` | Body `{"user_id"}`. Sets the stored value to null (the row is kept). Works without a membership, so a pointer left by a removed membership can be cleared |
| `GET /api/v1/internal/primary-organization/{user_id}` | The stored value and what the next token resolves to |

Every route answers the same shape:

```json
{
  "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "primary_organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "active_membership": true,
  "token_org_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "token_app_roles": ["hcm:hr"],
  "changed": true
}
```

`token_org_id` and `token_app_roles` come from the same resolver every token
mint calls, so they show `tenant_id` taking precedence when it names an active
membership. A stored value whose membership is no longer active resolves to
nothing (fail closed). The choice reaches a live session at its next token
mint (sign-in or refresh). Needs migration `022_user_primary_organization`
(applied in production 2026-11-16).

For resource servers reading these tokens, see
[Integration Guide → People in several organizations](../guides/ECOSYSTEM_INTEGRATION.md#people-in-several-organizations-org_id-and-roles).

## Delegated Application-Role Administration

The internal surface above is the **operator** path. This one is the
**self-service** path: a signed-in person (a normal janua-audience bearer token,
the dashboard's — not a product-audience token and not the internal key)
administers ONE app's roles in ONE organization.

**The rule:** an **active** member of an organization who holds a **live
`<app>:admin`** grant in that organization may list, grant and revoke roles of
**that app only** (`<app>:<any role>`) for **active** members of **that same**
organization. Nothing else.

- **Nothing is implicit.** Organization roles (`owner`/`admin`/`member`) never
  confer app administration. An org owner without `<app>:admin` gets `403`.
- **Bootstrap.** The first `<app>:admin` of each app in each organization is
  still granted by an operator through `POST /api/v1/internal/app-roles/grant`.
- **No organization crossing.** The organization and the app come from the path.
  A caller who is not an active member of the organization, an unknown
  organization, and a target who is not an active member all answer the same
  `404` message, so the surface cannot be used to probe membership.
- **Self-change refused.** A caller may not grant or revoke their own
  `<app>:admin` (`403`); another admin of the app must.
- **No lockout.** A revoke that would leave the organization with zero live
  `<app>:admin` grants is refused with `409`.
- **Audit names the person.** `granted_by` / `revoked_by` store the caller's user
  id, and each change is written to the audit log with the caller as the actor.
- **When it takes effect.** A granted or revoked role reaches the member's token
  at their next token mint (sign-in or refresh), and only for a session whose
  primary organization is this one.
- Mutating routes are rate-limited per client (30/minute).

Errors use janua's standard error envelope (`{"error": {"code", "message"}}`).

### List My Application Roles in an Organization

```http
GET /api/v1/organizations/{org_id}/app-roles
Authorization: Bearer <access token>
```

The caller's own live roles in that organization. `administered_apps` lists the
apps whose roles the caller may manage.

```json
{
  "organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "claim_values": ["creator-census:admin"],
  "administered_apps": ["creator-census"]
}
```

### List an App's Grants

```http
GET /api/v1/organizations/{org_id}/app-roles/{app}
```

Requires `<app>:admin` in `org_id`. Returns the app's live grants on active
memberships, with each member's user id, email and name, the caller's own roles
for the app, and the organization's active members (the grant picker).

```json
{
  "organization_id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
  "app": "creator-census",
  "caller_user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "caller_roles": ["admin"],
  "grants": [
    {
      "id": "9f8e7d6c-5b4a-4392-8180-7f6e5d4c3b2a",
      "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
      "email": "owner@example.com",
      "name": "Product Owner",
      "role": "admin",
      "claim_value": "creator-census:admin",
      "granted_by": "internal-api-key",
      "granted_at": "2026-09-25T12:00:00Z"
    }
  ],
  "members": [
    {"user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d", "email": "owner@example.com", "name": "Product Owner"}
  ]
}
```

### Grant a Role of the App

```http
POST /api/v1/organizations/{org_id}/app-roles/{app}/grant
```

Name the member by exactly one of `user_id` or `email`. An `email` is resolved
only among the organization's **active** members, never globally.

```json
{ "email": "colleague@example.com", "role": "viewer" }
```

Same response as the internal grant: `201` when this call created the grant,
`200` when a live one already existed (returned untouched). `404` when the target
is not an active member; `409` when more than one active member has that email
(use `user_id`).

### Revoke a Role of the App

```http
POST /api/v1/organizations/{org_id}/app-roles/{app}/revoke
```

```json
{ "user_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d", "role": "viewer" }
```

Always `200` for an active target; `changed` reports whether this call stamped
`revoked_at`. The row is retired, never deleted, and a later re-grant is a new
row. `409` when it would remove the organization's last `<app>:admin`.

### Dashboard

The dashboard page for one app is
`https://app.janua.dev/organizations/{org_id}/app-roles/{app}`. Products link
to it for their access administration (for example Creator Census's
`CENSUS_ACCESS_ADMIN_URL`). The organization page links to it for each app the
caller administers.

### Converge staff bootstrap

The optional operator route at `/api/v1/admin/converge/staff-bootstrap`
uses the same human platform-admin identity as the other Janua admin APIs.
It accepts one reviewed tenant and recipient through the server's
`CONVERGE_STAFF_BOOTSTRAP_BINDING` setting, a JSON object with
`organization_id` and `user_id` UUIDs. It is unavailable without that setting.

`GET` reads the exact selected binding and its current `converge:staff`
grant, including the recorded actor when a grant exists. `POST` confirms the
same two UUIDs and grants the fixed role. It accepts no application or role
fields. A new grant returns `201`, and a retry against the current grant
returns `200` with `changed: false`. The recipient must have an active,
verified human account and current membership in the selected organization.

After readback, clear the optional setting. The member's next access token must
resolve the same organization for the grant to appear in its claims.

---

## Status Codes

| Status | Description |
|--------|-------------|
| 200 | Success |
| 201 | Created |
| 204 | No Content |
| 400 | Bad Request |
| 401 | Unauthorized |
| 403 | Forbidden |
| 404 | Not Found |
| 429 | Rate Limited |
| 500 | Server Error |
| 503 | Service Unavailable |

## Support

- **Documentation**: https://docs.janua.dev
- **Status Page**: https://status.janua.dev
- **Support Email**: support@janua.dev
- **GitHub Issues**: https://github.com/madfam-org/janua/issues