/**
 * Typed API wrappers for endpoints without dedicated SDK methods.
 *
 * Uses januaClient.http (HttpClient) which handles auth tokens,
 * refresh, retry, and rate limiting automatically.
 */

import { januaClient } from './janua-client'

// ─── Policies ───────────────────────────────────────────────────────────────

/** A policy as the API returns it (`PolicyResponse`). */
export interface Policy {
  id: string
  organization_id: string | null
  name: string
  description: string | null
  effect: 'allow' | 'deny'
  enabled: boolean
  target_type: 'user' | 'role' | 'organization' | 'global' | null
  resource_type: string | null
  /** A wildcard pattern such as `documents:*`. Null applies to every resource. */
  resource_pattern: string | null
  /** Exact action names. An empty list applies to every action. */
  actions: string[]
  conditions: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface PolicyInput {
  name: string
  description: string | null
  effect: 'allow' | 'deny'
  resource_pattern: string | null
  actions: string[]
  conditions: Record<string, unknown>
}

export interface PolicyEvaluateRequest {
  resource_type: string
  resource_id?: string
  action: string
  context?: Record<string, unknown>
}

export interface PolicyEvaluation {
  allowed: boolean
  /** Ids of the policies that matched. */
  matched_policies: string[]
  denied_by: string | null
  reason: string | null
}

// The API serves collections with a trailing slash. Without it, it redirects
// to an address the browser blocks, and the call fails.
export async function listPolicies(): Promise<Policy[]> {
  const response = await januaClient.http.get<Policy[]>('/api/v1/policies/')
  return response.data
}

/**
 * Create a policy for a whole organization. The API applies a policy only when
 * it has a target, so one created without `target_type` never takes effect.
 */
export async function createPolicy(data: PolicyInput & { organization_id: string }): Promise<Policy> {
  const response = await januaClient.http.post<Policy>('/api/v1/policies/', {
    ...data,
    target_type: 'organization',
  })
  return response.data
}

export async function updatePolicy(id: string, data: Partial<PolicyInput>): Promise<Policy> {
  const response = await januaClient.http.patch<Policy>(`/api/v1/policies/${id}`, data)
  return response.data
}

export async function deletePolicy(id: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/policies/${id}`)
  return response.data
}

export async function evaluatePolicy(data: PolicyEvaluateRequest): Promise<PolicyEvaluation> {
  const response = await januaClient.http.post<PolicyEvaluation>('/api/v1/policies/evaluate', data)
  return response.data
}

// ─── OAuth Clients ──────────────────────────────────────────────────────────

export interface OAuthClient {
  id: string
  client_id: string
  name: string
  description: string | null
  redirect_uris: string[]
  allowed_scopes: string[]
  grant_types: string[]
  audience: string | null
  logo_url: string | null
  website_url: string | null
  is_active: boolean
  is_confidential: boolean
  created_at: string
  updated_at: string
}

export interface OAuthClientDetailResponse extends OAuthClient {
  client_secret?: string | null
  last_used_at?: string | null
  organization_id?: string | null
}

export interface OAuthClientListResponse {
  clients: OAuthClient[]
  total: number
  page: number
  per_page: number
}

export interface OAuthClientCreateRequest {
  name: string
  redirect_uris: string[]
  grant_types?: string[]
  allowed_scopes?: string[]
  audience?: string
  description?: string
  logo_url?: string | null
  website_url?: string | null
  is_confidential?: boolean
}

export interface OAuthClientRotateResponse {
  client_id: string
  client_secret: string
  rotated_at: string
  grace_period_hours: number
  old_secrets_expire_at: string
  message: string
}

export interface OAuthClientSecretInfo {
  id: string
  prefix: string
  is_primary: boolean
  created_at: string
  expires_at: string | null
  revoked_at: string | null
  last_used_at: string | null
  is_valid: boolean
}

export interface OAuthClientSecretStatusResponse {
  client_id: string
  active_count: number
  total_count: number
  has_primary: boolean
  primary_created_at: string | null
  primary_age_days: number | null
  rotation_recommended: boolean
  max_age_days: number
  secrets: OAuthClientSecretInfo[]
}

export async function listOAuthClients(params?: { page?: number; per_page?: number }): Promise<OAuthClientListResponse> {
  const query = new URLSearchParams()
  if (params?.page) query.set('page', String(params.page))
  if (params?.per_page) query.set('per_page', String(params.per_page))
  const qs = query.toString() ? `?${query.toString()}` : ''
  const response = await januaClient.http.get<OAuthClientListResponse>(`/api/v1/oauth/clients${qs}`)
  return response.data
}

export async function getOAuthClient(id: string): Promise<OAuthClientDetailResponse> {
  const response = await januaClient.http.get<OAuthClientDetailResponse>(`/api/v1/oauth/clients/${id}`)
  return response.data
}

export async function createOAuthClient(data: OAuthClientCreateRequest): Promise<OAuthClientDetailResponse> {
  const response = await januaClient.http.post<OAuthClientDetailResponse>('/api/v1/oauth/clients', data)
  return response.data
}

export async function updateOAuthClient(id: string, data: Partial<OAuthClientCreateRequest> & { is_active?: boolean }): Promise<OAuthClientDetailResponse> {
  const response = await januaClient.http.patch<OAuthClientDetailResponse>(`/api/v1/oauth/clients/${id}`, data)
  return response.data
}

export async function deleteOAuthClient(id: string): Promise<void> {
  await januaClient.http.delete(`/api/v1/oauth/clients/${id}`)
}

export async function rotateClientSecret(id: string, gracePeriodHours?: number): Promise<OAuthClientRotateResponse> {
  const body = gracePeriodHours !== undefined ? { grace_period_hours: gracePeriodHours } : undefined
  const response = await januaClient.http.post<OAuthClientRotateResponse>(`/api/v1/oauth/clients/${id}/rotate`, body)
  return response.data
}

export async function getOAuthClientSecretStatus(id: string): Promise<OAuthClientSecretStatusResponse> {
  const response = await januaClient.http.get<OAuthClientSecretStatusResponse>(`/api/v1/oauth/clients/${id}/secrets`)
  return response.data
}

export async function revokeClientSecret(id: string, secretId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/oauth/clients/${id}/secrets/revoke`, { secret_id: secretId })
  return response.data
}

export async function revokeAllOldSecrets(id: string): Promise<{ message: string; revoked_count: number }> {
  const response = await januaClient.http.post<{ message: string; revoked_count: number }>(`/api/v1/oauth/clients/${id}/secrets/revoke-all-old`)
  return response.data
}

// ─── Billing ────────────────────────────────────────────────────────────────

export interface BillingPlan {
  id: string
  name: string
  price: number
  interval: string
  features: string[]
}

export interface BillingCurrent {
  plan: BillingPlan
  status: string
  current_period_end: string
  usage: Record<string, unknown>
}

export interface Invoice {
  id: string
  amount: number
  status: string
  created_at: string
  pdf_url?: string
}

export interface PaymentMethod {
  id: string
  type: string
  last4?: string
  brand?: string
  is_default: boolean
}

export async function getBillingCurrent(): Promise<BillingCurrent> {
  const response = await januaClient.http.get<BillingCurrent>('/api/v1/billing/current')
  return response.data
}

export async function getBillingPlans(): Promise<BillingPlan[]> {
  const response = await januaClient.http.get<BillingPlan[]>('/api/v1/billing/plans')
  return response.data
}

export async function getInvoices(): Promise<Invoice[]> {
  const response = await januaClient.http.get<Invoice[]>('/api/v1/billing/invoices')
  return response.data
}

export async function getPaymentMethods(): Promise<PaymentMethod[]> {
  const response = await januaClient.http.get<PaymentMethod[]>('/api/v1/billing/payment-methods')
  return response.data
}

/**
 * Full request contract for POST /api/v1/checkout/dhanam
 * (apps/api/app/routers/v1/checkout_dhanam.py → CreateCheckoutRequest).
 * All four fields are required — omitting any of them is a 422.
 */
export interface CreateCheckoutRequest {
  plan_id: string
  organization_id: string
  success_url: string
  cancel_url: string
}

/** Response contract (CheckoutSessionResponse). */
export interface CheckoutSessionResponse {
  checkout_url: string
  session_id: string
  customer_id: string | null
  provider: string
  organization_id: string
  plan_id: string
  product: string
  janua_tier: string
}

export async function createCheckout(data: CreateCheckoutRequest): Promise<CheckoutSessionResponse> {
  const response = await januaClient.http.post<CheckoutSessionResponse>('/api/v1/checkout/dhanam', data)
  return response.data
}

// ─── Email Templates ────────────────────────────────────────────────────────

export interface EmailTemplate {
  id: string
  name: string
  subject: string
  body_html: string
  body_text?: string
  variables: string[]
  is_custom: boolean
  updated_at: string
}

export async function listEmailTemplates(): Promise<EmailTemplate[]> {
  const response = await januaClient.http.get<EmailTemplate[]>('/api/v1/email/templates')
  return response.data
}

export async function updateEmailTemplate(id: string, data: Partial<EmailTemplate>): Promise<EmailTemplate> {
  const response = await januaClient.http.put<EmailTemplate>(`/api/v1/email/templates/${id}`, data)
  return response.data
}

export async function resetEmailTemplate(id: string): Promise<EmailTemplate> {
  const response = await januaClient.http.post<EmailTemplate>(`/api/v1/email/templates/${id}/reset`)
  return response.data
}

export async function previewEmailTemplate(id: string): Promise<{ html: string }> {
  const response = await januaClient.http.get<{ html: string }>(`/api/v1/email/templates/${id}/preview`)
  return response.data
}

// ─── System Settings ────────────────────────────────────────────────────────

export interface CorsOrigin {
  id: string
  origin: string
  created_at: string
}

export async function getCorsOrigins(): Promise<CorsOrigin[]> {
  const response = await januaClient.http.get<CorsOrigin[]>('/api/v1/admin/settings/cors')
  return response.data
}

export async function addCorsOrigin(data: { origin: string }): Promise<CorsOrigin> {
  const response = await januaClient.http.post<CorsOrigin>('/api/v1/admin/settings/cors', data)
  return response.data
}

export async function deleteCorsOrigin(originId: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/admin/settings/cors/${originId}`)
  return response.data
}

export async function getSystemSettings(): Promise<Record<string, unknown>> {
  const response = await januaClient.http.get<Record<string, unknown>>('/api/v1/admin/settings')
  return response.data
}

export async function updateSystemSetting(key: string, data: unknown): Promise<{ message: string }> {
  const response = await januaClient.http.put<{ message: string }>(`/api/v1/admin/settings/${key}`, data)
  return response.data
}

// ─── Roles ──────────────────────────────────────────────────────────────────

export interface Role {
  id: string
  name: string
  description?: string
  permissions: string[]
  is_system: boolean
  created_at: string
  updated_at: string
}

export interface Permission {
  id: string
  name: string
  description?: string
  category: string
}

export async function listRoles(): Promise<Role[]> {
  const response = await januaClient.http.get<Role[]>('/api/v1/roles')
  return response.data
}

export async function listSystemRoles(): Promise<Role[]> {
  const response = await januaClient.http.get<Role[]>('/api/v1/roles/system')
  return response.data
}

export async function listPermissions(): Promise<Permission[]> {
  const response = await januaClient.http.get<Permission[]>('/api/v1/roles/permissions')
  return response.data
}

export async function createRole(data: { name: string; description?: string; permissions: string[] }): Promise<Role> {
  const response = await januaClient.http.post<Role>('/api/v1/roles', data)
  return response.data
}

export async function updateRole(id: string, data: Partial<{ name: string; description: string; permissions: string[] }>): Promise<Role> {
  const response = await januaClient.http.put<Role>(`/api/v1/roles/${id}`, data)
  return response.data
}

export async function deleteRole(id: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/roles/${id}`)
  return response.data
}

// ─── API Keys ───────────────────────────────────────────────────────────────

export interface ApiKey {
  id: string
  name: string
  key_prefix: string
  permissions: string[]
  expires_at?: string
  last_used_at?: string
  created_at: string
  is_active: boolean
}

export async function listApiKeys(): Promise<ApiKey[]> {
  const response = await januaClient.http.get<ApiKey[]>('/api/v1/api-keys')
  return response.data
}

export async function createApiKey(data: { name: string; permissions?: string[]; expires_in_days?: number }): Promise<ApiKey & { key: string }> {
  const response = await januaClient.http.post<ApiKey & { key: string }>('/api/v1/api-keys', data)
  return response.data
}

export async function revokeApiKey(id: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/api-keys/${id}`)
  return response.data
}

// ─── Alerts ─────────────────────────────────────────────────────────────────

export interface Alert {
  id: string
  type: string
  severity: string
  message: string
  acknowledged: boolean
  resolved: boolean
  created_at: string
}

export interface AlertChannel {
  id: string
  name: string
  type: string
  config: Record<string, unknown>
  is_active: boolean
}

export interface AlertRule {
  id: string
  name: string
  condition: string
  threshold: number
  channel_id: string
  is_active: boolean
  created_at: string
}

export async function getActiveAlerts(): Promise<Alert[]> {
  const response = await januaClient.http.get<Alert[]>('/api/v1/alerts/active')
  return response.data
}

export async function getAlertChannels(): Promise<AlertChannel[]> {
  const response = await januaClient.http.get<AlertChannel[]>('/api/v1/alerts/channels')
  return response.data
}

export async function getAlertRules(): Promise<AlertRule[]> {
  const response = await januaClient.http.get<AlertRule[]>('/api/v1/alerts/rules')
  return response.data
}

export async function createChannel(data: Partial<AlertChannel>): Promise<AlertChannel> {
  const response = await januaClient.http.post<AlertChannel>('/api/v1/alerts/channels', data)
  return response.data
}

export async function deleteChannel(channelId: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/alerts/channels/${channelId}`)
  return response.data
}

export async function createRule(data: Partial<AlertRule>): Promise<AlertRule> {
  const response = await januaClient.http.post<AlertRule>('/api/v1/alerts/rules', data)
  return response.data
}

export async function updateRule(ruleId: string, data: Partial<AlertRule>): Promise<AlertRule> {
  const response = await januaClient.http.put<AlertRule>(`/api/v1/alerts/rules/${ruleId}`, data)
  return response.data
}

export async function toggleRule(ruleId: string, isActive: boolean): Promise<AlertRule> {
  const response = await januaClient.http.patch<AlertRule>(`/api/v1/alerts/rules/${ruleId}`, { is_active: isActive })
  return response.data
}

export async function deleteRule(ruleId: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/alerts/rules/${ruleId}`)
  return response.data
}

export async function acknowledgeAlert(alertId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/alerts/${alertId}/acknowledge`)
  return response.data
}

export async function resolveAlert(alertId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/alerts/${alertId}/resolve`)
  return response.data
}

// ─── Branding ───────────────────────────────────────────────────────────────

export interface Branding {
  logo_url?: string
  primary_color?: string
  accent_color?: string
  company_name?: string
  custom_css?: string
}

export interface CustomDomain {
  id: string
  domain: string
  status: 'pending' | 'verified' | 'failed'
  verified_at?: string
  created_at: string
}

export async function getBranding(orgId: string): Promise<Branding> {
  const response = await januaClient.http.get<Branding>(`/api/v1/white-label/branding/${orgId}`)
  return response.data
}

export async function updateBranding(orgId: string, data: Partial<Branding>): Promise<Branding> {
  const response = await januaClient.http.put<Branding>(`/api/v1/white-label/branding/${orgId}`, data)
  return response.data
}

export async function getDomains(orgId: string): Promise<CustomDomain[]> {
  const response = await januaClient.http.get<CustomDomain[]>(`/api/v1/white-label/domains/${orgId}`)
  return response.data
}

export async function addDomain(data: { domain: string; organization_id: string }): Promise<CustomDomain> {
  const response = await januaClient.http.post<CustomDomain>('/api/v1/white-label/domains', data)
  return response.data
}

export async function verifyDomain(domainId: string): Promise<CustomDomain> {
  const response = await januaClient.http.post<CustomDomain>(`/api/v1/white-label/domains/${domainId}/verify`)
  return response.data
}

// ─── Audit Logs ─────────────────────────────────────────────────────────────

export interface AuditLog {
  id: string
  user_id?: string
  user_email?: string
  action: string
  resource_type?: string
  resource_id?: string
  details: Record<string, unknown>
  ip_address?: string
  user_agent?: string
  created_at: string
}

export interface AuditStats {
  total: number
  by_action: Record<string, number>
  by_user: Record<string, number>
}

export async function listAuditLogs(params?: Record<string, string>): Promise<AuditLog[]> {
  const queryString = params ? '?' + new URLSearchParams(params).toString() : ''
  const response = await januaClient.http.get<AuditLog[]>(`/api/v1/audit-logs/${queryString}`)
  return response.data
}

export async function getAuditStats(): Promise<AuditStats> {
  const response = await januaClient.http.get<AuditStats>('/api/v1/audit-logs/stats')
  return response.data
}

export async function listAuditActions(): Promise<string[]> {
  const response = await januaClient.http.get<{ actions: string[] }>('/api/v1/audit-logs/actions/list')
  return response.data.actions
}

export async function exportAuditLogs(params?: Record<string, string>): Promise<Blob> {
  const response = await januaClient.http.post<Blob>('/api/v1/audit-logs/export', params)
  return response.data
}

// ─── Compliance ─────────────────────────────────────────────────────────────

export type DataRequestType =
  | 'access'
  | 'erasure'
  | 'rectification'
  | 'restriction'
  | 'portability'
  | 'objection'

/** The answer to a new data request. The API has no list of past ones. */
export interface DataRequest {
  request_id: string
  request_type: DataRequestType
  status: string
  received_at: string
  response_due_date: string
}

export interface Consent {
  id: string
  consent_type: string
  purpose: string
  status: 'given' | 'withdrawn' | 'expired' | 'pending'
  legal_basis: string
  given_at: string | null
  withdrawn_at: string | null
}

export interface PrivacySettings {
  email_marketing: boolean
  email_product_updates: boolean
  email_security_alerts: boolean
  analytics_tracking: boolean
  personalization: boolean
  third_party_sharing: boolean
  profile_visibility: string
}

/** Compliance answers carry their content under `data`, next to a message. */
interface ComplianceAnswer<T> {
  success: boolean
  message: string
  data: T
}

export async function createDataRequest(data: {
  request_type: DataRequestType
  description?: string
}): Promise<DataRequest> {
  const response = await januaClient.http.post<ComplianceAnswer<DataRequest>>(
    '/api/v1/compliance/data-subject-request',
    data
  )
  return response.data.data
}

/** The personal data an access request asked for. */
export async function getRequestedData(requestId: string): Promise<Record<string, unknown>> {
  const response = await januaClient.http.get<ComplianceAnswer<Record<string, unknown>>>(
    `/api/v1/compliance/data-subject-request/${requestId}/data`
  )
  return response.data.data
}

export async function getConsents(): Promise<Consent[]> {
  const response = await januaClient.http.get<ComplianceAnswer<{ consents: Consent[] }>>(
    '/api/v1/compliance/consent?include_withdrawn=true'
  )
  return response.data.data.consents
}

export async function withdrawConsent(
  consent: Pick<Consent, 'consent_type' | 'purpose'>
): Promise<void> {
  await januaClient.http.post('/api/v1/compliance/consent/withdraw', {
    consent_type: consent.consent_type,
    purpose: consent.purpose,
  })
}

export async function getPrivacySettings(): Promise<PrivacySettings> {
  const response = await januaClient.http.get<
    ComplianceAnswer<{ privacy_settings: PrivacySettings }>
  >('/api/v1/compliance/privacy-settings')
  return response.data.data.privacy_settings
}

export async function updatePrivacySettings(settings: PrivacySettings): Promise<void> {
  await januaClient.http.put('/api/v1/compliance/privacy-settings', settings)
}

// ─── User Actions ───────────────────────────────────────────────────────────

export async function suspendUser(userId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/users/${userId}/suspend`)
  return response.data
}

export async function reactivateUser(userId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/users/${userId}/reactivate`)
  return response.data
}

export async function banUser(userId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/users/${userId}/ban`)
  return response.data
}

export async function unbanUser(userId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/users/${userId}/unban`)
  return response.data
}

export async function unlockUser(userId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/admin/users/${userId}/unlock`)
  return response.data
}

export async function resetPassword(userId: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/users/${userId}/reset-password`)
  return response.data
}

export async function deleteUser(userId: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/admin/users/${userId}`)
  return response.data
}

// ─── Devices ────────────────────────────────────────────────────────────────

/** A trusted device as the API returns it (`TrustedDeviceResponse`). */
export interface TrustedDevice {
  id: string
  device_name: string
  last_ip_address: string | null
  last_location: string | null
  last_used_at: string | null
  created_at: string
  is_current_device: boolean
}

export async function listDevices(): Promise<TrustedDevice[]> {
  const response = await januaClient.http.get<{ trusted_devices: TrustedDevice[] }>('/api/v1/devices/')
  return response.data.trusted_devices
}

export async function trustDevice(data: { device_id?: string }): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>('/api/v1/devices/trust', data)
  return response.data
}

export async function revokeDevice(deviceId: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/devices/trusted/${deviceId}`)
  return response.data
}

// ─── Passkeys ───────────────────────────────────────────────────────────────

/** A passkey as the API returns it (`PasskeyResponse`). */
export interface PasskeyInfo {
  id: string
  name: string | null
  created_at: string
  last_used_at: string | null
}

export async function listPasskeys(): Promise<PasskeyInfo[]> {
  const response = await januaClient.http.get<PasskeyInfo[]>('/api/v1/passkeys/')
  return response.data
}

export async function deletePasskey(passkeyId: string): Promise<{ message: string }> {
  const response = await januaClient.http.delete<{ message: string }>(`/api/v1/passkeys/${passkeyId}`)
  return response.data
}

/**
 * Register a passkey for the signed-in user: registration options, the browser
 * ceremony (`navigator.credentials.create`) and verification, all through the
 * SDK's WebAuthn helper.
 *
 * The API sends and expects WebAuthn binary values as base64url; the helper
 * converts them with the SDK's base64url <-> ArrayBuffer functions. The
 * dashboard used to do this itself with `atob`/`btoa` (standard base64), which
 * throws on most base64url values, posted the options request without a body
 * and the verification without its `credential` wrapper (both 422).
 */
export async function registerPasskey(name: string): Promise<void> {
  await januaClient.registerPasskey(name)
}

// ─── MFA ────────────────────────────────────────────────────────────────────

export interface MfaStatus {
  enabled: boolean
  method?: string
  backup_codes_remaining?: number
}

export async function getMfaStatus(): Promise<MfaStatus> {
  const response = await januaClient.http.get<MfaStatus>('/api/v1/mfa/status')
  return response.data
}

export async function enableMfa(data: { password: string }): Promise<{ qr_code: string; secret: string; backup_codes: string[] }> {
  const response = await januaClient.http.post<{ qr_code: string; secret: string; backup_codes: string[] }>('/api/v1/mfa/enable', data)
  return response.data
}

export async function verifyMfa(data: { code: string }): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>('/api/v1/mfa/verify', data)
  return response.data
}

export async function disableMfa(data: { password: string; code: string }): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>('/api/v1/mfa/disable', data)
  return response.data
}

export async function regenerateBackupCodes(data: { password: string }): Promise<{ backup_codes: string[] }> {
  const response = await januaClient.http.post<{ backup_codes: string[] }>('/api/v1/mfa/backup-codes/regenerate', data)
  return response.data
}

// ─── Profile ────────────────────────────────────────────────────────────────

export async function updateProfile(data: Record<string, unknown>): Promise<Record<string, unknown>> {
  const response = await januaClient.http.patch<Record<string, unknown>>('/api/v1/users/me', data)
  return response.data
}

export async function changePassword(data: { current_password: string; new_password: string }): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>('/api/v1/auth/change-password', data)
  return response.data
}

// ─── User Detail (admin) ───────────────────────────────────────────────────

export async function getUserDetail(userId: string): Promise<Record<string, unknown>> {
  const response = await januaClient.http.get<Record<string, unknown>>(`/api/v1/users/${userId}`)
  return response.data
}

export async function getUserSessions(userId: string): Promise<unknown[]> {
  const response = await januaClient.http.get<unknown[]>(`/api/v1/admin/users/${userId}/sessions`)
  return response.data
}

export async function getUserOrganizations(userId: string): Promise<unknown[]> {
  const response = await januaClient.http.get<unknown[]>(`/api/v1/admin/users/${userId}/organizations`)
  return response.data
}

// ─── SCIM (additional wrappers for pages not using SDK) ─────────────────────

export async function getScimConfig(orgId: string): Promise<Record<string, unknown>> {
  const response = await januaClient.http.get<Record<string, unknown>>(`/api/v1/organizations/${orgId}/scim/config`)
  return response.data
}

export async function createScimConfig(orgId: string, data: Record<string, unknown>): Promise<Record<string, unknown>> {
  const response = await januaClient.http.post<Record<string, unknown>>(`/api/v1/organizations/${orgId}/scim/config`, data)
  return response.data
}

export async function updateScimConfig(orgId: string, data: Record<string, unknown>): Promise<Record<string, unknown>> {
  const response = await januaClient.http.put<Record<string, unknown>>(`/api/v1/organizations/${orgId}/scim/config`, data)
  return response.data
}

export async function getScimStatus(orgId: string): Promise<Record<string, unknown>> {
  const response = await januaClient.http.get<Record<string, unknown>>(`/api/v1/organizations/${orgId}/scim/status`)
  return response.data
}

export async function regenerateScimToken(orgId: string): Promise<{ token: string }> {
  const response = await januaClient.http.post<{ token: string }>(`/api/v1/organizations/${orgId}/scim/config/token`)
  return response.data
}

// ─── Organizations ──────────────────────────────────────────────────────────

export interface MyOrganization {
  id: string
  name: string
}

/** The organizations the signed-in user belongs to. */
export async function listMyOrganizations(): Promise<MyOrganization[]> {
  const data = await januaClient.organizations.list({ per_page: 100 })
  return data.organizations
}

// ─── Invitations ────────────────────────────────────────────────────────────

export interface InvitationInfo {
  id: string
  email: string
  role: string
  status: string
  message?: string
  expires_at: string
  created_at: string
  accepted_at?: string
  invited_by?: string
  invited_by_email?: string
  invite_url?: string
  /** False when the API could not confirm that the email left. */
  email_sent?: boolean
}

export interface InvitationList {
  invitations: InvitationInfo[]
  total: number
  pending_count: number
  accepted_count: number
  expired_count: number
}

export async function fetchInvitations(): Promise<InvitationList> {
  const response = await januaClient.http.get<InvitationList>('/api/v1/invitations/')
  return response.data
}

/** Creates the invitation and emails it to `email`. */
export async function sendInvitation(data: { organization_id: string; email: string; role?: string; message?: string }): Promise<InvitationInfo> {
  const response = await januaClient.http.post<InvitationInfo>('/api/v1/invitations/', data)
  return response.data
}

export async function resendInvitation(id: string): Promise<{ message: string }> {
  const response = await januaClient.http.post<{ message: string }>(`/api/v1/invitations/${id}/resend`)
  return response.data
}

export async function revokeInvitation(id: string): Promise<void> {
  await januaClient.http.delete(`/api/v1/invitations/${id}`)
}
