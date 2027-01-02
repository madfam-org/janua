/**
 * @jest-environment-options {"url":"https://app.janua.dev/"}
 */
import React, { StrictMode } from 'react'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AuthProvider } from '@/lib/auth'
import {
  ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY, USER_KEY, clearAuthCookie, getAuthToken,
} from '@/lib/auth-storage'
import LoginPage from './page'

const mockRouter = { push: jest.fn(), replace: jest.fn() }
const mockClient = { getAccessToken: jest.fn(async () => localStorage.getItem(ACCESS_TOKEN_KEY)) }
const mockSdk = {
  client: mockClient,
  isAuthenticated: false,
  user: null as { id: string } | null,
  isLoading: true,
  status: 'loading',
}

jest.mock('next/navigation', () => ({
  useRouter: () => mockRouter,
  useSearchParams: () => new URLSearchParams(globalThis.window.location.search),
}))
jest.mock('@/lib/janua-client', () => ({ januaClient: { auth: {} } }))
jest.mock('@janua/nextjs/app/client', () => ({
  JanuaProvider: ({ children }: { children: React.ReactNode }) => children,
  useJanua: () => mockSdk,
}))

const entry = () => <StrictMode><AuthProvider><LoginPage /></AuthProvider></StrictMode>
const signIn = () => screen.queryByRole('heading', { name: 'Sign in to Janua' })
const authenticated = () => {
  Object.assign(mockSdk, {
    isAuthenticated: true, user: { id: 'fixture' }, isLoading: false, status: 'authenticated',
  })
}

beforeEach(() => {
  jest.clearAllMocks()
  clearAuthCookie()
  localStorage.clear()
  window.history.replaceState(null, '', '/?sso=1')
  Object.assign(mockSdk, { isAuthenticated: false, user: null, isLoading: true, status: 'loading' })
})

afterEach(() => {
  jest.restoreAllMocks()
  clearAuthCookie()
  localStorage.clear()
})

describe('resuming a dashboard browser session', () => {
  describe('the automatic handoff deadline', () => {
    const advance = (ms: number) => act(() => { jest.advanceTimersByTime(ms) })
    const progress = () => screen.queryByText('Checking your session…')

    beforeEach(() => { jest.useFakeTimers() })
    afterEach(() => { jest.useRealTimers() })

    it('never shows progress or the form during a quick successful check', async () => {
      localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
      const { rerender } = render(entry())
      advance(100)
      expect(progress()).toBeNull()
      authenticated()
      await act(async () => { rerender(entry()) })
      advance(9_000)
      expect(progress()).toBeNull()
      expect(signIn()).toBeNull()
      expect(mockRouter.replace).toHaveBeenCalledTimes(1)
    })

    it('announces a slow check once and allows completion before the deadline', async () => {
      localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
      const { rerender } = render(entry())
      advance(799)
      expect(progress()).toBeNull()
      advance(1)
      expect(screen.getByRole('status')).toHaveTextContent('Checking your session')
      expect(progress()).toBeVisible()
      expect(signIn()).toBeNull()
      advance(7_199)
      authenticated()
      await act(async () => { rerender(entry()) })
      advance(1)
      expect(mockRouter.replace).toHaveBeenCalledWith('/')
      expect(signIn()).toBeNull()
    })

    it.each([ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY])(
      'leaves the form in control when the initial check stalls (%#)', async key => {
        localStorage.setItem(key, 'fixture')
        const { rerender } = render(entry())
        advance(7_999)
        expect(signIn()).toBeNull()
        advance(1)
        expect(signIn()).toBeVisible()
        expect(screen.getByRole('status')).toHaveTextContent('took too long')
        expect(window.location.pathname + window.location.search).toBe('/login')
        expect(mockClient.getAccessToken).not.toHaveBeenCalled()
        const email = screen.getByRole('textbox')
        email.focus()
        fireEvent.change(email, { target: { value: 'partial' } })
        localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
        authenticated()
        await act(async () => { rerender(entry()) })
        expect(getAuthToken()).toBe('fixture')
        expect(email).toHaveFocus()
        expect(email).toHaveValue('partial')
        expect(localStorage.getItem(USER_KEY)).toBeNull()
        expect(mockRouter.replace).not.toHaveBeenCalled()
        expect(mockRouter.push).not.toHaveBeenCalled()
      }
    )

    it('includes a stalled cookie sync in the same deadline', async () => {
      let finish!: (token: string) => void
      mockClient.getAccessToken.mockImplementationOnce(() => new Promise<string | null>(resolve => { finish = resolve }))
      localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
      const { rerender } = render(entry())
      advance(7_000)
      authenticated()
      rerender(entry())
      advance(1_000)
      expect(signIn()).toBeVisible()
      await act(async () => { finish('fixture') })
      expect(mockClient.getAccessToken).toHaveBeenCalledTimes(1)
      expect(getAuthToken()).toBe('fixture')
      expect(signIn()).toBeVisible()
      expect(mockRouter.replace).not.toHaveBeenCalled()
    })

    it('checks elapsed time if auth completes before overdue background timers run', async () => {
      localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
      const { rerender } = render(entry())
      jest.setSystemTime(Date.now() + 9_000)
      authenticated()
      await act(async () => { rerender(entry()) })
      expect(signIn()).toBeVisible()
      expect(mockRouter.replace).not.toHaveBeenCalled()
    })

    it('cancels pending timers when leaving the launch page', () => {
      localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
      const { unmount } = render(entry())
      unmount()
      advance(9_000)
      expect(window.location.pathname + window.location.search).toBe('/?sso=1')
      expect(mockRouter.replace).not.toHaveBeenCalled()
    })

    it('keeps the manual form usable when the browser refuses a history update', async () => {
      localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
      const { rerender } = render(entry())
      jest.spyOn(window.history, 'replaceState').mockImplementation(() => {
        throw new DOMException('History unavailable', 'SecurityError')
      })
      advance(8_000)
      expect(signIn()).toBeVisible()
      authenticated()
      await act(async () => { rerender(entry()) })
      expect(signIn()).toBeVisible()
      expect(mockRouter.replace).not.toHaveBeenCalled()
    })
  })

  it('waits for the remote check and matching cookie before returning through the protected root once', async () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
    const { rerender } = render(entry())
    expect(signIn()).toBeNull()
    expect(mockRouter.replace).not.toHaveBeenCalled()
    authenticated()
    rerender(entry())
    await waitFor(() => expect(mockRouter.replace).toHaveBeenCalledWith('/'))
    expect(mockRouter.replace).toHaveBeenCalledTimes(1)
    expect(getAuthToken()).toBe('fixture')
    expect(JSON.parse(localStorage.getItem(USER_KEY)!)).toEqual(mockSdk.user)
    expect(signIn()).toBeNull()
  })

  it('offers interactive sign-in immediately when there is no local session', () => {
    render(entry())
    expect(signIn()).toBeInTheDocument()
    expect(window.location.pathname).toBe('/login')
    expect(window.location.search).toBe('')
    expect(mockRouter.replace).not.toHaveBeenCalled()
  })

  it.each(['unauthenticated', 'error', 'circuit-broken'])(
    'keeps sign-in interactive after %s, even if the SDK later recovers', async status => {
      localStorage.setItem(ACCESS_TOKEN_KEY, 'stale')
      Object.assign(mockSdk, { isLoading: false, status })
      const { rerender } = render(entry())
      await waitFor(() => expect(signIn()).toBeInTheDocument())
      if (status !== 'unauthenticated') expect(screen.getByRole('status')).toHaveTextContent('Please sign in')
      authenticated()
      rerender(entry())
      await waitFor(() => expect(getAuthToken()).toBe('stale'))
      expect(signIn()).toBeInTheDocument()
      expect(mockRouter.replace).not.toHaveBeenCalled()
    }
  )

  it('does not advance if the browser refuses the cookie', async () => {
    jest.spyOn(Document.prototype, 'cookie', 'set').mockImplementation(() => {})
    localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
    authenticated()
    render(entry())
    await waitFor(() => expect(signIn()).toBeInTheDocument())
    expect(mockRouter.replace).not.toHaveBeenCalled()
    expect(getAuthToken()).toBeNull()
  })

  it('does not carry a remote check over to a replacement session', async () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'initial')
    const { rerender } = render(entry())
    localStorage.setItem(ACCESS_TOKEN_KEY, 'replacement')
    authenticated()
    rerender(entry())
    await waitFor(() => expect(signIn()).toBeInTheDocument())
    expect(mockRouter.replace).not.toHaveBeenCalled()
    expect(localStorage.getItem(USER_KEY)).toBeNull()
  })

  it('does not resume cached user data after a failed remote check', async () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
    authenticated()
    mockSdk.status = 'error'
    render(entry())
    await waitFor(() => expect(signIn()).toBeInTheDocument())
    expect(mockRouter.replace).not.toHaveBeenCalled()
  })

  it.each(['/login', '/login?sso=1', '/?sso=1#switch', '/login?reason=session_expired',
    '/login?sso=1&redirect=/settings', '/login?sso=1&reason=session_expired'])(
    'never automatically continues a direct login or an explicit change at %s', path => {
      window.history.replaceState(null, '', path)
      localStorage.setItem(ACCESS_TOKEN_KEY, 'fixture')
      render(entry())
      expect(signIn()).toBeInTheDocument()
      if (path.includes('session_expired')) {
        expect(screen.getByRole('status')).toHaveTextContent('expired')
        expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
      }
      expect(mockRouter.replace).not.toHaveBeenCalled()
    }
  )
})
