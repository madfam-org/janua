export interface PlanDetails {
  id: 'community' | 'pro' | 'business' | 'enterprise'
  name: string
  price: string
  period: string
  description: string
  /** Shown under the price: how it is charged or offered. */
  note?: string
  features: string[]
  limitations: string[]
  highlighted: boolean
  badge?: string
}

/**
 * What each plan costs and includes, as janua.dev publishes it in
 * apps/website/components/sections/pricing.tsx. Change both together:
 * billing-plans.test.ts fails when they differ.
 */
export const plans: PlanDetails[] = [
  {
    id: 'community',
    name: 'Community',
    price: 'Free',
    period: 'forever',
    description: 'Perfect for side projects and MVPs',
    features: [
      '2,000 monthly active users',
      'Passkey authentication',
      'Email + password auth',
      'Session management',
      'Community support',
      'Single region',
    ],
    limitations: ['No SLA', 'No custom domains', 'No SSO/SAML', 'No advanced MFA'],
    highlighted: false,
  },
  {
    id: 'pro',
    name: 'Pro',
    price: '$29',
    period: '/month',
    description: 'Managed hosting for growing startups and teams',
    note: 'Charged in MXN with IVA at checkout.',
    features: [
      'Up to 10,000 MAU (flat, fair use)',
      'Everything in Community',
      'Social logins (OAuth)',
      'Organizations & RBAC',
      'Webhooks & events',
      'Email support',
      'Best-effort uptime (SLA available with Enterprise)',
      'Custom domain',
      'Advanced MFA (TOTP)',
      'Audit logs (30 days)',
    ],
    limitations: ['No SSO/SAML', 'No SCIM', 'No custom contracts'],
    highlighted: true,
    badge: 'Most Popular',
  },
  {
    id: 'business',
    name: 'Business',
    price: '$149',
    period: '/month',
    description: 'SSO/SAML for compliance-driven teams',
    note: 'Early access via our design-partner program.',
    features: [
      'Everything in Pro',
      'SSO/SAML',
      'Advanced security policies',
      'Priority support',
      'Best-effort uptime (SLA available with Enterprise)',
      'Audit logs (90 days)',
      'Custom JWT claims',
      'IP allowlisting',
      'Rate limiting controls',
    ],
    limitations: ['No SCIM', 'No custom contracts', 'No dedicated support'],
    highlighted: false,
  },
  {
    id: 'enterprise',
    name: 'Enterprise',
    price: 'Custom',
    period: '',
    description: 'For enterprises with custom needs',
    features: [
      'Unlimited MAU',
      'Everything in Business',
      'SCIM provisioning',
      'Custom contracts & SLAs',
      'Dedicated support',
      'Uptime SLA negotiated per contract',
      'Audit logs (unlimited)',
      'Custom integrations',
      'Security reviews',
      'MSA & BAA available',
      'White-glove onboarding',
    ],
    limitations: [],
    highlighted: false,
    badge: 'Contact Sales',
  },
]

/**
 * Plans sold through a conversation, not a checkout.
 *
 * Dhanam's catalog sells janua only as `pro` (plus the free `open_source`).
 * janua.dev has no MX record, so the old `mailto:sales@janua.dev` could not
 * receive mail either. Both plans go to the MADFAM discovery-call booking (the
 * same fallback Dhanam's hosted checkout uses), tagged with the product.
 */
export const SALES_CONTACT_URL = 'https://kalya.app/madfam?product=janua'

const CONTACT_SALES_PLAN_IDS: ReadonlySet<string> = new Set(['business', 'enterprise'])

export function isContactSalesPlan(planId: string): boolean {
  return CONTACT_SALES_PLAN_IDS.has(planId)
}

/**
 * Dhanam, MADFAM's billing service, takes the payments and keeps the history,
 * the payment method and the cancellation. Its billing page needs a sign-in,
 * and its payment portal opens only for the person who bought the plan.
 */
export const DHANAM_BILLING_URL = 'https://app.dhan.am/billing'

export type OrganizationPlan = 'community' | 'pro' | 'custom'

/**
 * The plan behind the `janua_tier` an organization carries. Undefined means the
 * API did not say, which is not the same as the free plan.
 */
export function planFromTier(tier: string | null | undefined): OrganizationPlan | undefined {
  if (tier === undefined) return undefined
  if (tier === null || tier === 'essentials') return 'community'
  return tier === 'pro' ? 'pro' : 'custom'
}
