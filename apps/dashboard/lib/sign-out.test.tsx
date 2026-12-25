/**
 * The cookie is Secure and shared across the *.janua.dev hosts, so it only
 * behaves as it does in production on an https address of that domain.
 *
 * @jest-environment-options {"url": "https://app.janua.dev/"}
 */
import React from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

import { AuthProvider } from './auth'
import {
  ACCESS_TOKEN_KEY,
  REFRESH_TOKEN_KEY,
  TOKEN_EXPIRES_AT_KEY,
  USER_KEY,
  clearAuthCookie,
  getAuthToken,
  setAuthCookie,
} from './auth-storage'
import DashboardPage from '../app/page'
import { DashboardLayout } from '../components/layout'

// Both "Sign out" buttons run against the real provider, SDK and localStorage;
// only the network is replaced. Mocking the provider here would hide the thing
// under test: that nothing is left for the sign-in page to restore.
// Under Node the SDK picks its axios client whenever axios is installed, which
// would bypass the fetch below and reach the real API. Ask for the browser one.
jest.mock('@janua/typescript-sdk', () => {
  const actual = jest.requireActual('@janua/typescript-sdk')
  return {
    ...actual,
    JanuaClient: class extends actual.JanuaClient {
      constructor(config: object) {
        super({ ...config, environment: 'browser' })
      }
    },
  }
})
jest.mock('next/navigation', () => {
  // One router for every render, as in the app: DashboardLayout's effect
  // depends on it, and a new object each time would loop.
  const router = { push: jest.fn(), replace: jest.fn() }
  return {
    useRouter: () => router,
    usePathname: () => '/',
    useSearchParams: () => new URLSearchParams(),
  }
})
jest.mock('@janua/ui', () => {
  const Block = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>
  return {
    Badge: Block,
    Button: ({ children, onClick, disabled }: React.ButtonHTMLAttributes<HTMLButtonElement>) => (
      <button onClick={onClick} disabled={disabled}>
        {children}
      </button>
    ),
    Card: Block,
    CardContent: Block,
    CardDescription: Block,
    CardHeader: Block,
    CardTitle: Block,
    Tabs: Block,
    TabsContent: Block,
    TabsList: Block,
    TabsTrigger: Block,
    cn: (...names: unknown[]) => names.filter(Boolean).join(' '),
  }
})
// The shared package also exports sign-in screens built on this; none render here.
jest.mock('@janua/ui/components/auth', () => ({}))
jest.mock('@/components/dashboard/stats', () => ({ DashboardStats: () => null }))
jest.mock('@/components/dashboard/recent-activity', () => ({ RecentActivity: () => null }))
jest.mock('@/components/users/users-data-table', () => ({ UsersDataTable: () => null }))
jest.mock('@/components/sessions/session-list', () => ({ SessionList: () => null }))
jest.mock('@/components/organizations/organization-list', () => ({ OrganizationList: () => null }))
jest.mock('@/components/webhooks/webhook-list', () => ({ WebhookList: () => null }))
jest.mock('@/components/audit/audit-list', () => ({ AuditList: () => null }))

const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString('base64url')
const accessToken = `${encode({ alg: 'none' })}.${encode({
  sub: 'user-1',
  exp: Math.floor(Date.now() / 1000) + 3600,
})}.fixture`

const calls: Array<{ path: string; method: string; authorization: string | null }> = []
let logoutResponse: () => Promise<Response>

const json = (status: number, body: object) =>
  ({
    ok: status < 400,
    status,
    statusText: '',
    headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => body,
    text: async () => JSON.stringify(body),
  }) as unknown as Response

const logoutCalls = () => calls.filter((call) => call.path === '/api/v1/auth/logout')

const storedSession = () =>
  [ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY, TOKEN_EXPIRES_AT_KEY, USER_KEY].filter(
    (key) => localStorage.getItem(key) !== null
  )

beforeEach(() => {
  // jsdom cannot navigate; it reports the attempt through console.error.
  jest.spyOn(console, 'error').mockImplementation(() => undefined)
  calls.length = 0
  logoutResponse = async () => json(200, { message: 'Successfully signed out' })
  global.fetch = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(String(input)).pathname
    calls.push({
      path,
      method: init?.method ?? 'GET',
      authorization: new Headers(init?.headers).get('authorization'),
    })
    if (path === '/api/v1/auth/logout') return logoutResponse()
    return json(200, { id: 'user-1', email: 'person@example.test' })
  }) as unknown as typeof fetch

  clearAuthCookie()
  localStorage.clear()
  localStorage.setItem(ACCESS_TOKEN_KEY, accessToken)
  localStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-fixture')
  localStorage.setItem(TOKEN_EXPIRES_AT_KEY, String(Date.now() + 3_600_000))
  localStorage.setItem(USER_KEY, JSON.stringify({ email: 'person@example.test' }))
  setAuthCookie(accessToken)
})

afterEach(() => {
  jest.useRealTimers()
  jest.restoreAllMocks()
})

describe.each([
  ['dashboard header', <DashboardPage key="page" />],
  ['sidebar', <DashboardLayout key="layout">content</DashboardLayout>],
])('Sign out in the %s', (_name, surface) => {
  it('ends the whole session, in this browser and on the server', async () => {
    render(<AuthProvider>{surface}</AuthProvider>)
    const button = await screen.findByRole('button', { name: 'Sign out' })
    expect(getAuthToken()).toBe(accessToken)

    fireEvent.click(button)

    await waitFor(() => expect(logoutCalls()).toHaveLength(1))
    expect(logoutCalls()[0]).toMatchObject({
      method: 'POST',
      authorization: `Bearer ${accessToken}`,
    })
    await waitFor(() => expect(getAuthToken()).toBeNull())
    expect(storedSession()).toEqual([])
  })

  it('leaves nothing for the sign-in page to restore', async () => {
    const first = render(<AuthProvider>{surface}</AuthProvider>)
    fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(getAuthToken()).toBeNull())
    first.unmount()

    // The sign-in page mounts the same provider, which copies a stored session
    // back into the cookie the middleware trusts.
    calls.length = 0
    render(<AuthProvider>sign-in page</AuthProvider>)
    await waitFor(() => expect(calls.length).toBeGreaterThan(0))
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(calls.map((call) => call.authorization)).toEqual(calls.map(() => null))
    expect(getAuthToken()).toBeNull()
  })

  it('still signs this browser out when the server never answers', async () => {
    logoutResponse = () => new Promise(() => undefined)
    render(<AuthProvider>{surface}</AuthProvider>)
    const button = await screen.findByRole('button', { name: 'Sign out' })

    jest.useFakeTimers()
    fireEvent.click(button)
    await jest.advanceTimersByTimeAsync(6_000)

    expect(getAuthToken()).toBeNull()
    expect(storedSession()).toEqual([])
  })
})
