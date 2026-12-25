import React from 'react'
import { configure, fireEvent, render, screen, waitFor, within } from '@testing-library/react'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const { Organizations } = jest.requireActual(
    '../../../../../packages/typescript-sdk/src/organizations'
  )
  const api = new FakeApi()
  return { api, januaClient: { http: api.http, organizations: new Organizations(api.http) } }
})
jest.mock('@/lib/auth', () => ({ useAuth: jest.fn() }))
jest.mock('@/lib/navigation', () => ({ leaveTo: jest.fn() }))

import BillingPage from './page'

const { api } = jest.requireMock('@/lib/janua-client')
const { useAuth } = jest.requireMock('@/lib/auth')
const { leaveTo } = jest.requireMock('@/lib/navigation')

jest.setTimeout(20_000)
configure({ asyncUtilTimeout: 5000 })

const CHECKOUT = 'POST /api/v1/checkout/dhanam'
const CHECKOUT_URL = 'https://checkout.example.invalid/session-1'

/** Serves the caller's organizations and a checkout, as the two routers do. */
const serve = (organizations: object[], checkout: () => unknown = () => ({ checkout_url: CHECKOUT_URL })) =>
  api.reset({
    'GET /api/v1/organizations/': () => ({
      organizations,
      total: organizations.length,
      page: 1,
      per_page: 100,
    }),
    [CHECKOUT]: checkout,
  })

const acme = { id: 'org-1', name: 'Acme', slug: 'acme', plan: 'pro', role: 'owner', janua_tier: null }
const globex = { ...acme, id: 'org-2', name: 'Globex', slug: 'globex', role: 'admin', janua_tier: 'pro' }

const upgrade = () => screen.findByRole('button', { name: /upgrade to pro/i })
const noUpgrade = () => expect(screen.queryByRole('button', { name: /upgrade/i })).toBeNull()

beforeEach(() => {
  jest.spyOn(console, 'error').mockImplementation(() => {}).mockClear()
  leaveTo.mockClear()
  useAuth.mockReturnValue({ user: { is_admin: false } })
  window.history.replaceState(null, '', '/settings/billing')
  serve([acme])
})

describe('upgrading', () => {
  it('opens the checkout for the organization and comes back to this page', async () => {
    render(<BillingPage />)
    fireEvent.click(await upgrade())

    await waitFor(() => expect(leaveTo).toHaveBeenCalledWith(CHECKOUT_URL))
    expect(api.sent(CHECKOUT).map((call: { body: unknown }) => call.body)).toEqual([
      {
        plan_id: 'pro',
        organization_id: 'org-1',
        success_url: 'http://localhost/settings/billing?checkout=success',
        cancel_url: 'http://localhost/settings/billing?checkout=cancelled',
      },
    ])
  })

  it('asks which organization to upgrade when there are several', async () => {
    serve([acme, { ...globex, janua_tier: null }])
    render(<BillingPage />)

    fireEvent.click(await upgrade())
    expect(await screen.findByRole('alert')).toHaveTextContent(/choose the organization/i)
    expect(api.sent(CHECKOUT)).toEqual([])

    fireEvent.change(screen.getByLabelText('Organization'), { target: { value: 'org-2' } })
    fireEvent.click(await upgrade())
    await waitFor(() => expect(api.sent(CHECKOUT)).toHaveLength(1))
    expect(api.sent(CHECKOUT)[0].body.organization_id).toBe('org-2')
  })

  it('shows why the API refused and stays on the page', async () => {
    // An API that does not send the role yet still decides who may buy.
    serve([{ id: 'org-1', name: 'Acme', slug: 'acme', plan: 'community' }], () => {
      throw new Error('Only organization owners and admins can initiate billing changes')
    })
    render(<BillingPage />)
    fireEvent.click(await upgrade())

    expect(await screen.findByRole('alert')).toHaveTextContent(/only organization owners and admins/i)
    expect(leaveTo).not.toHaveBeenCalled()
  })

  it('is not offered to a member who may not buy', async () => {
    serve([{ ...acme, role: 'member' }])
    render(<BillingPage />)
    expect(await screen.findByText(/only an owner or admin of acme can upgrade/i)).toBeInTheDocument()
    noUpgrade()
  })

  it('is not offered without an organization or when the list did not load', async () => {
    serve([])
    const { unmount } = render(<BillingPage />)
    expect(await screen.findByRole('link', { name: /go to organizations/i })).toHaveAttribute(
      'href',
      '/organizations'
    )
    noUpgrade()
    unmount()

    api.reset({})
    render(<BillingPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not be loaded/i)
    noUpgrade()

    serve([acme])
    fireEvent.click(screen.getByRole('button', { name: /try again/i }))
    expect(await upgrade()).toBeEnabled()
  })

  it('sends Business and Enterprise to sales', async () => {
    render(<BillingPage />)
    const links = await screen.findAllByRole('link', { name: /contact sales/i })
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      'https://kalya.app/madfam?product=janua',
      'https://kalya.app/madfam?product=janua',
    ])
  })
})

describe('the current plan', () => {
  const says = async () => (await screen.findByTestId('current-plan')).textContent

  it("is Janua's own tier, not the summary of every product", async () => {
    render(<BillingPage />)
    expect(await says()).toBe('Acme is on the Community plan.')
    expect(await upgrade()).toBeEnabled()
  })

  it('is not sold again to an organization that has it', async () => {
    serve([globex])
    render(<BillingPage />)
    expect(await says()).toBe('Globex is on the Pro plan.')
    expect(screen.getByRole('button', { name: /current plan/i })).toBeDisabled()
    noUpgrade()
  })

  it('offers no upgrade over a custom plan', async () => {
    serve([{ ...acme, janua_tier: 'madfam' }])
    render(<BillingPage />)
    expect(await says()).toMatch(/custom plan/i)
    noUpgrade()
  })

  it('is not called free when the API did not say', async () => {
    serve([{ id: 'org-1', name: 'Acme', slug: 'acme', plan: 'community' }])
    render(<BillingPage />)
    expect(await says()).toMatch(/not shown here yet/i)
    expect(screen.queryByRole('button', { name: /current plan/i })).toBeNull()
  })
})

describe('payments and invoices', () => {
  it('are in Dhanam, and Janua is not asked for them', async () => {
    render(<BillingPage />)
    expect(await screen.findByRole('link', { name: /open billing in dhanam/i })).toHaveAttribute(
      'href',
      'https://app.dhan.am/billing'
    )
    // FakeApi fails any address the API does not serve, and nothing failed.
    expect(api.calls.map((call: { route: string }) => call.route)).toEqual([
      'GET /api/v1/organizations/',
    ])
    expect(console.error).not.toHaveBeenCalled()
  })

  it('are not shown on a self-hosted deployment', async () => {
    useAuth.mockReturnValue({ user: { is_admin: true } })
    render(<BillingPage />)
    expect(await screen.findByTestId('self-hosted-billing-notice')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /dhanam/i })).toBeNull()
    noUpgrade()
  })
})

describe('coming back from the checkout', () => {
  it.each([
    ['success', 'billing-success-notice', /plan will update once payment is confirmed/i],
    ['cancelled', 'billing-checkout-notice', /your plan has not changed/i],
  ])('says so once after %s', async (state, testId, text) => {
    window.history.replaceState(null, '', `/settings/billing?checkout=${state}`)
    render(<BillingPage />)
    expect(within(await screen.findByTestId(testId)).getByText(text)).toBeInTheDocument()
    expect(window.location.search).toBe('')
  })

  it('does not sell the plan again while the payment is being confirmed', async () => {
    window.history.replaceState(null, '', '/settings/billing?checkout=success')
    render(<BillingPage />)
    expect(await screen.findByTestId('current-plan')).toHaveTextContent('Community')
    noUpgrade()
  })
})
