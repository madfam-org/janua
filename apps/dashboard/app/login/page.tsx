'use client'

import {
  ACCESS_TOKEN_KEY,
  REFRESH_TOKEN_KEY,
  TOKEN_EXPIRES_AT_KEY,
  USER_KEY,
  setAuthCookie,
  clearAuthCookie,
  getAuthToken,
} from '@/lib/auth-storage'

import { Suspense, useEffect, useRef, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { SignIn } from '@janua/ui'
import { Shield, AlertCircle } from 'lucide-react'
import { useAuth } from '@/lib/auth'
import { januaClient } from '@/lib/janua-client'

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'https://api.janua.dev'

// Storage keys - must match auth.tsx

/**
 * Clears all authentication state - called on login page load
 * to ensure clean state when user arrives here
 */
function clearAuthStateOnLoad(reason: string | null): void {
  if (!reason) return

  localStorage.removeItem(ACCESS_TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
  localStorage.removeItem(TOKEN_EXPIRES_AT_KEY)
  localStorage.removeItem(USER_KEY)

  clearAuthCookie()
}

function isSafeRedirectPath(path: string): boolean {
  if (!path || !path.startsWith('/')) return false
  if (path.startsWith('//')) return false
  if (path.includes('\\')) return false
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(path)) return false
  return true
}

function LoginForm({ message = '' }: { message?: string }) {
  const [sessionMessage, setSessionMessage] = useState(message)

  const router = useRouter()
  const searchParams = useSearchParams()
  const rawRedirect = searchParams.get('redirect') || '/'
  const redirectTo = isSafeRedirectPath(rawRedirect) ? rawRedirect : '/'
  const reason = searchParams.get('reason')

  useEffect(() => {
    if (reason === 'session_expired') {
      setSessionMessage('Your session has expired. Please sign in again.')
      clearAuthStateOnLoad(reason)
    } else if (reason) {
      setSessionMessage('Please sign in to continue.')
      clearAuthStateOnLoad(reason)
    }
  }, [reason])

  const handleAfterSignIn = (user: unknown) => {
    // Sync cookie for middleware compatibility
    const token = localStorage.getItem(ACCESS_TOKEN_KEY)
    if (token) {
      setAuthCookie(token)
    }
    if (user) {
      localStorage.setItem(USER_KEY, JSON.stringify(user))
    }
    router.push(redirectTo)
  }

  return (
    <div className="w-full max-w-md">
      <div className="text-center mb-6">
        <div className="mb-4 flex justify-center">
          <Shield className="text-primary size-12" />
        </div>
        <h2 className="text-2xl font-bold">Sign in to Janua</h2>
        <p className="text-sm text-muted-foreground mt-1">
          Enter your credentials to access your dashboard
        </p>
      </div>

      {sessionMessage && (
        <div className="mb-4 flex items-start gap-2 rounded-md border border-warning/30 bg-warning/10 p-3 text-foreground">
          <AlertCircle aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
          <p role="status" className="text-sm">{sessionMessage}</p>
        </div>
      )}

      <SignIn
        januaClient={januaClient}
        afterSignIn={handleAfterSignIn}
        redirectUrl={redirectTo}
        socialProviders={{ google: true, github: true, microsoft: true, apple: true }}
        showRememberMe={false}
        // The form's default paths (/forgot-password, /terms, /privacy) are not
        // pages of this app: the middleware sends them back to /login.
        // `app` lets the recovery pages link back here.
        forgotPasswordUrl={`${API_BASE_URL}/api/v1/auth/forgot-password?app=dashboard`}
        termsUrl="https://janua.dev/legal/terms"
        privacyUrl="https://janua.dev/legal/privacy"
        // Renders the "Sign in with Passkey" button (WebAuthn login) and, on an
        // MFA-enabled account, the built-in two-factor code step. Both are driven
        // by januaClient (signInWithPasskey / verifyMfaChallenge) and persist
        // tokens the same way password sign-in does, so handleAfterSignIn works
        // unchanged for all three paths.
        enablePasskey
      />

      <div className="text-muted-foreground text-center text-sm mt-4">
        Don&apos;t have an account?{' '}
        <a href="/auth/signup" className="text-primary hover:underline">
          Sign up
        </a>
      </div>
    </div>
  )
}

// Limit only the automatic handoff. The SDK owns its requests and retries.
const SHOW_PROGRESS_MS = 800
const RESUME_LIMIT_MS = 8_000

function isResumeLaunch() {
  const { pathname, search, hash } = window.location
  return pathname === '/' && search === '?sso=1' && !hash && window.top === window
}

// The public page can be served internally at the exact root launch URL.
// Resume only the dashboard's own verified session, never pick a provider.
function ResumeSession() {
  const { initialSession, isAuthenticated, user } = useAuth()
  const router = useRouter()
  const settled = useRef(false)
  const checkingToken = useRef<string | null>(null)
  const startedAt = useRef<number | null>(null)
  const [slow, setSlow] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => {
    if (settled.current) return

    function showForm(status: string) {
      settled.current = true
      checkingToken.current = null
      // A reload should open the form too. Keep it usable if the browser
      // refuses a history update, and never rewrite a different navigation.
      if (isResumeLaunch()) {
        try {
          window.history.replaceState(window.history.state, '', '/login')
        } catch {
          // The current visit has already stopped automatic continuation.
        }
      }
      setMessage(status)
    }
    if (!isResumeLaunch()) return showForm('')

    const unavailable = 'We couldn’t restore your session. Please sign in to continue.'
    const timedOut = 'The session check took too long. Please sign in to continue.'
    // One budget spans provider updates and the cookie bridge. A suspended
    // tab may receive a result before its overdue timer gets to run.
    const now = Date.now()
    startedAt.current ??= now
    const elapsed = Math.max(0, now - startedAt.current)
    if (elapsed >= RESUME_LIMIT_MS) return showForm(timedOut)
    let status = ''
    try {
      const token = localStorage.getItem(ACCESS_TOKEN_KEY)
      if (initialSession === 'checking' && (token || localStorage.getItem(REFRESH_TOKEN_KEY))) {
        checkingToken.current ??= token
        const progress = window.setTimeout(() => setSlow(true), Math.max(0, SHOW_PROGRESS_MS - elapsed))
        const deadline = window.setTimeout(() => showForm(timedOut), RESUME_LIMIT_MS - elapsed)
        return () => {
          window.clearTimeout(progress)
          window.clearTimeout(deadline)
        }
      }
      const unchanged = !checkingToken.current || checkingToken.current === token
      if (initialSession === 'restored' && isAuthenticated && user?.id &&
          unchanged && token && getAuthToken() === token) {
        // The root must pass middleware again. Replace the launch in history
        // and use only the profile returned by the dashboard's remote check.
        localStorage.setItem(USER_KEY, JSON.stringify(user))
        settled.current = true
        checkingToken.current = null
        router.replace('/')
        return
      }
      if (initialSession === 'unavailable' || initialSession === 'restored') status = unavailable
    } catch {
      status = unavailable
    }
    showForm(status)
  }, [initialSession, isAuthenticated, router, user])

  return message === null ? (
    <p role="status" className="text-center text-sm text-muted-foreground">
      {slow && 'Checking your session…'}
    </p>
  ) : <LoginForm message={message} />
}

function LoginEntry() {
  const params = useSearchParams()
  const [resume] = useState(() => params.toString() === 'sso=1')
  return resume ? <ResumeSession /> : <LoginForm />
}

export default function LoginPage() {
  return (
    <div className="bg-background flex min-h-screen items-center justify-center p-4">
      <Suspense fallback={<span role="status" className="sr-only">Checking your session…</span>}>
        <LoginEntry />
      </Suspense>
    </div>
  )
}
