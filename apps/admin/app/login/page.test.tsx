import React from 'react'
import { render, screen } from '@testing-library/react'

jest.mock('next/navigation', () => {
  const router = { push: jest.fn() }
  return { useRouter: () => router }
})

jest.mock('@/lib/janua-client', () => ({ januaClient: { auth: {} } }))

jest.mock('@/lib/auth', () => {
  const signedOut = { isAuthenticated: false, isLoading: false, checkSession: async () => false }
  return { useAuth: () => signedOut }
})

import LoginPage from './page'

const APP = 'https://admin.janua.dev'

// The real shared form is rendered here: its own default for «Forgot password?»
// is a path this app does not have, which is how the link came to lead nowhere.
describe('LoginPage links', () => {
  it('«Forgot password?» opens the recovery page', async () => {
    render(<LoginPage />)

    expect(await screen.findByRole('link', { name: 'Forgot password?' })).toHaveAttribute(
      'href',
      'https://api.janua.dev/api/v1/auth/forgot-password?app=admin'
    )
  })

  it('has no link into this app, where the middleware sends signed-out visitors back to sign-in', async () => {
    render(<LoginPage />)

    const links = await screen.findAllByRole('link')
    const own = links
      .map((link) => new URL(link.getAttribute('href')!, APP))
      .filter((url) => url.origin === APP)

    expect(own.map((url) => url.pathname)).toEqual([])
  })
})
