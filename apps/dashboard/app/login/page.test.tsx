import React from 'react'
import { render, screen } from '@testing-library/react'

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: jest.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

jest.mock('@/lib/janua-client', () => ({ januaClient: { auth: {} } }))

import { middleware } from '../../middleware'
import LoginPage from './page'

// The middleware only needs these two classes, and jsdom has neither.
jest.mock('next/server', () => ({
  NextResponse: {
    next: () => ({ passes: true }),
    redirect: (url: URL) => ({ sentTo: url, cookies: { set: () => undefined } }),
  },
}))

const APP = 'https://app.janua.dev'

function visit(path: string): any {
  const url = new URL(path, APP)
  return middleware({
    url: url.href,
    nextUrl: url,
    cookies: { get: () => undefined },
  } as any)
}

// The real shared form is rendered here: its own default links are paths this
// app does not have, which is how «Forgot password?» came to lead nowhere.
describe('LoginPage links', () => {
  it.each([
    ['Forgot password?', 'https://api.janua.dev/api/v1/auth/forgot-password?app=dashboard'],
    ['Terms of Service', 'https://janua.dev/legal/terms'],
    ['Privacy Policy', 'https://janua.dev/legal/privacy'],
  ])('%s opens a page that exists', (name, href) => {
    render(<LoginPage />)

    expect(screen.getByRole('link', { name })).toHaveAttribute('href', href)
  })

  it('has no link that sends a signed-out visitor back to sign-in', () => {
    render(<LoginPage />)

    const own = screen
      .getAllByRole('link')
      .map((link) => new URL(link.getAttribute('href')!, APP))
      .filter((url) => url.origin === APP)

    expect(own.map((url) => url.pathname)).toEqual(['/auth/signup'])
    for (const url of own) expect(visit(url.pathname)).toEqual({ passes: true })
  })
})
