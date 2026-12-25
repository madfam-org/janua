/**
 * Plans sold through a conversation, not a checkout.
 *
 * Dhanam's catalog sells janua only as `pro` (plus the free `open_source`).
 * A "scale" checkout used to resolve, through the webhook's legacy plan map,
 * to `dhanam_pro`, so it would have sold a Dhanam plan to a Janua buyer.
 * janua.dev has no MX record, so the old `mailto:sales@janua.dev` could not
 * receive mail either. Both plans go to the MADFAM discovery-call booking (the
 * same fallback Dhanam's hosted checkout uses), tagged with the product.
 */
export const SALES_CONTACT_URL = 'https://kalya.app/madfam?product=janua'

const CONTACT_SALES_PLAN_IDS: ReadonlySet<string> = new Set(['scale', 'enterprise'])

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
