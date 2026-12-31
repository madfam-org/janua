/**
 * Core types and interfaces for the Janua TypeScript SDK
 */

// Base Types
export type UUID = string;
export type ISODateString = string;

// WebAuthn/Passkey Types
export interface PublicKeyCredentialJSON {
  id: string;
  rawId: string;
  type: 'public-key';
  response: {
    clientDataJSON: string;
    attestationObject?: string;
    authenticatorData?: string;
    signature?: string;
    userHandle?: string;
  };
  authenticatorAttachment?: 'platform' | 'cross-platform';
  clientExtensionResults?: Record<string, unknown>;
}

// Environment Types
export type Environment = 'production' | 'staging' | 'development';

// User Status
export enum UserStatus {
  ACTIVE = 'active',
  SUSPENDED = 'suspended',
  DELETED = 'deleted'
}

// Organization Roles
export enum OrganizationRole {
  OWNER = 'owner',
  ADMIN = 'admin',
  MEMBER = 'member',
  VIEWER = 'viewer'
}

// OAuth Providers
export enum OAuthProvider {
  GOOGLE = 'google',
  GITHUB = 'github',
  MICROSOFT = 'microsoft',
  DISCORD = 'discord',
  TWITTER = 'twitter'
}

// Webhook Event Types
export enum WebhookEventType {
  USER_CREATED = 'user.created',
  USER_UPDATED = 'user.updated',
  USER_DELETED = 'user.deleted',
  USER_SIGNED_IN = 'user.signed_in',
  USER_SIGNED_OUT = 'user.signed_out',
  SESSION_CREATED = 'session.created',
  SESSION_EXPIRED = 'session.expired',
  ORGANIZATION_CREATED = 'organization.created',
  ORGANIZATION_UPDATED = 'organization.updated',
  ORGANIZATION_DELETED = 'organization.deleted',
  ORGANIZATION_MEMBER_ADDED = 'organization.member_added',
  ORGANIZATION_MEMBER_REMOVED = 'organization.member_removed'
}

// How Spanish should address a person. `vosotros` is deliberately not a value
// (see the API's email_i18n for why that register is not coming).
export type SpanishFormality = 'tu' | 'usted';

// Core Interfaces

export interface User {
  id: UUID;
  email: string;
  email_verified: boolean;
  username?: string;
  first_name?: string;
  last_name?: string;
  given_name?: string; // Alias for first_name
  family_name?: string; // Alias for last_name
  name?: string; // Full name
  display_name?: string;
  profile_image_url?: string;
  bio?: string;
  phone_number?: string;
  phone_verified: boolean;
  timezone?: string;
  locale?: string;
  /**
   * How Spanish should address this person. `null` (or absent) until they have
   * been asked; also carried as the `spanish_formality` token claim once set.
   */
  spanish_formality?: SpanishFormality | null;
  status: UserStatus;
  mfa_enabled: boolean;
  is_admin: boolean;
  created_at: ISODateString;
  updated_at: ISODateString;
  last_sign_in_at?: ISODateString;
  user_metadata: Record<string, any>;
  // Organization and role-based access control
  organizationId?: UUID;
  organization?: {
    id: UUID;
    name: string;
    plan?: string;
  };
  roles?: string[];
  permissions?: string[];
}

export interface Session {
  id: UUID;
  user_id: UUID;
  organization_id?: UUID; // Optional organization context
  ip_address?: string;
  user_agent?: string;
  device_name?: string;
  device_type?: string;
  browser?: string;
  os?: string;
  is_current: boolean;
  created_at: ISODateString;
  last_activity_at: ISODateString;
  expires_at: ISODateString;
  revoked: boolean;
}

export interface Organization {
  id: UUID;
  name: string;
  slug: string;
  description?: string;
  logo_url?: string;
  owner_id: UUID;
  settings: Record<string, any>;
  org_metadata: Record<string, any>;
  billing_email?: string;
  billing_plan: string;
  created_at: ISODateString;
  updated_at: ISODateString;
  member_count: number;
  is_owner: boolean;
  user_role?: OrganizationRole;
}

export interface OrganizationMember {
  user_id: UUID;
  email: string;
  first_name?: string;
  last_name?: string;
  display_name?: string;
  profile_image_url?: string;
  role: OrganizationRole;
  permissions: string[];
  joined_at: ISODateString;
  invited_by?: UUID;
}

export interface OrganizationInvitation {
  id: UUID;
  organization_id: UUID;
  organization_name: string;
  email: string;
  role: OrganizationRole;
  permissions: string[];
  invited_by: UUID;
  inviter_name?: string;
  status: 'pending' | 'accepted' | 'expired';
  created_at: ISODateString;
  expires_at: ISODateString;
}

export interface Passkey {
  id: UUID;
  name?: string;
  authenticator_attachment?: string;
  created_at: ISODateString;
  last_used_at?: ISODateString;
  sign_count: number;
}

export interface WebhookEndpoint {
  id: UUID;
  url: string;
  secret: string;
  events: WebhookEventType[];
  is_active: boolean;
  description?: string;
  headers?: Record<string, string>;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface WebhookEvent {
  id: UUID;
  type: WebhookEventType;
  data: Record<string, any>;
  created_at: ISODateString;
}

export interface WebhookDelivery {
  id: UUID;
  webhook_endpoint_id: UUID;
  webhook_event_id: UUID;
  status_code?: number;
  response_body?: string;
  error?: string;
  attempt: number;
  delivered_at?: ISODateString;
  created_at: ISODateString;
}

// Request Types

export interface SignUpRequest {
  email: string;
  password: string;
  first_name?: string;
  last_name?: string;
  given_name?: string; // Alias for first_name
  family_name?: string; // Alias for last_name
  username?: string;
  /** The person's own answer to "I am 18 or older". Omit it if you did not ask. */
  adult_confirmed?: boolean;
}

export interface SignInRequest {
  email?: string;
  username?: string;
  password: string;
}

export interface RefreshTokenRequest {
  refresh_token: string;
}

export interface ForgotPasswordRequest {
  email: string;
}

export interface ResetPasswordRequest {
  token: string;
  new_password: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface MagicLinkRequest {
  email: string;
  redirect_url?: string;
}

export interface UserUpdateRequest {
  first_name?: string;
  last_name?: string;
  given_name?: string; // Alias for first_name
  family_name?: string; // Alias for last_name
  display_name?: string;
  bio?: string;
  phone_number?: string;
  timezone?: string;
  locale?: string;
  /**
   * The person's own answer: exactly 'tu' or 'usted'. Omit to leave it as it
   * is; it cannot be cleared (the API refuses `null` with 422).
   */
  spanish_formality?: SpanishFormality;
  user_metadata?: Record<string, any>;
}

export interface OrganizationCreateRequest {
  name: string;
  slug: string;
  description?: string;
  billing_email?: string;
}

export interface OrganizationUpdateRequest {
  name?: string;
  description?: string;
  logo_url?: string;
  billing_email?: string;
  settings?: Record<string, any>;
}

export interface OrganizationInviteRequest {
  email: string;
  role: OrganizationRole;
  permissions?: string[];
  message?: string;
}

export interface WebhookEndpointCreateRequest {
  url: string;
  events: WebhookEventType[];
  description?: string;
  headers?: Record<string, string>;
}

export interface WebhookEndpointUpdateRequest {
  url?: string;
  events?: WebhookEventType[];
  is_active?: boolean;
  description?: string;
  headers?: Record<string, string>;
}

export interface MFAEnableRequest {
  password: string;
}

export interface MFAVerifyRequest {
  code: string;
}

export interface MFADisableRequest {
  password: string;
  code?: string;
}

// Response Types

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: 'bearer';
  expires_in: number;
}

// Alias for backward compatibility
export type TokenPair = TokenResponse;

// API Response interfaces (what comes from the server)
// Note: The Janua API returns tokens nested under 'tokens', but we also support
// flat structure for backwards compatibility with some endpoints
export interface AuthApiResponse {
  user: User;
  // Nested token structure (what /api/v1/auth/login actually returns)
  tokens?: TokenResponse;
  // Flat token structure (for backwards compatibility)
  access_token?: string;
  refresh_token?: string;
  expires_in?: number;
  token_type?: 'bearer';
  // MFA challenge fields — when the user has a second factor configured, the
  // sign-in endpoints (/signin, /login, /magic-link/verify) return no tokens and
  // instead set mfa_required=true plus a short-lived mfa_token. The caller must
  // then complete verifyMfaChallenge(mfa_token, code) to obtain real tokens.
  // (apps/api/app/routers/v1/auth.py:451-452, SignInResponse at :148-152)
  mfa_required?: boolean;
  mfa_token?: string;
}

// Client Response interfaces (what the SDK returns)
export interface AuthResponse {
  user: User;
  // Absent on an MFA challenge (mfa_required=true) — the tokens are only issued
  // after verifyMfaChallenge completes the second factor.
  tokens?: TokenResponse;
  /** True when a second factor is required before tokens are issued. */
  mfa_required?: boolean;
  /**
   * Short-lived (5min) challenge token to pass to verifyMfaChallenge together
   * with the user's TOTP or backup code. Only present when mfa_required is true.
   */
  mfa_token?: string;
}

export interface MFAEnableResponse {
  secret: string;
  qr_code: string;
  backup_codes: string[];
  provisioning_uri: string;
}

export interface MFAStatusResponse {
  enabled: boolean;
  verified: boolean;
  backup_codes_remaining: number;
  last_used_at?: ISODateString;
}

export interface MFABackupCodesResponse {
  backup_codes: string[];
  generated_at: ISODateString;
}

export interface OAuthProvidersResponse {
  providers: Array<{
    provider: string;
    name: string;
    enabled: boolean;
  }>;
}

export interface LinkedAccountsResponse {
  oauth_accounts: Array<{
    provider: string;
    name: string;
    linked: boolean;
    enabled: boolean;
    provider_email?: string;
    linked_at?: ISODateString;
    last_updated?: ISODateString;
  }>;
  auth_methods: {
    password: boolean;
    mfa_enabled: boolean;
    passkeys_count: number;
  };
  total_linked: number;
}

export interface AdminStatsResponse {
  total_users: number;
  active_users: number;
  suspended_users: number;
  deleted_users: number;
  total_organizations: number;
  total_sessions: number;
  active_sessions: number;
  mfa_enabled_users: number;
  oauth_accounts: number;
  passkeys_registered: number;
  users_last_24h: number;
  sessions_last_24h: number;
}

export interface SystemHealthResponse {
  status: string;
  database: string;
  cache: string;
  storage: string;
  email: string;
  uptime: number;
  version: string;
  environment: string;
}

// Pagination
export interface PaginationParams {
  page?: number;
  per_page?: number;
}

export interface PaginatedResponse<T> {
  data: T[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
}

// Search and Filter Types
export interface UserListParams extends PaginationParams {
  search?: string;
  status?: UserStatus;
}

export interface OrganizationListParams extends PaginationParams {
  search?: string;
  billing_plan?: string;
}

export interface SessionListParams extends PaginationParams {
  active_only?: boolean;
}

// Error Types
export interface ApiError {
  error: string;
  message: string;
  details?: Record<string, any>;
  status_code: number;
}

// SDK Configuration
export interface JanuaConfig {
  // GraphQL configuration
  graphqlUrl?: string
  graphqlWsUrl?: string

  // WebSocket configuration
  wsUrl?: string
  wsReconnect?: boolean
  wsReconnectInterval?: number
  wsReconnectAttempts?: number
  wsHeartbeatInterval?: number
  /**
   * Connect the WebSocket from the constructor. Unset: only in a browser
   * (a socket opened per server render would never close). `true`: always,
   * e.g. a long-lived Node process. `false`: never; call `client.ws.connect()`.
   */
  wsAutoConnect?: boolean

  // Existing configuration
  baseURL: string;
  apiKey?: string;
  audience?: string;
  issuer?: string;
  timeout?: number;
  retryAttempts?: number;
  retryDelay?: number;
  environment?: Environment;
  debug?: boolean;
  /**
   * Check every minute, in a browser, whether the access token is about to
   * expire and refresh it (default `true`). The check never runs without a
   * browser `window`, so server-rendered clients hold no timers; servers
   * refresh on demand when a request returns 401. Stop it with
   * `client.stopAutoRefresh()` or `client.destroy()`.
   */
  autoRefreshTokens?: boolean;
  /** Skip remote getCurrentUser() calls — use when auth is managed server-side (e.g. httpOnly cookies) */
  skipRemoteAuth?: boolean;
  tokenStorage?: 'localStorage' | 'sessionStorage' | 'memory' | 'custom';
  customStorage?: {
    getItem: (key: string) => string | null | Promise<string | null>;
    setItem: (key: string, value: string) => void | Promise<void>;
    removeItem: (key: string) => void | Promise<void>;
  };
}

// HTTP Client Types
export interface RequestConfig {
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  url: string;
  data?: unknown;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  params?: Record<string, any>;
  headers?: Record<string, string>;
  timeout?: number;
  skipAuth?: boolean;
}

/** Full HTTP response with all metadata */
export interface HttpResponseFull<T = unknown> {
  data: T;
  status: number;
  statusText: string;
  headers: Record<string, string>;
}

/** HTTP response - status/headers optional for backward compatibility with test mocks */
export interface HttpResponse<T = unknown> {
  data: T;
  status?: number;
  statusText?: string;
  headers?: Record<string, string>;
}

// Token Storage
export interface TokenData {
  access_token: string;
  refresh_token: string;
  expires_at: number;
}

// Event Types for SDK
export interface SdkEventMap {
  'token:refreshed': { tokens: TokenResponse };
  'token:expired': {};
  'auth:signedIn': { user: User };
  'auth:signedOut': {};
  'auth:error': { error: unknown; message?: string };
  'error': { error: unknown };
  // Backward compatibility aliases
  'signIn': { user: User };
  'signOut': {};
  'tokenRefreshed': { tokens: TokenResponse };
  'authError': { error: unknown; message?: string };
}

export type SdkEventType = keyof SdkEventMap;
export type SdkEventHandler<T extends SdkEventType> = (data: SdkEventMap[T]) => void;

// Rate Limiting
export interface RateLimitInfo {
  limit: number;
  remaining: number;
  reset: number;
  retry_after?: number;
}

// Parameter type aliases for backward compatibility
export type SignUpParams = SignUpRequest;
export type SignInParams = SignInRequest;
export type MFAParams = {
  challenge_id: string;
  code: string;
  method: string;
};
export type OAuthParams = {
  provider: string;
  redirect_uri: string;
};
