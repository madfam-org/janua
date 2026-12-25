'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@janua/ui'
import { Button } from '@janua/ui'
import { Badge } from '@janua/ui'
import { Label } from '@janua/ui'
import Link from 'next/link'
import {
  ArrowLeft,
  CreditCard,
  Loader2,
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  Zap,
  Shield,
  Users,
  Building2,
  Check,
  Star,
} from 'lucide-react'
import { createCheckout, listMyOrganizations, type MyOrganization } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import {
  DHANAM_BILLING_URL,
  SALES_CONTACT_URL,
  isContactSalesPlan,
  planFromTier,
} from '@/lib/billing-plans'
import { leaveTo } from '@/lib/navigation'
import { LoadFailed } from '@/components/load-failed'

interface PlanDetails {
  id: 'community' | 'pro' | 'scale' | 'enterprise'
  name: string
  price: string
  period: string
  description: string
  features: string[]
  highlighted: boolean
  badge?: string
}

// Source of truth for prices and MAU caps:
//   apps/api/app/services/billing_service.py → PRICING_TIERS
// Community: free, 2,000 MAU
// Pro:       $29 / MX$499, 10,000 MAU (ratified internal-devops decisions/2026-07-11)
// Scale:     $299 / 5,980 MXN, 50,000 MAU
// Enterprise: custom
//
// If you change these, update PRICING_TIERS first and propagate. The
// marketing site (apps/website/components/sections/pricing.tsx) and
// comparison table are aligned to the same canonical values.
const plans: PlanDetails[] = [
  {
    id: 'community',
    name: 'Community',
    price: 'Free',
    period: 'forever',
    description: 'For personal projects and small teams getting started.',
    features: [
      'Up to 2,000 monthly active users',
      'Email/password authentication',
      'Social login (Google, GitHub)',
      'Basic MFA (TOTP)',
      'Community support',
      '1 organization',
    ],
    highlighted: false,
  },
  {
    id: 'pro',
    name: 'Pro',
    price: '$29',
    period: '/month',
    description: 'For growing teams that need more power and flexibility.',
    features: [
      'Up to 10,000 monthly active users',
      'All Community features',
      'SAML 2.0 SSO',
      'WebAuthn / Passkeys',
      'Custom branding',
      'Webhook events',
      'Priority email support',
      '5 organizations',
    ],
    highlighted: true,
    badge: 'Most Popular',
  },
  {
    id: 'scale',
    name: 'Scale',
    price: '$299',
    period: '/month',
    description: 'For scaling businesses with advanced security needs.',
    features: [
      'Up to 50,000 monthly active users',
      'All Pro features',
      'SCIM provisioning',
      'Advanced audit logs',
      'Custom password policies',
      'Rate limiting controls',
      'Dedicated support channel',
      'Unlimited organizations',
    ],
    highlighted: false,
  },
  {
    id: 'enterprise',
    name: 'Enterprise',
    price: 'Custom',
    period: '',
    description: 'For organizations with custom compliance and scale needs.',
    features: [
      'Unlimited monthly active users',
      'All Scale features',
      'Dedicated infrastructure',
      'SLA negotiated per contract',
      'SOC 2 compliance support (audit in progress)',
      'Custom integrations',
      'On-call engineering support',
      'Migration assistance',
    ],
    highlighted: false,
    badge: 'Contact Sales',
  },
]

const planIcons: Record<string, React.ReactNode> = {
  community: <Users className="size-5" />,
  pro: <Zap className="size-5" />,
  scale: <Shield className="size-5" />,
  enterprise: <Building2 className="size-5" />,
}

/** Mirrors the API's rule for POST /checkout/dhanam, which decides in the end. */
const BUYER_ROLES = ['owner', 'admin']

export default function BillingPage() {
  const { user } = useAuth()
  // Master-admin (self-hosted Janua deployment scope) — no plans/billing apply here.
  const isMasterAdmin = user?.is_admin === true
  const [organizations, setOrganizations] = useState<MyOrganization[] | null>(null)
  const [organizationId, setOrganizationId] = useState('')
  const [failed, setFailed] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [upgrading, setUpgrading] = useState(false)
  const organizationSelect = useRef<HTMLSelectElement>(null)
  const errorMessage = useRef<HTMLDivElement>(null)

  // On a phone the Upgrade button is far below the message about it.
  useEffect(() => {
    if (error) errorMessage.current?.scrollIntoView?.({ block: 'center' })
  }, [error])

  const load = useCallback(async () => {
    setFailed(false)
    try {
      const mine = await listMyOrganizations()
      setOrganizations(mine)
      // With several, none is chosen in advance: the plan is paid per organization.
      if (mine.length === 1) setOrganizationId(mine[0].id)
    } catch (err) {
      console.error('Failed to fetch organizations:', err)
      setFailed(true)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  // Handle return from Dhanam checkout (?checkout=success|cancelled)
  useEffect(() => {
    if (typeof window === 'undefined') return
    const checkoutState = new URLSearchParams(window.location.search).get('checkout')
    if (!checkoutState) return

    if (checkoutState === 'success') {
      setSuccess(
        'Checkout complete. Your plan will update once payment is confirmed. Reload this page in a minute to see it.'
      )
    } else if (checkoutState === 'cancelled') {
      setNotice('Checkout was cancelled. Your plan has not changed.')
    }

    // Drop the query param so a refresh does not re-show the notice
    window.history.replaceState(null, '', window.location.pathname)
  }, [])

  const organization = organizations?.find((o) => o.id === organizationId)
  const currentPlan = organization && planFromTier(organization.janua_tier)
  // The API is asked anyway when it did not send a role; it refuses with a reason.
  const mayBuy = !organization?.role || BUYER_ROLES.includes(organization.role)

  const handleUpgrade = async (planId: string) => {
    setError(null)
    setNotice(null)
    if (!organization) {
      setError('Choose the organization to upgrade first.')
      organizationSelect.current?.focus()
      return
    }

    setUpgrading(true)
    try {
      // The API answers with a checkout page in Dhanam (Janua stays
      // identity-only: it never sees a card).
      const returnUrl = `${window.location.origin}/settings/billing`
      const data = await createCheckout({
        plan_id: planId,
        organization_id: organization.id,
        success_url: `${returnUrl}?checkout=success`,
        cancel_url: `${returnUrl}?checkout=cancelled`,
      })

      if (data.checkout_url) {
        leaveTo(data.checkout_url)
      } else {
        // Contract violation guard — the API always returns checkout_url
        setError('Checkout could not be started. Please try again.')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Checkout could not be started.')
    } finally {
      setUpgrading(false)
    }
  }

  const planAction = (plan: PlanDetails) => {
    if (isContactSalesPlan(plan.id)) {
      return (
        <Button variant="outline" className="w-full" asChild>
          <a href={SALES_CONTACT_URL} target="_blank" rel="noopener noreferrer">
            <ExternalLink className="mr-2 size-4" />
            Contact Sales
          </a>
        </Button>
      )
    }
    if (plan.id === currentPlan) {
      return (
        <Button variant="outline" className="w-full" disabled>
          <CheckCircle2 className="mr-2 size-4" />
          Current Plan
        </Button>
      )
    }
    // Leaving a paid plan happens in Dhanam, and a custom one is not sold here.
    if (plan.id === 'community' || currentPlan === 'custom' || !organizations?.length) return null
    // Just back from paying: the plan still reads as before until the payment is
    // confirmed, and a second checkout would be a second subscription.
    if (success) return null
    if (organization && !mayBuy) {
      return (
        <p className="text-muted-foreground text-sm">
          Only an owner or admin of {organization.name} can upgrade.
        </p>
      )
    }
    return (
      <Button className="w-full" onClick={() => handleUpgrade(plan.id)} disabled={upgrading}>
        {upgrading ? (
          <Loader2 className="mr-2 size-4 animate-spin" />
        ) : (
          <Zap className="mr-2 size-4" />
        )}
        Upgrade to {plan.name}
      </Button>
    )
  }

  if (!isMasterAdmin && !organizations && !failed) {
    return (
      <div className="bg-background flex min-h-screen items-center justify-center">
        <div className="text-center">
          <Loader2 className="text-muted-foreground mx-auto size-8 animate-spin" />
          <p className="text-muted-foreground mt-2 text-sm">Loading billing information...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="bg-background min-h-screen">
      {/* Header */}
      <header className="border-b">
        <div className="container mx-auto p-4">
          <div className="flex items-center space-x-4">
            <Link
              href="/settings"
              aria-label="Back to settings"
              className="text-muted-foreground hover:text-foreground"
            >
              <ArrowLeft className="size-5" />
            </Link>
            <CreditCard className="text-primary size-8" />
            <div>
              <h1 className="text-2xl font-bold">Billing & Plans</h1>
              <p className="text-muted-foreground text-sm">
                Your organization&apos;s Janua plan, and where to manage its payments
              </p>
            </div>
          </div>
        </div>
      </header>

      <div className="container mx-auto space-y-6 px-4 py-8">
        {error && (
          <Card className="border-destructive" role="alert">
            <CardContent className="pt-6">
              <div ref={errorMessage} className="text-destructive flex items-center gap-2">
                <AlertCircle className="size-5 shrink-0" />
                <span>{error}</span>
              </div>
            </CardContent>
          </Card>
        )}

        {success && (
          <Card className="border-green-500" role="status" data-testid="billing-success-notice">
            <CardContent className="pt-6">
              <div className="flex items-center gap-2 text-green-700 dark:text-green-400">
                <CheckCircle2 className="size-5 shrink-0" />
                <span>{success}</span>
              </div>
            </CardContent>
          </Card>
        )}

        {notice && (
          <Card role="status" data-testid="billing-checkout-notice">
            <CardContent className="pt-6">
              <div className="text-muted-foreground flex items-center gap-2">
                <AlertCircle className="size-5 shrink-0" />
                <span>{notice}</span>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Self-hosted notice for master admins (no plans/billing apply) */}
        {isMasterAdmin && (
          <Card data-testid="self-hosted-billing-notice">
            <CardHeader>
              <CardTitle>Self-hosted deployment</CardTitle>
              <CardDescription>
                Billing is not applied to this scope. Plans and payments are managed by the Janua
                deployment owner.
              </CardDescription>
            </CardHeader>
          </Card>
        )}

        {!isMasterAdmin && (
          <Card>
            <CardHeader>
              <CardTitle>Your plan</CardTitle>
              <CardDescription>Each organization has its own plan.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {failed && <LoadFailed what="Your organizations" onRetry={load} />}
              {organizations?.length === 0 && (
                <p className="text-sm">
                  You need an organization before you can upgrade.{' '}
                  <Link href="/organizations" className="underline underline-offset-4">
                    Go to organizations
                  </Link>
                </p>
              )}
              {organizations && organizations.length > 1 && (
                <div className="max-w-sm space-y-2">
                  <Label htmlFor="billing-organization">Organization</Label>
                  <select
                    id="billing-organization"
                    ref={organizationSelect}
                    className="bg-background h-10 w-full rounded-md border px-3 text-sm"
                    value={organizationId}
                    onChange={(e) => {
                      setOrganizationId(e.target.value)
                      setError(null)
                    }}
                  >
                    <option value="" disabled>
                      Choose an organization
                    </option>
                    {organizations.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              {organization && (
                <p className="text-sm" data-testid="current-plan">
                  {currentPlan === 'custom'
                    ? `${organization.name} has a custom plan. Contact sales to change it.`
                    : currentPlan
                      ? `${organization.name} is on the ${currentPlan === 'pro' ? 'Pro' : 'Community'} plan.`
                      : `The current plan of ${organization.name} is not shown here yet. Dhanam shows what you pay for.`}
                </p>
              )}
            </CardContent>
          </Card>
        )}

        {/* Plan Cards (hidden for master admins on self-hosted deployments) */}
        {!isMasterAdmin && (
          <div>
            <h2 className="mb-4 text-lg font-semibold">Available Plans</h2>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
              {plans.map((plan) => {
                const isCurrentPlan = plan.id === currentPlan
                const action = planAction(plan)

                return (
                  <Card
                    key={plan.id}
                    className={`relative flex flex-col ${
                      plan.highlighted ? 'border-primary shadow-md' : ''
                    } ${isCurrentPlan ? 'border-green-500 bg-green-50/50 dark:bg-green-950/20' : ''}`}
                  >
                    {plan.badge && (
                      <div className="absolute -top-3 right-4">
                        <Badge
                          variant={plan.id === 'enterprise' ? 'outline' : 'default'}
                          className="flex items-center gap-1"
                        >
                          {plan.id === 'pro' && <Star className="size-3" />}
                          {plan.badge}
                        </Badge>
                      </div>
                    )}
                    <CardHeader className="pb-2">
                      <div className="flex items-center gap-2">
                        {planIcons[plan.id]}
                        <CardTitle className="text-lg">{plan.name}</CardTitle>
                      </div>
                      <div className="mt-2 flex items-baseline gap-1">
                        <span className="text-3xl font-bold">{plan.price}</span>
                        {plan.period && (
                          <span className="text-muted-foreground text-sm">{plan.period}</span>
                        )}
                      </div>
                      {plan.id === 'pro' && (
                        <p className="text-muted-foreground text-sm">
                          Charged in MXN with IVA at checkout.
                        </p>
                      )}
                      <CardDescription className="mt-1">{plan.description}</CardDescription>
                    </CardHeader>
                    <CardContent className="flex flex-1 flex-col">
                      <ul className="flex-1 space-y-2">
                        {plan.features.map((feature, index) => (
                          <li key={index} className="flex items-start gap-2 text-sm">
                            <Check className="text-primary mt-0.5 size-4 shrink-0" />
                            <span>{feature}</span>
                          </li>
                        ))}
                      </ul>
                      {action && <div className="mt-6">{action}</div>}
                    </CardContent>
                  </Card>
                )
              })}
            </div>
          </div>
        )}

        {!isMasterAdmin && (
          <Card>
            <CardHeader>
              <CardTitle>Payments and invoices</CardTitle>
              <CardDescription>
                Dhanam, MADFAM&apos;s billing service, takes the payments for Janua.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="max-w-prose text-sm">
                Open it to see past payments, change your card or cancel. Sign in as the person who
                bought the plan: other members of the organization do not see its payments there.
              </p>
              <Button variant="outline" asChild>
                <a href={DHANAM_BILLING_URL} target="_blank" rel="noopener noreferrer">
                  <ExternalLink className="mr-2 size-4" />
                  Open billing in Dhanam
                </a>
              </Button>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}
