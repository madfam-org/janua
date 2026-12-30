import React from 'react'
import { configure, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const api = new FakeApi()
  return { api, januaClient: { http: api.http } }
})
const push = jest.fn()
jest.mock('next/navigation', () => ({
  useParams: () => ({ id: 'user-1' }),
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(''),
}))

import UsersPage from './page'
import UserDetailPage from './[id]/page'

const { api } = jest.requireMock('@/lib/janua-client')

// These render whole pages, which can take seconds on a busy machine.
jest.setTimeout(20_000)
configure({ asyncUtilTimeout: 5000 })

/** UserAdminResponse in apps/api/app/routers/v1/admin.py */
const person = (n: number, fields = {}) => ({
  id: `user-${n}`,
  email: `person-${n}@example.invalid`,
  email_verified: true,
  username: null,
  first_name: `Person ${n}`,
  last_name: null,
  status: 'active',
  mfa_enabled: false,
  is_admin: false,
  organizations_count: 1,
  sessions_count: 0,
  oauth_providers: [],
  passkeys_count: 0,
  created_at: '2026-12-01T12:00:00',
  updated_at: '2026-12-01T12:00:00',
  last_sign_in_at: null,
  ...fields,
})
const people = (from: number, to: number) =>
  Array.from({ length: to - from + 1 }, (_, i) => person(from + i))

const confirm = (name: string) =>
  fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name }))

beforeEach(() => {
  push.mockReset()
  jest.spyOn(console, 'error').mockImplementation(() => {})
})

describe('the list of users', () => {
  const all = people(1, 25)
  beforeEach(() => {
    api.reset({
      'GET /api/v1/admin/users': ({ params }: any) => {
        const found = all.filter((user) => !params.search || user.email.includes(params.search))
        return found.slice((params.page - 1) * params.per_page, params.page * params.per_page)
      },
    })
  })

  it('shows the whole page the API sent, and the people after it', async () => {
    render(<UsersPage />)
    expect(await screen.findByText('Person 1')).toBeInTheDocument()
    expect(screen.getByText('Person 20')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('Person 25')).toBeInTheDocument()
    expect(screen.queryByText('Person 1')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled())
  })

  it('searches everyone, not only the page on screen', async () => {
    render(<UsersPage />)
    await screen.findByText('Person 1')
    fireEvent.change(screen.getByPlaceholderText('Search users...'), {
      target: { value: 'person-24@' },
    })
    expect(await screen.findByText('Person 24')).toBeInTheDocument()
    expect(screen.queryByText('Person 1')).not.toBeInTheDocument()
  })

  it('offers only what the API can do', async () => {
    render(<UsersPage />)
    await screen.findByText('Person 1')
    await userEvent.click(screen.getByRole('button', { name: 'Actions for Person 1' }))
    const menu = await screen.findByRole('menu')
    const entries = Array.from(menu.querySelectorAll('a, [role=menuitem]'))
    expect(entries.map((entry) => entry.textContent)).toEqual([
      'View Details',
      'Send Password Reset',
      'Suspend User',
      'Delete User',
    ])
  })

  it('deletes several people only after asking, and keeps the ones that failed', async () => {
    api.routes['DELETE /api/v1/admin/users/user-1'] = () => ({ message: 'User soft deleted' })
    api.routes['DELETE /api/v1/admin/users/user-2'] = () => {
      throw new Error('Cannot delete your own account')
    }
    render(<UsersPage />)
    await screen.findByText('Person 1')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select Person 1' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select Person 2' }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete selected' }))
    expect(api.sent('DELETE /api/v1/admin/users/user-1')).toHaveLength(0)

    confirm('Delete')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This did not work for Person 2: Cannot delete your own account'
    )
    confirm('Try again')
    await waitFor(() =>
      expect(api.sent('DELETE /api/v1/admin/users/user-2')).toHaveLength(2)
    )
    expect(api.sent('DELETE /api/v1/admin/users/user-1')).toHaveLength(1)
  })
})

describe("a user's page", () => {
  let shown: any
  beforeEach(() => {
    shown = person(1, { mfa_enabled: true, phone_number: null, is_locked: false, locked_until: null })
    // UserAdminDetailResponse in apps/api/app/routers/v1/admin.py
    api.reset({ 'GET /api/v1/admin/users/user-1': () => ({ ...shown }) })
  })

  it('shows what the API knows and nothing it does not', async () => {
    shown = { ...shown, is_admin: true, passkeys_count: 2, oauth_providers: ['google'] }
    render(<UserDetailPage />)
    expect(await screen.findByRole('heading', { name: 'Person 1' })).toBeInTheDocument()
    expect(screen.getByText('Enabled')).toBeInTheDocument()
    expect(screen.getByText('google')).toBeInTheDocument()
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual([
      'Profile',
      'Security',
      'Audit Trail',
    ])
  })

  it('reactivates a suspended person', async () => {
    shown.status = 'suspended'
    api.routes['POST /api/v1/users/user-1/reactivate'] = () => {
      shown.status = 'active'
      return { message: 'User reactivated successfully' }
    }
    render(<UserDetailPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Reactivate' }))
    confirm('Reactivate')
    expect(await screen.findByRole('status')).toHaveTextContent('Person 1 was reactivated')
    expect(await screen.findByRole('button', { name: 'Suspend' })).toBeInTheDocument()
  })

  it('unlocks a locked account', async () => {
    shown.is_locked = true
    api.routes['POST /api/v1/admin/users/user-1/unlock'] = () => {
      shown.is_locked = false
      return { message: 'User account unlocked successfully' }
    }
    render(<UserDetailPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Unlock' }))
    confirm('Unlock')
    expect(await screen.findByRole('status')).toHaveTextContent('Person 1 was unlocked')
    await waitFor(() => expect(screen.queryByText('Locked')).not.toBeInTheDocument())
  })

  it('asks before deleting, and says why when it is refused', async () => {
    api.routes['DELETE /api/v1/admin/users/user-1'] = () => {
      throw new Error('Cannot delete your own account')
    }
    render(<UserDetailPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Delete' }))
    expect(api.sent('DELETE /api/v1/admin/users/user-1')).toHaveLength(0)
    confirm('Delete')
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot delete your own account')
    expect(push).not.toHaveBeenCalled()
  })

  it('sends the password reset email through the route that exists', async () => {
    api.routes['POST /api/v1/auth/password/forgot'] = () => ({ message: 'If the email exists' })
    render(<UserDetailPage />)
    const tab = await screen.findByRole('tab', { name: 'Security' })
    fireEvent.mouseDown(tab, { button: 0, ctrlKey: false })
    fireEvent.click(tab)
    fireEvent.click(await screen.findByRole('button', { name: 'Send Password Reset Email' }))
    confirm('Send email')
    expect(await screen.findByRole('status')).toHaveTextContent('Password reset email requested')
    expect(api.sent('POST /api/v1/auth/password/forgot')[0].body).toEqual({
      email: 'person-1@example.invalid',
    })
  })
})
