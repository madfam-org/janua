# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **The password recovery pages lead back to the dashboard or the admin app** ([#979](https://github.com/madfam-org/janua/pull/979)). `GET /api/v1/auth/forgot-password?app=dashboard` (or `admin`) shows «Back to sign in», and the last page has a button to that app's sign-in page. The app gives its name only: the address comes from settings (`FRONTEND_URL`, and the new `ADMIN_URL`, default `https://admin.janua.dev`), and any other name gives no link. OAuth clients keep their own way back.
- **`user.created` says where an account came from, and whether the person said they are 18 or older** ([#967](https://github.com/madfam-org/janua/pull/967), [#969](https://github.com/madfam-org/janua/pull/969)). A `signup` object carries `client_id`, `app`, `organization_id` and `adult_confirmed`; each is `null` when Janua does not know it. The dashboard's sign-up form has the optional box «I am 18 or older». See the [webhook guide](guides/WEBHOOK_INTEGRATION_GUIDE.md).
- **RFC 7523 jwt-bearer grant for one machine key and one technical account** ([#902](https://github.com/madfam-org/janua/pull/902)). `grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer` exchanges an ES256 assertion (120 s, single-use `jti`) for a 900 s person-shaped access token of the ONE technical account bound to the client: `token_use: jwt_bearer`, `is_service_account: true`, exactly one organization, no refresh or ID token, and never `auth_time`/`amr`, so it cannot pass an interactive sign-in check or become a Janua session. The grant type is reserved to platform admins (`core/reserved_oauth_grants.py`); `PUT`/`GET /oauth/clients/{id}/jwt-bearer` and `DELETE …/keys/{kid}` register public keys (two at most, for rotation) and create the account. Migration `023_oauth_client_jwt_bearer` adds one table; without it only this grant refuses. `OAuthClientUpdate.grant_types` is now validated (an unknown grant type is 422). Contract and threat model: [`docs/jwt-bearer-grant.md`](jwt-bearer-grant.md).
- **The person's Spanish register is writable and claimed** (`tú` / `usted`). `users.spanish_formality` existed but nothing could write it, so tier 2 of the email register precedence never fired. Now: `PATCH /api/v1/users/me` accepts `spanish_formality` (`"tu"` | `"usted"`, `null` refused); `POST /api/v1/internal/users/spanish-formality` (`X-Internal-API-Key`) lets a product relay the answer the person gave inside it, by `user_id` or by `email` within an organization, with `source_app` recorded. Both writes are idempotent and audited (`audit_logs`, `user.update`, old → new) in the same transaction. The value rides the ID token and session/OIDC access tokens as the `spanish_formality` claim once answered (absent otherwise), and `/oauth/userinfo` and `/users/me` report it. TypeScript SDK: `User.spanish_formality`, `UserUpdateRequest.spanish_formality`, `SpanishFormality`. See [EMAIL_SENDER_POLICY.md](EMAIL_SENDER_POLICY.md#tier-2-is-writable-2026-10-14).
- **Account switching at the OIDC provider** (L1–L3): the identity-provider half of MADFAM-wide account switching. Every platform inherits it through Janua's honored `prompt` values, except one vCTO client's portal (single-account by design). See [architecture/SILENT_SSO_SESSION.md](architecture/SILENT_SSO_SESSION.md) → *Account switching (L1–L3)*.
  - **POST form of the OIDC RP-initiated logout** (`end_session`) endpoint ([#622](https://github.com/madfam-org/janua/pull/622)) — same validation and row-revoke-then-clear-cookie sequence as the existing GET form.
  - **`prompt=login` and `prompt=select_account` honored at `/authorize`** ([#623](https://github.com/madfam-org/janua/pull/623)) — previously only `prompt=none` changed behaviour. `login` forces the login form (never auto-issues a code off a valid cookie); `select_account` renders a chooser over held accounts and degrades to `login` when none is held. MFA and consent gates preserved under every value.
  - **Multi-account estate sessions** ([#625](https://github.com/madfam-org/janua/pull/625)) — a `janua_sessions` companion cookie (signed, `type: "sso_session_set"`, session-id references only, no bearer) remembers the other accounts a browser holds so a second sign-in adds rather than evicts; `switch-session` / `sign-out-one` / `sign-out-all` endpoints re-point or clear the fronted account. Hold-many-front-one.
  - **Per-tab session focus** ([#626](https://github.com/madfam-org/janua/pull/626)) — the `X-Janua-Session` header lets one tab front a different held account than the browser-wide cookie. Non-escalating: honored only when its `sid` is both in the signed held-set and a live session row; otherwise ignored. No migration.
- **`formality` on `POST /internal/email/send-template`, a tú `billing/cfdi`, and `billing/aviso-de-cobro`.** The register is the top tier (request > the recipient's stored register > the template's or product's voice > usted); `billing/cfdi` gains a tú variant and keeps usted by default. The new monthly billing notice takes required and optional scalars and lists, expands the lists into escaped rows, and drops every incomplete optional section. See [MADFAM_EMAIL_INTEGRATION.md](MADFAM_EMAIL_INTEGRATION.md#register-and-the-monthly-billing-notice-2026-10-14).
- **`bcc` on `POST /internal/email/send-template`, and an `ops/alert` template.** The BCC rides on the first `to` recipient's message only, so a BCC holder gets exactly one copy of one real message (that recipient's register and greeting); an address already in `to` is dropped. `ops/alert` is a register-neutral operator alert (`asunto`, `titulo`, multi-line `detalle`, `servicio`, `ocurrio`, optional https `accion_url` + `accion_texto`), HTML + text, every value escaped, platform sender. See [MADFAM_EMAIL_INTEGRATION.md](MADFAM_EMAIL_INTEGRATION.md#bcc-on-template-sends-and-the-operator-alert-2026-10-15).
- **Auth Component Overhaul** (`@janua/ui`): Major UI SDK upgrade reaching feature parity with Clerk/Auth0/WorkOS
  - `JanuaThemeProvider` — React context for runtime theming with preset support (`default`, `madfam`, `solarpunk`), dark mode via `next-themes`, and granular color overrides
  - `JanuaAuthProvider` — Config-driven auth UI provider that fetches `JanuaAuthConfig` from API or accepts static config, enabling tenant customization from the Janua dashboard
  - Shared sub-components: `SocialButton` (branded Google/GitHub/Microsoft/Apple/Janua buttons), `AuthCard` (card/modal/page layouts), `AuthDivider`, `PasswordInput` (with strength meter)
  - SSO email domain detection (`SSOEmailDetector`) — email-first flow that checks domain against API and redirects to org IdP
  - Passkey/WebAuthn button (`PasskeyButton`) — auto-hides on unsupported browsers, calls `navigator.credentials.get()`
  - Magic link passwordless login (`MagicLinkForm`) — email input with success state and 60s resend cooldown
  - "Sign in with Janua" button (`JanuaSSOButton`) for MADFAM ecosystem cross-app auth
  - PIN-style MFA digit inputs (6 individual inputs with auto-advance, backspace navigation, paste support, success animation)
  - CSS animations (`janua-fade-in`, `janua-slide-up`, `janua-shake`, `janua-shimmer`, `janua-checkmark`) with `prefers-reduced-motion` support
  - Theme presets system (`packages/ui/src/tokens/presets.ts`) and auth config defaults (`packages/ui/src/config/`)
  - Runtime auth config type system (`JanuaAuthConfig`) covering branding, auth methods, social providers, SSO, MFA, flow settings, and locale strings

### Changed
- **`AuthService` split across two modules, no behaviour change** (owner decision 2026-11-19: split the files over the 800-line pre-commit limit). Account, password, session-helper, token-decoding and legacy helper methods moved verbatim from `app/services/auth_service.py` to `app/services/auth_account_methods.py` as a mixin `AuthService` inherits (classmethods, `cls` for `AuthService`). Every caller still calls `AuthService.<method>`, `pwd_context` is still importable from `auth_service`, and every test patch target on `app.services.auth_service` is unchanged.
- **`app/main.py` split into four modules, no behaviour change** (owner decision 2026-11-19). Router imports and registration moved verbatim to `app/main_routers.py` (`include_routers(app)`), middleware setup to `app/main_middleware.py` (`install_middleware(app)`), and the FastAPI metadata to `app/main_openapi.py` (`API_METADATA`). `main.py` calls them where the code ran before; routes, their order, the middleware stack, exception handlers and the OpenAPI document are identical. Health, readiness, startup and every name tests patch on `app.main` stay in `main.py`.
- **`app/routers/v1/auth.py` split into twelve modules, no behaviour change** (owner decision 2026-11-19). `auth.py` is now an aggregator: the one `/auth` router (created in `auth_shared`, which includes the OAuth sub-router first) receives every route from the route modules, imported in the order the routes were declared, so `router.routes`, the app's route table and the OpenAPI document are identical (the moved models keep `app.routers.v1.auth` as their module name, which OpenAPI uses for colliding schema names). Every name other code imported from `auth` is re-exported. Names tests patch live in one module each (`auth_shared` for `get_redis`, `AuthService`, `log_activity`, …; `auth_recovery._consume_password_reset`; `auth_magic_link_issue._issue_magic_link`) and other modules call them through it; tests now patch there. `auth.MODULES` lists the modules for source checks.
- **`app/routers/v1/oauth_provider.py` split into twelve modules, no behaviour change** (owner decision 2026-11-19). `oauth_provider.py` is now an aggregator: `router` (prefix /oauth) and `logout_router` are created in `oauth_provider_shared`, and the route modules, imported in declaration order, put every route on them, so the routers, the app's route table and the OpenAPI document are identical (the moved models keep `app.routers.v1.oauth_provider` as their module name). Every name other code imported from `oauth_provider` is re-exported and `oauth_provider.MODULES` lists the modules. Names tests replace on the module live in one module each (`oauth_provider_shared` for `settings`, `get_redis`, `get_user_from_cookie_or_header`, `_get_oauth_client`, …; an imported name only one module uses stays in that module, e.g. `oauth_provider_grants.AuditLogger`); tests patch there.
- **Passkey registration accepts built-in authenticators** ([#697](https://github.com/madfam-org/janua/pull/697)) (owner decision 2026-10-04). `POST /api/v1/passkeys/register/options` defaulted `authenticatorSelection.authenticatorAttachment` to `cross-platform`, which excluded platform authenticators (Touch ID, Windows Hello, Android) whenever the client sent no preference, as the dashboard does. With no preference in the request the option is now omitted, so platform and roaming authenticators both work. A requested `platform` or `cross-platform` is still honoured; `residentKey: discouraged` and `userVerification: preferred` are unchanged.
- **Readiness is independent of Redis** ([#696](https://github.com/madfam-org/janua/pull/696)) (owner decision 2026-10-04). `GET /api/v1/health/ready`, the k8s readiness probe, no longer answers 503 when the pod cannot PING Redis. A Redis-wide outage used to take every replica out of the Service within about 30 s, and JWKS and OIDC discovery went down with them. It now answers 200 and reports `"redis"`, `"degraded"`, `"status": "degraded"` and `redis_circuit`. Redis-backed routes still answer 503 + Retry-After on their own. Other checks gate as before, and liveness is unchanged. Alerting must now watch the readiness body; see [runbooks/oauth-shared-state-redis.md](runbooks/oauth-shared-state-redis.md).

### Fixed
- **The sign-in pages' links open pages that exist** ([#975](https://github.com/madfam-org/janua/pull/975), [#978](https://github.com/madfam-org/janua/pull/978)). «Forgot password?» on the dashboard and on the admin app opens the hosted recovery page, and the dashboard's «Terms of Service» and «Privacy Policy» open janua.dev's legal pages. All of them used to send the person back to sign-in.
- **A webhook event goes only to the endpoints it is meant for** ([#966](https://github.com/madfam-org/janua/pull/966)).
- **A rate-limited browser navigation on a hosted route gets the hosted page** (roadmap E-07/E-21, the piece janua#845 deferred). slowapi's 429 is now handled by `rate_limit_exceeded_handler`: a navigation of a hosted route answers `303` to `GET /api/v1/auth/error` («Too many attempts», reason `rate_limited`, one `auth.hosted_refusal` line); API callers keep slowapi's body and headers.
- **A repeated press on a hosted second-factor, consent or password-reset form lands where the first press went** (roadmap 1.1/1.2, after incident [2026-11-19](runbooks/incidents/2026-11-19-hosted-login-double-submit.md)). The magic-link replay rule now covers `POST /auth/factor/complete`, `/auth/login-form/mfa`, `/oauth/consent` and `/auth/reset-password-form`: when the browser that completed the form moments ago (an HttpOnly binding cookie, digest compared) submits it again within 120 s, it lands on the same destination (a fresh session for the second-factor forms, the same callback for consent, the same done page for a reset) instead of «already used». Any other browser, or a repeat after the window, gets the honest page. The second-factor claim is undone if the session cannot be created (consume after commit), a spent code is never checked again or counted as a failed attempt, and the reset form is now POST/redirect/GET (`GET /api/v1/auth/reset-password/done`). See [authentication-policy.md](authentication-policy.md#a-repeated-press-on-a-hosted-form).
- **Two refreshes of one session at once no longer sign the person out** (roadmap 1.3; the window length is owner decision D5, approved 2026-11-20: 30 s, same session only). `POST /api/v1/auth/refresh` reads the session row under a lock and rotates with a compare-and-set on the refresh JTI, so exactly one request rotates. For `REFRESH_REUSE_GRACE_SECONDS` (environment variable, default 30, `0` = strict single use; `app/services/refresh_grace.py`) the rotated-away token gets the pair that rotation issued instead of a family revocation, while the session is live and has not rotated again. The pair is held in Redis encrypted with a key derived from the rotated-away token. An older token, a token after the window, or one from a revoked session is refused as before. The protected-resource (MCP connector) refresh and the OIDC refresh grant are unchanged. See [authentication-policy.md](authentication-policy.md#refresh-under-concurrency).
- **No raw JSON on any browser navigation of a hosted auth route** (roadmap 0.2, after incident [2026-11-19](runbooks/incidents/2026-11-19-hosted-login-double-submit.md)). An error on a hosted page or form POST (`/api/v1/auth/login*`, `/auth/factor/*`, `/auth/security`, `/auth/forgot-*`, `/auth/reset-*`, `/auth/magic-link/callback`, `/auth/switch-session/form`, `/api/v1/oauth/authorize*`, `/oauth/consent`, `/logout`) that a browser navigated to (`Sec-Fetch-Mode: navigate`, or an `Accept` naming `text/html` without `Sec-Fetch-Mode`) now answers `303` to `GET /api/v1/auth/error`: fixed copy in the person's language (`ui_locales`, else `Accept-Language`), a reason code and request id as a reference, and a restart button to the registered client's origin when the request named one. Covers `HTTPException`, validation errors and the Janua/API exception types; slowapi's 429 still answers its own body (its handler is registered in `app/main.py`, deferred). API and JSON callers keep the envelope byte for byte. Every refusal on those routes logs one `auth.hosted_refusal` line (`reason`, `route`, `method`, `status_code`, `client_id`, `request_id`, `answer`). See [authentication-policy.md](authentication-policy.md#errors-on-hosted-pages-never-answer-json).
- **A second press of «Entrar» on the hosted sign-in no longer shows raw JSON** (incident [2026-11-19](runbooks/incidents/2026-11-19-hosted-login-double-submit.md), janua#841). A sign-in POST whose pending request was already used or expired checks the credentials against the client the form names and lands in that client (303), or, when no registered client can restart it or a second factor is needed, goes to the new GET page `/api/v1/auth/login-expired`, so a refresh never re-POSTs. Every hosted form loads the same-origin `GET /api/v1/auth/hosted-form.js`, which disables the button after the first submit and announces a busy label.
- **Health and readiness endpoints publish status fields only** ([#698](https://github.com/madfam-org/janua/pull/698)) (owner decision 2026-10-04). `GET /ready` returned `get_database_health()` verbatim, including the driver's `error` string (which can carry an internal hostname, IP or DSN), and `HealthChecker` copied `str(e)` of a failing check into `GET /api/v1/health/detailed`; the admin health route did the same for the cache. `/ready` now returns `status`, `database: {healthy, status}`, `redis`, `redis_circuit` and `degraded`, through the same bounded checks as `/api/v1/health/ready`; a failing check reports `"status": "error"` without text. The detail is logged server-side, with URL credentials and `password=`-style values masked.
- **Dashboard passkeys decode base64url** ([#698](https://github.com/madfam-org/janua/pull/698)) (owner decision 2026-10-04). The API sends every binary WebAuthn value (challenge, user id, credential ids) as base64url, and the dashboard and `WebAuthnHelper` in `@janua/typescript-sdk` decoded them with `atob`, which accepts only standard base64 and throws on `-` or `_` — for a random challenge, most of the time. Registration in the dashboard also posted the options request without a body and the verification without its `credential` wrapper, so the API answered 422 either way. The SDK now has one base64url <-> ArrayBuffer pair (`base64UrlToArrayBuffer`, `arrayBufferToBase64Url`, exported from the package) used by `WebAuthnHelper` for registration and sign-in in both directions, and the dashboard registers passkeys through `januaClient.registerPasskey`. Decoding still accepts standard base64; encoding sends base64url, which the API's WebAuthn library reads.
- **Readiness reports the database honestly, and does not gate on it** ([#697](https://github.com/madfam-org/janua/pull/697)) (owner decision 2026-10-04). The `database` readiness check could not fail: `get_database_health()` returns a dict and `HealthChecker` counted any non-empty result as healthy, so `GET /api/v1/health/ready` and `/health/detailed` said `healthy` through every database outage. A dict now counts only when its `healthy` is true. Readiness reports `"database": {"healthy": ..., "status": ...}` and lists it in `"degraded"`, and still answers 200, like Redis: the replicas share one database, and gating would take JWKS, discovery and health down while database-backed routes fail on their own anyway. Each readiness check is now bounded (2 s), so a hanging dependency cannot time out the 5 s probe. The database check also recovers when the database was down at pod startup. Alerting must read the readiness body for both Redis and the database; see [runbooks/oauth-shared-state-redis.md](runbooks/oauth-shared-state-redis.md).
- **A completed password reset signs the user out everywhere** ([#697](https://github.com/madfam-org/janua/pull/697)) (owner decision 2026-10-04). `POST /auth/password/reset` and the hosted reset form set the new password without revoking any session, so a session stolen before the reset kept refreshing after it. The reset now revokes every session of the user through `AuthService.revoke_sessions` (refresh family, refresh and access JTIs, row marked `password_reset`); unlike password change, no session is kept. The revocation is written first, strictly, and committed together with the new password: while Redis is unavailable the reset answers `503` + `Retry-After` and applies nothing (password, reset link and sessions unchanged), so the same link works once Redis answers. See [runbooks/oauth-shared-state-redis.md](runbooks/oauth-shared-state-redis.md).
- **Revocation actually revokes** ([#696](https://github.com/madfam-org/janua/pull/696)) (owner decision 2026-10-04). Sign-out, password change (other sessions only), session-limit eviction, `DELETE /sessions/{id}`, `DELETE /sessions` and per-account sign-out now revoke the session's refresh-token family, and `POST /auth/refresh` refuses it with the usual 401. Until now they wrote a revocation-list key `/auth/refresh` never read and set a column it never checked, so a signed-out refresh token kept refreshing. `/auth/refresh` now also refuses any refresh token whose session row is revoked, deactivated or expired, so a revocation holds even when its Redis write was lost. One implementation (`AuthService.revoke_sessions`) serves every path; readers check every key spelling (`app/services/token_revocation.py`).
- **`DELETE /sessions/{id}` revokes the session** ([#696](https://github.com/madfam-org/janua/pull/696)) (it was a placeholder that revoked nothing). Only the owner or a platform admin may revoke it; anyone else gets 404. The revoked session leaves the sessions list, the account chooser and account switching.
- **`POST /oauth/revoke` implements RFC 7009** ([#696](https://github.com/madfam-org/janua/pull/696)) (it acknowledged without revoking anything). Client authentication as at the token endpoint; `token_type_hint` honoured but optional; a refresh token revokes its family (the `refresh_token` grant then answers `invalid_grant`); an access token is blacklisted by `jti` until it expires (`/oauth/introspect` reports it inactive, `/oauth/userinfo` answers 401); unknown tokens and other clients' tokens answer 200 and change nothing; 503 when Redis cannot store the revocation. The `refresh_token` grant, introspection and userinfo read the revocation list strictly (503 while Redis is down).
- **Passkeys work on webauthn 3.x.** ([#696](https://github.com/madfam-org/janua/pull/696)) Registration options passed dicts where the library takes `AuthenticatorSelectionCriteria` and `PublicKeyCredentialDescriptor`, so building them raised `AttributeError`; authentication options had the same bug, and stored credential ids (base64url) were decoded as plain base64. Verification read a `verified` flag the library's result does not have, and a verified passkey sign-in called a method that does not exist. Registration options are now the library's own JSON (`options_to_json`), and passkey sign-in creates its session through `AuthService.create_session`, so it is revocable like any other. J2's strict challenge storage is unchanged.
- **Token revocation checks fail closed when Redis is unavailable** ([#695](https://github.com/madfam-org/janua/pull/695)) (owner decision 2026-10-04): the revocation list read by `AuthService.verify_token` (`blacklist:<jti>`, used by `POST /auth/refresh`, `GET /auth/session` and the sessions routes) and the refresh-token reuse check in `JWTManager.refresh_token_pair` (`blacklist:refresh:<jti>`) went through the Redis circuit breaker's fallback, whose answer while Redis was unreachable was "not revoked". A logged-out, rotated-away or replayed token was therefore accepted during a Redis outage. They now use strict Redis reads, and an outage answers `503` with `Retry-After` (JSON for API clients, the short page for browsers). With Redis healthy nothing changes. Sign-out, password change and the sessions list keep working during an outage, because they only use the token to find the current session. A blacklist write that Redis did not take is now logged as an error instead of passing silently. See [runbooks/oauth-shared-state-redis.md](runbooks/oauth-shared-state-redis.md).
- **`GET /auth/session` consulted no revocation list** ([#695](https://github.com/madfam-org/janua/pull/695)): it called `AuthService.verify_token` without `await`, so the revocation check never ran and the route failed on the coroutine. It now awaits the check.
- **Passkey challenges and social-login state use strict Redis storage** ([#695](https://github.com/madfam-org/janua/pull/695)): WebAuthn registration and authentication challenges, and the `oauth_state:*` values for social sign-in and account linking (including the on-behalf link), were written and read through the breaker's fallback. A write that did not reach Redis surfaced later as "challenge expired" or "invalid or expired state". These flows now answer `503` with `Retry-After` up front. Each value is consumed once across replicas, using the count from `DEL`.
- **Account chooser switches accounts again** ([#694](https://github.com/madfam-org/janua/pull/694)): `prompt=select_account` rendered each held account as a form-encoded post to the JSON-only `/auth/switch-session`, so a click answered 422 and left the browser on a JSON page. The chooser now posts to `POST /api/v1/auth/switch-session/form`, which applies the same held-set and live-row guards plus an Origin check, then resumes the original authorization request. The chooser also lists each person once, showing their newest live session, instead of once per sign-in.
- **OAuth consent no longer depends on one pod's memory** ([#694](https://github.com/madfam-org/janua/pull/694)): consent CSRF tokens, stored authorization requests and authorization codes now use strict Redis operations that never fall back to a default value or to the per-process cache. Previously, a write made while a replica's Redis circuit was open was stored nowhere, so pressing Allow failed with `403 Invalid or expired CSRF token`. A replica whose first Redis PING failed also lost its client for good, while its probes still reported Redis as healthy. Redis being unavailable now answers `503` with `Retry-After`; `403` means the token is really unknown, expired, mismatched or already used. The consent form submits once, and `/ready` plus the readiness probe report this pod's breaker state (`redis_circuit`). See [runbooks/oauth-shared-state-redis.md](runbooks/oauth-shared-state-redis.md).
- **Hosted magic-link login loop** ([#620](https://github.com/madfam-org/janua/pull/620)): the hosted sign-in form (`POST /login-form/magic-link`) emailed a link to `/oauth/authorize?…&token=`, which cannot redeem a one-time magic-link token — so passwordless users were bounced to the password form in an endless loop (found live 2026-09-17). The form now forces the hosted hop, so the link lands on `/magic-link/callback`, which spends the token and mints the session cookie before forwarding to `/authorize`. See [architecture/SILENT_SSO_SESSION.md](architecture/SILENT_SSO_SESSION.md) → *The hosted login form forces the hop*.
- **Production website rollout (2026-06-15):** Documented and remediated git-vs-cluster lag for `janua-website` — Kyverno PolicyException, ARC `sync-prod-gitops`, Enclii GHCR rotate. See [runbooks/incidents/2026-06-15-janua-website-prod-rollout.md](runbooks/incidents/2026-06-15-janua-website-prod-rollout.md).
- **Public marketing site (`janua.dev`):** Tailwind v4 CSS compilation + shared `(marketing)` nav/footer ([#419](https://github.com/madfam-org/janua/pull/419)).
- **Website Phase 2 UX:** Sora + DM Sans typography, brand gradient tokens, local legal pages, branded 404, footer/nav polish.
- **Website Phase 3 UX:** Honest blog page, careers copy, Enclii deploy wired in nav/footer, e2e footer/legal tests refreshed.
- **TypeScript strict mode** (`@janua/ui@0.1.4`): Resolved 17 strict mode errors across 15 source files that caused consumer build failures when `tsc` evaluated uncompiled `.tsx` sources
  - Added explicit `return undefined` in `useEffect` hooks with conditional early returns (email-verification, magic-link-form, mfa-challenge, phone-verification)
  - Added nullish fallbacks for array indexing (`split()[n]`) in audit-log, user-button, sso-email-detector, bulk-invite-upload
  - Added guards for `Record<string, T>` dynamic lookups in invitation-list, sso-provider-list
  - Added `if` guard for possibly-undefined array element mutation in saml-config-form
  - Removed unused `cn` imports from sign-in and sign-up
  - Removed unused `_code` variable from error-messages, prefixed unused destructured `organizationId` in sso-test-connection

### Changed
- **SignIn** component: replaced inline SVGs with `SocialButton` components, native checkbox with Radix `Checkbox`, added layout/SSO/passkey/magicLink/MFA props (all optional, backward compatible)
- **SignUp** component: replaced `alert()` with inline email verification success state, added layout/terms/privacy props, Radix `Checkbox` for terms
- **MFAChallenge** component: single text input replaced with 6 PIN-style digit inputs, added success checkmark animation, lucide icons replace inline SVGs
- **UserButton** component: inline SVGs replaced with lucide icons, added `activeOrganization` prop, dropdown open/close animations

- Initial package structure for PyPI distribution
- Comprehensive CLI interface with `janua` command
- Middleware stack for easy FastAPI integration
- Complete package documentation and examples
- MFA challenge verify endpoint (`POST /mfa/challenge/verify`) for completing MFA during sign-in

### Security
- **Production changes only through promotion or rollback** (2026-11-05). Images reach production only through the production overlay, written by `promote-to-prod.yml` or `rollback-prod.yml`:
  - `rollback-prod.yml` accepts only a digest production has already run ([#765](https://github.com/madfam-org/janua/pull/765)).
  - Two old recovery workflows that bypassed GitOps are retired ([#767](https://github.com/madfam-org/janua/pull/767)).
  - `sync-prod-gitops.yml` runs only from `main` and applies `main`'s overlay ([#767](https://github.com/madfam-org/janua/pull/767)).
  - Workflow inputs are validated before any cluster step ([#767](https://github.com/madfam-org/janua/pull/767)).
  - The production kubeconfig lives in the `main`-only `production-cluster` environment.
- **Image signatures verified for every Janua workload** (2026-11-05). The Kyverno PolicyException that exempted Janua from `verify-image-signatures` since 2026-06-15 is removed. It went in four stages, each checked in the cluster ([#770](https://github.com/madfam-org/janua/pull/770)–[#773](https://github.com/madfam-org/janua/pull/773)), and a test keeps it from coming back.
- **Browser-based auth audit** (2026-03-05): Comprehensive Playwright-driven audit of 12 surfaces across 8 domains — found 2 critical (tokens in URL on Enclii callback, missing headers on Tezca/Forgesight), 4 high (broken auth flows on Dhanam/Forgesight, logout 500, Enclii shell leak), 5 medium severity issues. Full report: `docs/internal/browser-audit-report.md`
- **CSP Swagger UI fix**: Added `cdn.jsdelivr.net` to `script-src` and `style-src` in security headers middleware so `/docs` endpoint renders correctly
- **CSP dynamic host**: Security headers middleware now accepts `api_host` parameter for environment-aware `connect-src` directives instead of hardcoded values
- **MFA before token issuance**: Sign-in now requires MFA verification before issuing session tokens for MFA-enabled users
- **Session invalidation on password change**: All active sessions (except current) are revoked when a user changes their password
- **Security headers for website and docs**: Full CSP, HSTS, Referrer-Policy, Permissions-Policy, X-Frame-Options, X-Content-Type-Options for all public-facing Next.js apps
- **Admin CSP hardened**: Removed `unsafe-eval` from production CSP in admin panel (kept for dev HMR only)
- **Admin next.config.js headers**: Added defense-in-depth security headers alongside middleware headers
- **CI security gates**: Removed `continue-on-error: true` from security-critical CI steps (Bandit, Safety, pip-audit, pnpm audit, Snyk, Trivy) so vulnerabilities block PRs
- **Explicit bcrypt rounds**: Wired `settings.BCRYPT_ROUNDS` into `pwd_context` for auditability
- **RS256 production guard**: RS256→HS256 silent fallback now raises `ValueError` in production; dev-only fallback logs a warning
- **Email verification grace period**: Reduced default from 24 hours to 1 hour to limit unverified email abuse window

### Fixed
- `reset_password` endpoint used non-existent `AuthService.validate_password()` — corrected to `validate_password_strength()`
- `X-XSS-Protection` header updated from deprecated `1; mode=block` to `0` across admin middleware and docs config (CSP replaces the legacy filter)
- Quarantine config test `test_default_settings` now disables `.env` file loading to test true defaults

## [0.1.0] - 2025-01-19

### Added
- Initial release of Janua authentication platform
- Core authentication services (AuthService, JWTService, CacheService)
- User and organization management models
- Multi-tenancy support with organization-based access
- JWT token authentication with refresh token support
- Password hashing with bcrypt
- Redis caching integration
- Database models with SQLAlchemy async support
- Rate limiting middleware
- Security headers middleware
- CORS middleware with configurable origins
- Audit logging system
- Comprehensive exception handling
- FastAPI integration utilities
- Settings management with Pydantic
- Multi-factor authentication (MFA) support
- WebAuthn/Passkey authentication
- OAuth provider integration
- SAML SSO support
- Session management
- User status and role management
- Email verification system
- Password reset functionality
- Comprehensive test suite with 95%+ coverage
- API documentation with OpenAPI/Swagger
- Development tooling (Black, Ruff, MyPy, Pytest)

### Security
- Secure password hashing with configurable rounds
- JWT signing with RS256/HS256 algorithms
- Rate limiting to prevent abuse
- Security headers for XSS/CSRF protection
- Input validation and sanitization
- Audit logging for security events
- Session security with proper expiration
- CORS protection with origin validation

### Performance
- Async/await support throughout
- Redis caching for session and user data
- Database connection pooling
- Optimized database queries
- Background task processing
- Response compression middleware

### Developer Experience
- Comprehensive CLI tools for management
- Easy FastAPI integration
- Extensive documentation
- Code examples and tutorials
- Type hints throughout
- Developer-friendly error messages
- Hot reload support in development
- Testing utilities and fixtures

### Enterprise Features
- Multi-tenancy with organization isolation
- Role-based access control (RBAC)
- SAML SSO integration
- OAuth provider support
- Audit logging and compliance
- Admin user management
- Bulk user operations
- Organization management
- Custom authentication flows

## Package Distribution Features

### Added in Package Release
- **PyPI Distribution**: Available via `pip install janua`
- **CLI Interface**: Complete command-line tools for deployment and management
- **Middleware Stack**: Pre-configured FastAPI middleware for easy integration
- **Optional Dependencies**: Modular installation with `janua[email]`, `janua[sso]`, `janua[dev]`
- **Entry Points**: Package scripts and FastAPI middleware entry points
- **Development Tools**: Integrated linting, formatting, and testing tools
- **Docker Support**: Container-ready deployment configuration
- **Production Ready**: Environment configuration and deployment guides

### Installation
```bash
pip install janua
```

### Quick Start
```python
from janua import create_app
app = create_app(title="My App")
```

### CLI Usage
```bash
janua server --host 0.0.0.0 --port 8000
janua migrate
janua create-user --email admin@example.com --admin
```

---

## Development Notes

### Version Numbering
- Major version (X.y.z): Breaking changes
- Minor version (x.Y.z): New features, backwards compatible
- Patch version (x.y.Z): Bug fixes, backwards compatible

### Release Process
1. Update version in `app/__init__.py`
2. Update CHANGELOG.md with new features and fixes
3. Create git tag with version number
4. Build and publish to PyPI
5. Create GitHub release with changelog

### Dependencies
- Python 3.9+ required
- FastAPI for web framework
- SQLAlchemy for database ORM
- Pydantic for data validation
- Redis for caching
- PostgreSQL for primary database
- See `pyproject.toml` for complete dependency list

### Support
- Documentation: https://docs.janua.dev
- Issues: https://github.com/madfam-org/janua/issues
- Community: https://discord.gg/janua
- Security: security@janua.dev