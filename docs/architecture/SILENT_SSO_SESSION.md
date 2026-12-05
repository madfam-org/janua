# Silent SSO: where the browser session comes from

**Status**: B1, B2, B6, B8, R1, J9, J6 and the account-switching layers L1–L3 landed
in Janua (B8 is live in production by hotfix image since 2026-11-18; see "B8 in
production"); B3/B4 are operator steps; B5 lives in nauta and B7 in the client portal. **R1 chose option 3 of the security note
below** — a separate HttpOnly estate cookie, `janua_sso`; see "R1 — the
`janua_sso` estate cookie". **J9 makes that cookie outrank a stale
`janua_access_token` at `/authorize`**; see "J9 — the estate session outranks a
stale hosted-login cookie", which is the section to read first if silent SSO ever
authenticates the wrong person again. **J6 reaches the hosts that cookie can
never be relayed to** — the client's own domain — by moving where
the emailed link lands; see "J6 — the hosted hop".
**Related**: `ADR-001_AUTH_FLOW.md`, ADR `2026-05-04-selva-unified-sso` (Phase 1
= `prompt=none`, delivered earlier), `docs/guides/SSO_INTEGRATION_GUIDE.md`.

## The problem this closes

Janua has implemented OIDC `prompt=none` at `/authorize` since Phase 1 of the
unified-SSO ADR. It resolves the person from the `janua_access_token` cookie.

That cookie had exactly two writers, both on the hosted password form
(`login_form` and `login_form_mfa` in `apps/api/app/routers/v1/auth.py`, via
`_set_session_cookies`). But the products that actually needed silent SSO — a
vCTO client's portal and its nauta ERP portal (on the client's own domain
today; on `madfam.io` subdomains when this was written, now
301 aliases) — sign people in by **magic link**, and their users have no password at all. So no
browser ever held the cookie `/authorize` reads, and `prompt=none` could only
ever answer `login_required`.

Nothing logged an error. The silent path simply never succeeded.

## Order of operations

Each step is useless without the ones before it. This is the order things must
land, not a menu.

| Step | What | Where | State |
|---|---|---|---|
| **B1** | Both magic-link paths set the issuer session cookies | Janua `routers/v1/auth.py` | landed |
| **B2** | `/authorize` accepts every audience Janua mints | Janua `routers/v1/oauth_provider.py` | landed |
| **B6** | First-party clients are pre-consented | Janua `routers/v1/oauth_provider.py` | landed |
| **B8** | Marked public first-party clients: silent sign-in and consent skip under strict request conditions | Janua `routers/v1/oauth_provider.py` | landed (janua#833); live in production by hotfix image since 2026-11-18 20:37Z; one public client marked |
| **B3** | `COOKIE_DOMAIN=.madfam.io` so the cookie is readable estate-wide | `k8s/base/deployments/janua-api.yaml` | landed |
| **B4** | `madfam:silent_auth` on the client portal's and nauta's (confidential) OIDC clients | operator (admin API / data) | landed (client rows; not verifiable from this repo) |
| **B5** | nauta sends `prompt=none` and falls back to interactive login | nauta `sso-launch.ts`, `auth.ts` | landed |
| **B7** | The client portal links to its ERP portal (optionally sends `prompt`) | client portal | landed |
| **R1** | `janua_sso`: an HttpOnly estate cookie the SDK can relay to the browser | Janua `auth/sso_cookie.py`, `routers/v1/auth.py`, `routers/v1/oauth_provider.py` | landed |
| **R1s** | `@madfam/janua-next` relays `janua_sso` (and its deletion) | madfam-js `@madfam/janua-next@0.2.0` | landed |
| **R1n** | nauta adds the same relay | nauta | landed |
| **J9** | `janua_sso` outranks `janua_access_token` at `/authorize` | Janua `routers/v1/oauth_provider.py` | landed |
| **J6** | Magic links land on Janua first for hosts outside `COOKIE_DOMAIN`; the callback GET stops spending the token | Janua `auth/hosted_hop.py`, `services/email_service.py`, `routers/v1/auth.py` | landed |
| **L1** | POST form of the OIDC RP-initiated logout (`end_session`) endpoint | Janua `routers/v1/oauth_provider.py` | landed |
| **L2** | `/authorize` honors `prompt=login` and `prompt=select_account`, not only `prompt=none` | Janua `routers/v1/oauth_provider.py` | landed |
| **L3** | Multi-account estate sessions — `janua_sessions` companion cookie, hold-many-front-one | Janua `auth/sessions_cookie.py`, `auth/sso_cookie.py`, `routers/v1/auth.py`, `routers/v1/oauth_provider.py` | landed |
| **L3t** | Per-tab session focus — `X-Janua-Session` header honored at `/authorize` (two-tab focus) | Janua `auth/sessions_cookie.py`, `routers/v1/auth.py`, `routers/v1/oauth_provider.py` | landed |

**B2 is a silent prerequisite of B1.** A magic-link session carries the audience
of the product the link forwards to (`_session_audience_for_redirect`) —
the client portal's audience, `nauta-portal` — not the platform `JWT_AUDIENCE`. Before B2,
`/authorize` validated against the platform audience only, so the cookie B1
writes would have been rejected with nothing visibly wrong in the happy path.

### B1 — who writes the cookie

- `GET /api/v1/auth/magic-link/callback`: the browser is on the issuer for this
  hop, which is the one moment Janua can set its own cookie on a magic-link
  login. The redirect still goes to `<destination>?token=<access_token>`; the
  contract products read is unchanged.
- `POST /api/v1/auth/magic-link/verify`: the `SignInResponse` body is unchanged
  — `@madfam/janua-next` and nauta's integration package depend on it — with the
  cookies added on the injected `Response`. When a **server** calls this (which
  is how both products call it today), Node keeps the `Set-Cookie` and drops it;
  the cookie only matters when a browser posts here directly.

An MFA interrupt mints no session and therefore sets no cookie. A destination
the allowlist rejects at redemption returns the HTML page with no cookie.

### B2 — audience tolerance

`get_user_from_cookie_or_header` now verifies through
`_verify_own_access_token`, which retries once with audience verification off
and still requires a usable `aud` claim. Signature, issuer, expiry and token
type stay enforced on both passes. This is the tolerance
`AuthService.verify_token` already had; Janua is the **issuer** reading a token
it minted itself, and audience restriction is a rule for *resource servers*
deciding which tokens to accept.

`JWTManager.verify_token` gained an additive `verify_audience` flag, default
`True`, so every other caller keeps strict validation.

### B6 — pre-consent

Consent exists so a person can refuse a **third party** access to their account.
It communicates nothing when the client is MADFAM itself, and on the silent path
it cannot even be asked: `prompt=none` renders no screen, so a missing consent
row became `consent_required` for a client nobody would have refused.

The predicate is `_is_silent_auth_allowed` itself, not a looser copy — exactly
the clients trusted to authenticate silently are treated as pre-consented, so
widening one can never quietly widen the other. Third-party clients still see
the consent screen.

Consequence: for confidential clients `consent_required` is unreachable on the
silent path by construction. The branch is kept as defense in depth in case the
two predicates ever diverge. A marked **public** client (B8) can reach it.

### B8 — marked public first-party clients (2026-11-18)

B6 trusts **confidential** clients only. A first-party browser app that is a
public client (PKCE, no secret) therefore always cost the person a click and a
first-time consent screen, even with a valid Janua session. Owner decision
2026-11-18: a public client may use `prompt=none` and skip the consent screen
when an operator marked it, and for nothing else.

**The marker** is the existing one: `madfam:silent_auth` in the client's
`allowed_scopes`. On a public client only the marker counts; the
`selva-office*` / `madfam-*` name prefixes never make a public client
first-party. The marker is a reserved value
(`core/reserved_oauth_boundaries.py`), so:

- only a platform admin can put it on a client (`POST`/`PATCH
  /api/v1/oauth/clients`), or an operator holding the internal API key
  (`POST /api/v1/oauth/clients/register`, the internal scope-grant route);
- an organization admin or any other account gets `403` on registration and on
  edit, and the self-service unbound-client path is refused the same way;
- Janua has no RFC 7591 dynamic registration endpoint, and a Client ID Metadata
  Document is never read for it: CIMD clients take the protected-resource path,
  which asks for consent on every request whatever the document says.

On a public client the marker is honoured only when the row was **registered by
a platform admin** (`created_by` is an admin,
`oauth_client_authority.client_registered_by_platform_admin`), the same trust
rule service boundaries apply to reserved values, so a row written by someone
else before the registry reserved the marker carries no new authority.

**The conditions.** A marked public client's request skips sign-in interaction
(`prompt=none`) and the consent screen only when all of these hold
(`oauth_provider._public_first_party_refusal` and the consent step of
`authorize_get`):

| Condition | When it fails |
|---|---|
| PKCE S256, stated explicitly (`code_challenge_method=S256`), with a 43-character base64url challenge | `interaction_required` (`pkce_s256_required`). A missing challenge or `plain` is refused with `400` and no redirect, as for every public client. |
| `redirect_uri` is **exactly** one of the registered strings: no extra query, no trailing-slash difference, no loopback-port leniency | `interaction_required` (`redirect_uri_not_exact`). A URI that is not registered at all is `400` with no redirect, as before. |
| Every requested scope is registered for the client (nothing narrowed away) | `consent_required` (`scope_not_registered`) |
| A reserved scope in the request (a product role scope such as `tulana:viewer`, `madfam:silent_auth` itself, any registry value) is one this person already granted to this client on the consent screen | `consent_required` |
| The row was registered by a platform admin | `interaction_required` |
| A valid Janua session | `login_required` |
| Invite-only, email verification and MFA (`user_requires_mfa` with the client's organization), exactly as for every other client | `access_denied` / `login_required` |

Errors go back by redirect to the request's `redirect_uri` only after it passed
the registered-URI check, never anywhere else. On the interactive path the same
conditions decide whether the consent screen is shown; when one fails the
person sees the ordinary consent screen. Unmarked public clients and every
confidential client behave exactly as before.

**Threat model.** A public client's `client_id` is not a secret: anyone can
build an authorize URL with it and send a signed-in person there, now without a
click or a consent screen to warn her. Two controls bound what that buys.
The exact redirect match means the code is delivered only to a URI the platform
admin registered, byte for byte: the real app's own page, never a look-alike
query, path or port the attacker controls, so an attacker who starts the flow
with a verifier of their own never sees the code it was issued for. PKCE S256
means a code issued to the real app's own flow can be redeemed only with that
flow's verifier, which never leaves the app, so a code seen in transit (a log,
a referrer, a browser history entry) is worthless. What the attacker can do is
make the person's browser land on the real app signed in as herself, which a
link to the app's sign-in button already does; the app treats an unexpected
`state` as it does today. Scopes are bounded by the client's registration, and
reserved ones still need the person's own consent once, so the marker never
grants authority the client was not already given. The residual risk is a
registered redirect page that leaks the code to a third party (an open redirect
or script injection on that page) together with an attacker-started flow: mark
only clients whose redirect pages the operator trusts.

**How an operator marks a client.** As a platform admin, add
`madfam:silent_auth` to the client's `allowed_scopes` (`PATCH
/api/v1/oauth/clients/{id}` with the whole list, or the internal-key
scope-grant route, which adds one scope and keeps the rest). Before doing so,
check that the client is public on purpose, that its `redirect_uris` are exact
HTTPS URLs on the app's own host, and that `created_by` is a platform admin
(re-register the client as one if not). Remove every redirect URI that is not
an HTTPS page on the app's own host (a `localhost` development callback, an
admin host the app does not serve) **before** adding the marker: from the
moment the marker is on the row, every registered string is a place a silent
code can be delivered to. The app must send `code_challenge_method=S256` and
the exact registered `redirect_uri`. Unmark by removing the scope
(`POST /api/v1/internal/oauth-clients/{client_id}/scopes/revoke`, or `PATCH`
without it). The change that introduced B8 marked no client.

### B8 in production (2026-11-18)

- **Shipped by hotfix image**, because normal promotion is held: janua#833
  merged as `878e8428`, built by janua#834
  ([`deployment/hotfix/janua-api-public-silent-auth`](../../deployment/hotfix/janua-api-public-silent-auth/README.md)),
  pinned by janua#835 (`janua-api@sha256:44c4310d…`). Live since
  **2026-11-18 20:37Z**. What else production runs is listed in
  [`deployment/hotfix/README.md`](../../deployment/hotfix/README.md).
- **One public client is marked**: Dhanam's browser client (the web app's
  PKCE client, no secret). It requests `openid profile email`,
  sends `code_challenge_method=S256` and the exact registered callback. Its
  declaration in enclii's registry is enclii#977 (draft, owner merges).
- **The operator steps actually used, in this order:**
  1. Removed the client's `localhost` development callback. **Gap: Janua has no
     route that edits only a client's `redirect_uris`.** `PATCH
     /api/v1/oauth/clients/{id}` needs a platform-admin *human* session and
     takes whole lists, and the internal-key `POST /api/v1/oauth/clients/register`
     converges a row by its exact `name` and replaces `allowed_scopes`,
     `grant_types`, `audience` and the rest wholesale. Neither fitted an
     operator removing one URI, so the URI was removed with a **direct row
     update** on `oauth_clients`, outside any audited route (no Janua audit
     event records it). Until a narrow internal route exists (the shape of
     `internal_oauth_client_scopes.py`: additive/subtractive, one value,
     idempotent, audited), a redirect-URI removal on a marked client is a
     database change the operator must record elsewhere.
  2. Granted `madfam:silent_auth` with the internal scope route,
     `POST /api/v1/internal/oauth-clients/{client_id}/scopes` (additive; keeps
     the other scopes; audited). The marker is honoured only because the row
     was registered by a platform admin; the silent pass below confirms it (on
     any other row the marker answers `interaction_required`).
- **Verified after rollout**: a `prompt=none` request for that client with no
  Janua session answers `login_required` by redirect to the registered
  callback (nowhere else); a signed-in person passes silently (observed in a
  browser).
- **Known drift, not resolved here**: the live row's name and two declared
  values (an admin callback and `offline_access`) differ from the enclii
  registry; enclii#977 records it. A provision run for that platform must not
  happen without review.

## Security note: the cookie is readable by JavaScript

`janua_access_token` is set with `httponly=False` on purpose — the browser SDK
reads it to make API calls. `janua_refresh_token` is HttpOnly.

B1 does not change that, and **does not change `COOKIE_DOMAIN`**, which defaults
to `None` (`apps/api/app/config.py`): the cookie is scoped to the issuer host
only. That default is deliberate here.

**B3 must be ratified before it is deployed.** Setting `COOKIE_DOMAIN=.madfam.io`
extends a JS-readable bearer token to every host in the estate; an XSS anywhere
under `madfam.io` would then be able to read a live Janua access token. Options
worth weighing before flipping it:

1. Set `COOKIE_DOMAIN=.madfam.io` as is, accepting the widened blast radius.
2. Mark the wide-domain access cookie HttpOnly and let the browser SDK obtain
   tokens another way (this would break SDK consumers that read the cookie
   directly, so it needs its own migration).
3. Issue a **separate** HttpOnly SSO cookie for the wide domain and leave
   `janua_access_token` host-scoped as it is today. `/authorize` would read the
   SSO cookie; the SDK keeps reading the host-scoped one. This keeps the
   JS-readable token narrow and is the option this note recommends — but it is a
   design decision, not a mechanical change, and it was deliberately not made
   unilaterally.

**Option 3 was ratified and is what shipped** — the cookie is `janua_sso`; see
"R1 — the `janua_sso` estate cookie" below. `janua_access_token` is unchanged.

Silent SSO does **not** work across hosts until one of these is chosen. B1/B2/B6
make the mechanism correct; B3 is what makes it reach.

## R1 — the `janua_sso` estate cookie

### What B1 could not reach

B1 made all four session-establishing paths call `_set_session_cookies`. That is
correct, and it is not enough. The client portal and the nauta ERP portal exchange the
magic link **server-to-server**: their Next process calls
`POST /api/v1/auth/magic-link/verify` and reads the JSON. Node keeps the
`Set-Cookie` headers on that fetch response and drops them. Nothing ever reaches
a browser, so a person signed into the client portal was still asked for a second email at
the ERP portal.

`@madfam/janua-next@0.2.0` closes the gap by relaying, **byte for byte**, any
`Set-Cookie` line whose cookie is named exactly `janua_sso` and whose `Domain`
covers the app's public host, appending it to the 303 it returns to the browser
after the verify exchange. It relays the `Max-Age=0` deletion from
`POST /api/v1/auth/logout` the same way. nauta adds the same relay (R1n). R1 is
the Janua half: minting what the relay carries.

> **Hop landing was added in `@madfam/janua-next@0.3.0`.** 0.2.0 is where the
> relay above landed and is still the correct attribution for it. 0.3.0 adds the
> **hop landing** J6 requires: a POST that accepts an `?token=<access_token>`
> forwarded by janua's interstitial, rather than only the one-time magic-link
> token 0.2.0 expects. This is not cosmetic — a product still on 0.2.0 answers
> a hop-forwarded link with "El enlace ya no es válido", which is exactly what
> the client portal's brand host did on 2026-09-07 at 03:07 CDMX before its hop
> landing shipped. A brand host needs the hop-landing capability and a route to land it on.

### Why a separate cookie (option 3, ratified)

The security note above listed three ways to make silent SSO reach across hosts
and recommended the third. R1 implements it. `janua_access_token` stays exactly
as it is — host-scoped by default, JS-readable because the browser SDK reads it
— and the estate-wide cookie is a new, HttpOnly one that no script can read and
that is useless as a bearer credential. Widening the access cookie (option 1)
would have put a live bearer token within reach of an XSS on any host under
`madfam.io`; option 2 would have broken every SDK consumer that reads the cookie.

### The cookie

```
janua_sso=<signed reference>; Path=/; Domain=.madfam.io; HttpOnly; Secure; SameSite=Lax; Max-Age=604800
```

- **HttpOnly** — it is readable on every host in the estate, so no script
  anywhere in the estate may read it.
- **Secure**, **SameSite=Lax** — Lax because every silent hop arrives as a
  top-level GET navigation to `/authorize`, which Lax sends.
- **`Domain`** is `settings.COOKIE_DOMAIN` when set, host-only otherwise. **The
  relay refuses a host-only cookie**, so estate SSO requires
  `COOKIE_DOMAIN=.madfam.io` (B3 — already set in prod). Without it Janua still
  emits the cookie and it still works on the issuer host; it just does not
  travel, and the estate silently keeps two sessions.
- **`Max-Age`** is the refresh-session lifetime
  (`JWT_REFRESH_TOKEN_EXPIRE_DAYS`), because the row it references expires then.

### Value, and why it is revocable without a migration

The value is a signed JWT carrying `sub` and `sid` — the id of the `sessions`
row `AuthService.create_session` already writes — with `type: "sso_session"`.

That type is the security boundary. Every bearer path in Janua verifies
`token_type="access"` (`get_current_user`, and `_verify_own_access_token` on the
`/authorize` seam), so the cookie's value presented as `Authorization: Bearer …`
fails verification everywhere. It is a **session reference**, not a credential.

Resolution re-reads the `sessions` row on **every** use and refuses it when the
row is revoked (`revoked = True`), deactivated (`is_active = False`), past
`expires_at`, or owned by a non-active user. Since 2026-10 the sign-out,
session and password paths go through `AuthService.revoke_sessions`, which sets
both flags (and revokes the row's refresh-token family); the bulk admin
revocations set `revoked = True` directly, which this check refuses all the
same. That is what makes the cookie revocable — and
it means every revocation path Janua has revokes this cookie too, for free.
That includes the ones that are not "logout": the concurrent-session-limit
eviction in `AuthService.create_session`, password change and reset,
`DELETE /sessions*` and refresh-token reuse detection, so a session pushed out
by any of them stops authenticating its cookie as well. What each path revokes
is tabled in
[runbooks/oauth-shared-state-redis.md → Revocation that revokes](../runbooks/oauth-shared-state-redis.md#revocation-that-revokes-2026-10). **No new table, no new
column, no alembic revision**, which matters while production is frozen behind
the migration-drift guard.

Refresh rotation mutates `refresh_token_jti` on that same row and leaves
`session.id` alone, so a rotation does not invalidate the cookie and nothing has
to be re-issued on the `/authorize` response.

### Where it is accepted — and where it is not

`janua_sso` is read in exactly one function,
`get_user_from_cookie_or_header` (`routers/v1/oauth_provider.py`), whose only
callers are `GET /authorize` and its consent continuation `POST /consent`. It is
**not** accepted at `/api/v1/auth/me` or any other API — those use
`get_current_user`, which never reads it, and the token-type gate would refuse it
anyway. A unit test pins both the reader count and the caller set, so widening
the acceptance scope has to be a deliberate edit rather than a side effect.

`POST /consent` accepts it for the same reason — it is the screen the interactive
`/authorize` renders — and adding a cookie there widens nothing: that endpoint
already requires a CSRF token bound to the person's own id **and** a server-side
`auth_request_id` held in Redis, and `SameSite=Lax` means the cookie is not sent
on a cross-site POST at all. Three independent reasons a `janua_sso` cookie alone
cannot forge a consent grant.

Within `/authorize` the cookie authenticates the person for **both** `prompt=none`
and the default interactive flow — a valid estate session skipping the login page
is what SSO means. It resolves *who* the person is and never *whether they may
proceed*: email verification, MFA and third-party consent are enforced exactly as
before. (`prompt=login` and `prompt=select_account` deliberately override the
reuse and send the browser back through the login form or an account chooser — see
"Account switching (L1–L3)".)

## J9 — the estate session outranks a stale hosted-login cookie

### The failure (production, 2026-09-07)

A person signed into the client portal by magic link. The portal's verify exchange is
server-to-server, so the only browser-visible trace of that login was the relayed
`janua_sso` on `.madfam.io`. The ERP then ran its silent hop
(`/oauth/authorize?…&prompt=none`) and Janua issued a code for **a different
person**: the same browser still held a `janua_access_token` from an unrelated
hosted login on `auth.madfam.io` — an operator's `enclii login` 43 minutes
earlier — and resolution read that cookie **before** `janua_sso`. nauta logged
`portal.silent_sso not_a_member` twice. Membership data was correct; the identity
was not.

This defeats R1 outright. Any prior hosted login on `auth.madfam.io` in the same
browser silently changed who the ERP saw, with nothing wrong anywhere in the
happy path.

### Why precedence is the fix, and not cookie hygiene

The obvious-looking repairs do not close it:

- **The client portal cannot clear the stale cookie.** `janua_access_token` is scoped to
  the issuer host; a subdomain app cannot delete a cookie on `auth.madfam.io`.
- **Re-setting `janua_access_token` whenever `janua_sso` is set does not help
  either.** The login that establishes the estate session is a server-to-server
  verify call, and the SDK relays only the cookie *named* `janua_sso` — a hosted
  cookie minted on that response is dropped by Node like every other header, so
  it never reaches the browser to overwrite anything.
- **`/signout` does not clear it.** Only the OIDC `end_session` endpoint clears
  `janua_access_token`; a person who signs out through the SDK's logout route
  keeps it.

Ordering at the one seam that reads both cookies is the only fix that does not
depend on a cookie one origin cannot reach.

### The rule

`get_user_from_cookie_or_header` (`routers/v1/oauth_provider.py`), whose only
callers are `GET /authorize` and `POST /consent`, resolves in this order:

1. **`Authorization: Bearer`** — unchanged, still first. An API client attaching
   a token is naming the identity it means to act as, explicitly, per request;
   nothing ambient can be staler than that.
2. **`janua_sso`** — the estate session. Preferred because it is by construction
   the most recent estate login (the only way it reaches a browser is a relay
   from a login that just happened) and because it is the only one of the three
   whose validity is re-read from `sessions` on every use, hence revocable — a
   `janua_access_token` stays valid until its own `exp` no matter what happens to
   its session.
3. **`janua_access_token`** — the hosted-login session, used when no valid estate
   session exists. The hosted password form is unaffected.

**Both valid, different people → the newer session wins.** The estate row's
`created_at` comes back with resolution; the hosted cookie's row is looked up by
`sessions.access_token_jti == jti`. That column is rotated by
`AuthService.refresh_tokens`, so the row may legitimately not be found — an
undatable hosted session cannot be shown to be newer, so the estate session keeps
precedence, as it does on an exact tie. The disagreement is logged at `info` with
both user ids **redacted to an 8-character prefix** and both session start times,
so an operator can see it happened without full ids entering a log line. Same
user in both cookies: no contest, nothing logged.

Recency is read from `created_at`, falling back to `last_activity` only when a
row carries no `created_at` — deliberately not the other way round, since a
background token refresh on an old session must not be able to make it look newer
than a login that just happened.

### What J9 does not change

Every security property of R1 stands. `janua_sso` is still resolved in exactly
one function with exactly two callers; the `sso_session` token type still makes
its value useless as a bearer credential everywhere; a forged cookie still cannot
revoke someone else's session, because the signature is verified before anything
is revoked; and precedence is still only about *who* the person is — email
verification, MFA and third-party consent are enforced downstream exactly as
before, which is why a revoked estate session falls back to the hosted cookie
rather than short-circuiting the request.

**No migration.** J9 adds no table, no column and no alembic revision; it reads
`sessions.created_at`, which has always been there.

### Logout

Browser sign-out uses the estate cookie to identify the session to revoke.
The sign-out routes verify the estate cookie's signature before attempting
revocation. Successful row revocation invalidates copies of the cookie. The
deletion uses the cookie's original `Domain` and `Path`.

The OIDC `end_session_endpoint` is `/logout` and accepts both `GET` and form
`POST` (L1). Both forms look up an active client and validate
`post_logout_redirect_uri` against its registered OAuth callbacks. The return
may match a registered callback's scheme, authority and path under the shared
redirect validator, or be `/` on the same scheme, host and port as a
registered callback. For example, a callback at
`https://erp.example.test/auth/callback` permits a return to
`https://erp.example.test/`. An unregistered origin or an unregistered
non-root path gets a 400. A supplied `state` is passed through on the redirect.

Use the ERP's registered origin root to let the ERP finish its own sign-out
and show its login page. Janua attempts to revoke the session referenced by
the verified estate cookie before clearing its browser cookies and
redirecting. The wider browser-held account set has a separate sign-out-all
operation. [Logout implementation](../../apps/api/app/routers/v1/oauth_provider_userinfo.py)
· [Return URI validator](../../apps/api/app/core/url_security.py).

### Restarting an expired hosted request

[#881](https://github.com/madfam-org/janua/pull/881) retains the selected
callback long enough to restart an expired hosted OAuth request. The
restart rechecks that callback against the active client registration and
offers its origin so the application can start a fresh authorization
request with new state and PKCE. A legacy request without retained
context can use the registered client origin when it is unambiguous.
Ambiguous or invalid context leaves the generic restart page. See the
[hosted sign-in release status](../enterprise/white-label-branding.md#release-and-activation-status)
before relying on this behavior in production.

### Which paths emit it, and which deliberately do not

The cookie is emitted from `_set_session_cookies`, so all four paths that
establish a **browser** session get it: `login_form`, `login_form_mfa`,
`magic_link_callback` and `verify_magic_link` (`routers/v1/auth.py`). The other
session-minting paths were reviewed and deliberately excluded:

| Path | Why not |
|---|---|
| `POST /auth/signin` (`app/auth/router.py`) | JSON API returning `TokenResponse`. Its cookies are the legacy `access_token` / `refresh_token` names, which `/authorize` does not read — it establishes no `/authorize`-visible session today, with or without R1. |
| `POST /mfa/challenge/verify` (`routers/v1/mfa.py`) | JSON API returning tokens in the body; sets **no** cookies at all, not even `janua_access_token`. Nothing to be estate-wide about. |
| Social OAuth callback (`routers/v1/oauth.py`) | Mints its session through `AuthService.create_session` (since 2026-09-06; it used to call a method that did not exist, so every social login ended in a 500). It does not emit `janua_sso` yet; when social login becomes a browser-session door it should emit it (and the `janua_*` cookie pair) too. |

Each of these becomes a one-line change (`user=` / `session=` on the helper, or
`set_sso_cookie`) if it later becomes a real browser-session door.

### A failed exchange sets nothing

An invalid or expired magic link, a wrong password, an MFA interrupt, or a
destination the allowlist rejects at redemption all emit no `janua_sso` — there
is no session, so there is nothing to reference.

## Account switching (L1–L3)

The estate cookie above lets a browser silently re-front **one** account. L1–L3
build account switching on top of it — honoring the two other OIDC `prompt`
values, and remembering more than one live session per browser — **without
weakening the security boundary R1/J9 established**: every browser-wide cookie
still carries only session-id references, never a bearer, and every reference is
re-read from its `sessions` row on every use.

**Ecosystem directive.** Every MADFAM platform inherits this switching model
through Janua's honored `prompt` values — an RP asks, Janua enforces —
**except one vCTO client's portal**, which stays single-account by design.

### L2 — which `prompt` values `/authorize` honors

`prompt` is a space-delimited **set** (OIDC), lower-cased and split before use.
Previously only `none` changed behaviour; `/authorize` now honors three values:

| `prompt` value | Behaviour at `/authorize` |
|---|---|
| `none` | Silent auth. A valid estate/hosted session issues a code immediately; no session ⇒ redirect with `error=login_required`. First-party clients only. Never renders a screen. |
| `login` | Force re-authentication. Even with a valid session cookie, the browser is sent to the login form — **no code is auto-issued off the cookie**. MFA and consent are re-proven at the form. |
| `select_account` | Render a chooser over the accounts this browser holds (`janua_sessions`); with no held session that still lives, it degrades to `login` (the spec-permitted fallback). |
| *(absent)* | Default interactive path: reuse a valid session, otherwise show the login form. |

`none` is mutually exclusive with `login`/`select_account` per OIDC. If a client
illegally combines them the **interactive force wins** (`silent_auth` is cleared),
so an illegal `none login` lands on the login form rather than either auto-issuing
a code or short-circuiting to `login_required`. MFA and consent gates are
preserved under every value.

### L3 — multi-account estate sessions (`janua_sessions`)

`janua_sso` points at exactly **one** fronted session. `janua_sessions` is the
companion cookie that remembers the *others* a browser has signed into, so a
second sign-in adds an account rather than evicting the first.

- **Value.** A signed JWT with `type: "sso_session_set"` — a type distinct from
  `janua_sso`'s `"sso_session"` and from every bearer's `"access"`, so it can be
  presented in no other cookie's place and as no bearer. Its one extra claim is
  `sids`: a capped (`MAX_HELD_SESSIONS = 10`), de-duplicated JSON list of the
  same `sessions.id`s `janua_sso` references. **It carries no credential** — a
  `sid` is a pointer a live row check must confirm on every use, exactly as
  `janua_sso`'s.
- **Attributes.** Set with the same `HttpOnly`, `Secure`, `SameSite=Lax`,
  `Path=/`, estate `Domain` and refresh lifetime as `janua_sso`, so the two
  cookies are set, sent and expire together.
- **Add** (on login): the new `sid` is appended most-recent-last (moved to the
  end if already present), and `janua_sso` is re-pointed at it.
- **Switch** (`POST /api/v1/auth/switch-session`): re-point `janua_sso` at
  another `sid` the held-set already vouches for **and** whose row is live — no
  re-authentication, because that session is already proven. An unheld or dead
  `sid` is rejected.
- **Switch from the chooser** (`POST /api/v1/auth/switch-session/form`): the
  form-encoded twin that the `prompt=select_account` chooser posts to. The JSON
  route answers a plain HTML form with 422. It applies the same two guards and
  also requires `Origin` (or `Referer`) to name Janua itself, because it is a
  cookie-authenticated form post and same-site is wider than same-origin. On
  success it 302s back into the original `/authorize` request without `prompt`,
  so the flow resumes for the chosen account. Refusals answer a short HTML page.
- **Chooser lists each person once.** Every login appends a `sid`, so one person
  can hold several live sessions. The chooser shows that person's newest live
  session only. The held set keeps the older `sid`s, because `sign-out-all`
  revokes every row named there.
- **Sign out one** (`sign-out-one`): remove that `sid` from the held-set,
  revoke its `sessions` row (its refresh-token family stops refreshing), and
  re-front another held account; an unheld `sid` is rejected.
- **Sign out all** (`sign-out-all`): revoke every `sessions` row named in the
  held set (and the fronted one), then clear both `janua_sso` and
  `janua_sessions`. It signs **this browser** out; the person's sessions on
  other devices are not touched (`DELETE /api/v1/sessions` does that).
- **Redis is not involved** in switching: the held set is a cookie and the
  checks read `sessions` rows. The consent screen that may follow the switch
  does keep its state in Redis, and answers `503` + `Retry-After` while Redis
  is unavailable (see
  [runbooks/oauth-shared-state-redis.md](../runbooks/oauth-shared-state-redis.md)).

### L3t — per-tab session focus (`X-Janua-Session`)

Cookies are per-browser; a person who wants two tabs on two accounts at once
needs per-tab state. A tab stores its chosen `sid` in `sessionStorage` and sends
it on its API calls in the **`X-Janua-Session`** header.

It is honored at exactly one place — `get_user_from_cookie_or_header`, the sole
reader of `janua_sso` — and ranks just **above** the `janua_sso` cookie it
overrides and **below** an explicit `Authorization: Bearer`. It **cannot
escalate**, by construction:

- It is honored **only** when its `sid` is BOTH in this browser's signed
  `janua_sessions` held-set AND a live `sessions` row of an active user — the
  same two-part check `switch-session` uses. An unheld or dead `sid` is
  **ignored** (resolution falls through to `janua_sso`), never an error.
- It carries **no secret and mints no token** — a `sid` is the same opaque
  reference the cookies carry; it decides *who*, never *whether they may
  proceed* (email-verified, MFA, consent are unchanged).
- A custom request header is not attachable by a cross-site form or top-level
  navigation, so honoring it is a **CSRF gain** over the ambient cookie it
  overrides — the worst it can do in one tab is front an account the browser
  already holds and could already front browser-wide via `switch-session`.

The two-tab focus design is ratified; this section documents it, it does not
reopen it.

**No migration.** L1–L3 add no table, no column and no alembic revision —
`janua_sessions` is a cookie, and `sids` reference the existing `sessions` rows.

## Operator steps

- **B3**: set `COOKIE_DOMAIN` in Janua's environment — after ratifying the above.
- **B4**: add `madfam:silent_auth` to `allowed_scopes` on the client portal's and
  nauta's OIDC clients. Their names do not match the
  `selva-office*` / `madfam-*` prefixes, so the scope is the only way they
  qualify — for `prompt=none` and, since B6, for pre-consent.
- **B8**: to let a public first-party app sign in silently, follow
  [How an operator marks a client](#b8--marked-public-first-party-clients-2026-11-18):
  remove non-app-host redirect URIs first (today only by a direct row update;
  see [B8 in production](#b8-in-production-2026-11-18)), then grant the scope
  through the internal scope route. Nothing to do otherwise; no migration.
- **R1**: nothing beyond B3. `COOKIE_DOMAIN=.madfam.io` is the single
  prerequisite for `janua_sso` to travel, and it is already set in production.
  Without it the cookie is emitted host-only, the relay refuses it, and the
  estate keeps two sessions — working, but not shared.
- **No migration.** B1/B2/B6 and R1 add no tables or columns, and promote runs no
  alembic; nothing here waits on a schema change. R1 deliberately reuses the
  existing `sessions` row rather than adding storage, because production is
  frozen behind the migration-drift guard.

## Brand hosts: the three allowlists a new host must enter

A client portal and its ERP portal can also serve on the client's own zone —
e.g. `portal.<client-domain>` and `erp.<client-domain>`. Three janua allowlists gate a
host like that, and each fails *silently* in a different way, so all three move
together (J7, 2026-09-06):

| List | Where | What breaks without the host |
|---|---|---|
| `CORS_ORIGINS` | `k8s/base/deployments/janua-api.yaml` (static env of `janua-api`) | **No magic link can be issued for the host.** `app/core/url_security.py` derives `get_allowed_redirect_hosts()` from `settings.cors_origins_list`, so the request 400s with "add it to CORS_ORIGINS before requesting links for it". Note the dynamic CORS middleware (`app/middleware/dynamic_cors.py`) derives origins from OAuth clients' `redirect_uris` — a **separate** list that does *not* feed `url_security`. |
| The tenant's host tuple | `app/services/email_branding.py` | Sign-in email silently reverts to MADFAM branding. `_host_matches` is a dot-boundary suffix match, so a single `<client-domain>` entry covers `portal.` and `erp.` (and never `not<client-domain>`). |
| CSP `form-action` | `app/middleware/security_headers.py` | After a hosted-login POST, browsers that apply `form-action` to the whole post-submit redirect chain block the 302 to the brand host — the "Sign In does nothing" bug class. |

These are *prerequisites for the login path*, not for session sharing. The
`janua_sso` estate cookie cannot be relayed onto the client's own-domain hosts at all:
it is scoped by `COOKIE_DOMAIN=.madfam.io` and a cookie cannot cross a
registrable-domain boundary. A brand host therefore establishes its session the
browser-visited way — the `magic_link_callback` path (lane J6) — and not by
reading an estate cookie.

Adding a brand host is a deploy-only change (no migration): edit the three
lists, then the normal staging → prod promote.

## J6 — the hosted hop: SSO on a host outside the cookie domain

R1 gave the estate one browser session. The section above states the limit it
could not pass: `janua_sso` is scoped by `COOKIE_DOMAIN=.madfam.io`, and a
cookie cannot cross a registrable-domain boundary, so on `portal.<client-domain>`
the relay in `@madfam/janua-next` can never fire. Not "is not configured yet" —
*cannot*: a browser rejects a `.madfam.io` cookie from a `<client-domain>` page.
Without the estate cookie the ERP's `prompt=none` answers `login_required`
every time and the person is asked for a second email.

J6 closes that by moving where the emailed link lands.

### The rule: derived per host, not a flag

`app/auth/hosted_hop.py` decides. `should_use_hosted_hop(redirect_url)` returns
true exactly when the destination host is **not** covered by `COOKIE_DOMAIN` —
i.e. exactly when the product could not receive the estate cookie by relay.

`domain_covers_host` is the Python twin of `domainCoversHost` in
`@madfam/janua-next` (`packages/janua-next/src/magic-verify.ts`), deliberately
behaviour-identical. The two halves of the same question must agree: janua uses
it to decide whether to mail a product link, the package uses it to decide
whether the cookie may be relayed. If they disagreed, janua would mail a direct
link for a host whose relay silently refuses — the live brand-host defect.

Consequences worth stating:

- **Nothing that worked at the time changed.** The portal pair's `madfam.io`
  hosts kept the byte-identical link they had. The hop lights up
  only for hosts that are provably broken.
- **Cutover needed no deploy, and this is how it actually went.** When the
  portal's own-domain host went live on 2026-09-07 its links took the hop with no
  janua deploy; a host that later moved under `madfam.io` would revert the same
  way.
- `hosted_hop: true|false` on `POST /api/v1/auth/magic-link` overrides the rule
  in either direction. It is an escape hatch (a rehearsal host, a future tenant
  zone), never the mechanism — with one exception, Janua's own hosted login
  form, which forces it (see *The hosted login form forces the hop*, below).
- **An unset `COOKIE_DOMAIN` never hops.** The predicate answers "cannot
  receive" for every host when no cookie domain is configured — truthfully,
  since there is then no estate cookie for anyone to relay — but "estate SSO is
  not configured here" is a different fact from "this host is outside the
  estate", and only the second one is what the hop is for. Without the guard,
  every magic link in an unconfigured deployment would move off the product host
  onto janua's callback: the first-contact failure of 2026-08-15. Prod and
  staging both set `COOKIE_DOMAIN=.madfam.io`, so the guard costs the brand
  hosts nothing.

### The hosted login form forces the hop

The derived rule reasons about **product** destinations — a host whose own
`/portal/verify` page redeems the forwarded `?token=`. Janua's **own hosted
login form** (`POST /api/v1/auth/login-form/magic-link`) is the one place where
`hosted_hop=True` is the mechanism rather than an escape hatch, and it sets it
unconditionally (`login_form_magic_link`, `routers/v1/auth.py`).

Its emailed link's destination is always the **rebuilt `/oauth/authorize` URL on
`auth.madfam.io`** — a host *inside* `COOKIE_DOMAIN`, so the derived rule says
"can receive the cookie, no hop needed" and would mail `{authorize_url}&token=…`.
But `/oauth/authorize` never redeems a magic-link token — only
`/magic-link/callback` does — so that link sets no session and `/authorize`
bounces the browser straight back to the login form. Rendered without a
`login_method`, that is the **password** form, and a passwordless magic-link user
has nothing to type: an endless loop. Forcing the hop routes the link through
`/magic-link/callback`, which mints the `janua_sso` cookie on this origin and
then forwards to the authorize URL, which now completes.

This shipped broken in the first hosted-login release and was fixed in #620
(found live 2026-09-17, on the Yantra4D hosted login). The regression guard is a
behavioural one: the router test asserts the `hosted_hop=True` kwarg reaches the
mailer, not merely that the destination is the authorize URL — the earlier test
checked only the destination, which is how the bug shipped green.

### What the hop does not touch (J6 × J8 × J10)

Branding (`resolve_branding`), Spanish register (`default_formality_for`),
subject timestamp (`timezone_for`) and the From line (`email_sender.sender_for`)
are all resolved from `redirect_url` — the **destination** — and the hop changes
only where the link *lands*, never the destination itself. So a hop link to a tenant
host still carries the tenant's header, still speaks in the tenant's register, is still stamped in CDMX
and still comes from the tenant's own sender (`Client <hola@<client-domain>>`) once that domain is
Resend-verified. Only `magic_url` differs.

### The link, and the contract that did not change

A hop link is
`https://auth.madfam.io/api/v1/auth/magic-link/callback?token=…`. The
destination is **not** in the URL — it is read from the `MagicLink` row, and
re-validated against the allowlist at redemption, so the emailed link cannot be
edited into forwarding somewhere else.

The forward is still `<redirect_url>?token=<access_token>`, byte-for-byte the
contract products already implement. Body branding still resolves from the
destination host (the tenant's host tuple in `email_branding.py`), so a tenant link keeps the tenant's header: the hop
changes the link's host, not whose email it is.

**What the PRODUCT owes, and the way it bites.** The `?token=` forwarded by the
hop is an **access token**, not the one-time magic-link token. A product route
that only knows how to redeem the latter answers a hop link with "the link is no
longer valid" — the user-visible failure observed on the client portal's own-domain host at
03:07 CDMX on 2026-09-07. To land it, the product needs hop-landing support (added in
`@madfam/janua-next@0.3.0`) and a `redirect_url`
pointing at a route that completes a session from an access token. The client portal uses
a route dedicated to exactly that, `/api/auth/magic-complete`, distinct from its
one-time-token `/api/auth/magic-verify`.

Janua does not know or care which route that is — it forwards to whatever
`redirect_url` the caller registered — so this is a product contract, recorded
here because janua's hop is what makes it load-bearing.

### The callback is now scanner-proof (a latent bug, fixed here)

`GET /api/v1/auth/magic-link/callback` used to **spend the one-time token on the
GET**: it burned `used_at`, minted a session and redirected. Mail scanners GET
every URL in an email, so a scanner consumed the link and the human's own click
replayed a spent token. This estate has already hit that failure once (nauta
portal, first real ceremony 2026-08-16); it is the reason
`@madfam/janua-next` splits its own magic-link route.

The route now splits the same way, and the split is the whole security property:

- **GET** renders a branded one-button interstitial and **spends nothing**.
  It still *reads* (a dead link says so immediately) but never mutates.
- **POST** — the button's submit — is the **only** place the token is exchanged,
  the session is minted, and `janua_sso` is set first-party.

Do not "simplify" the GET back into a handler that verifies.

Because the hop makes this route the primary path for the brand hosts, the fix
had to land with it: shipping the hop without it would have shipped the
2026-08-16 outage to the client's own domain.

### Local no-send verification

The September 2026 rollout compared what landed in a browser and mailbox
on the brand and estate hosts. An estate alias that redirects to a brand host
reaches the brand behavior. Use separate local fixtures for the two host cases.

Follow [AGENTS.md](../../AGENTS.md#required-operating-doctrine) and run these unit
fixtures locally with outbound networking blocked. They construct synthetic
magic-link state and session cookies without contacting a live issuer, email
provider, or mailbox.

```sh
cd apps/api
pytest -q \
  tests/unit/auth/test_hosted_hop.py \
  tests/unit/routers/test_magic_link_resubmit.py \
  tests/unit/routers/test_janua_sso_cookie.py \
  tests/unit/routers/test_oauth_provider_public_first_party.py \
  tests/unit/routers/test_oauth_provider_router.py::TestOidcEndSession \
  tests/unit/routers/test_login_form_request_gone.py
```

- The hop fixture distinguishes brand hosts outside the cookie domain from
  estate hosts covered by it. The callback fixture checks that a GET leaves
  the synthetic link unspent and that a browser POST exchanges it.
- The session fixture checks that a valid estate session can yield a code on
  `prompt=none`. A revoked or expired session yields `login_required`. The
  public-client fixture uses the registered redirect and explicit PKCE S256
  described in [B8](#b8--marked-public-first-party-clients-2026-11-18).
- The logout fixtures check both methods, the registered-origin return,
  state passthrough and estate-cookie clearing. The expired-request fixture
  covers a shared client with more than one registered origin. Application
  login and logout routing need separate verification in the relying app.
