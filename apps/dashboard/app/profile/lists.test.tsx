import React from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const api = new FakeApi()
  return {
    api,
    januaClient: {
      http: api.http,
      auth: {
        getCurrentUser: async () => ({ id: 'user-1', email: 'member@example.invalid' }),
      },
      users: { listSessions: async () => ({ data: [], total: 0 }) },
    },
  }
})
jest.mock('@/lib/auth-storage', () => ({ clearAuthCookie: jest.fn() }))
jest.mock('next/navigation', () => ({ useRouter: () => ({ replace: jest.fn() }) }))

import ProfilePage from './page'

const { api } = jest.requireMock('@/lib/janua-client')

async function openTab(name: string) {
  render(<ProfilePage />)
  const tab = await screen.findByRole('tab', { name })
  fireEvent.mouseDown(tab, { button: 0, ctrlKey: false })
  fireEvent.click(tab)
}

/** The page has other password fields, so look inside the removal form. */
const passwordField = () =>
  within(screen.getByRole('button', { name: 'Remove passkey' }).closest('form')!).getByLabelText(
    'Current password'
  )

beforeEach(() => {
  jest.spyOn(console, 'error').mockImplementation(() => {})
  api.reset({
    // PasskeyResponse in apps/api/app/routers/v1/passkeys.py
    'GET /api/v1/passkeys/': () => [
      {
        id: 'pk-1',
        name: 'Work laptop',
        authenticator_attachment: 'platform',
        created_at: '2026-12-01T12:00:00',
        last_used_at: null,
        sign_count: 3,
      },
      {
        id: 'pk-2',
        name: null,
        authenticator_attachment: null,
        created_at: '2026-12-02T12:00:00',
        last_used_at: '2026-12-03T12:00:00',
        sign_count: 1,
      },
    ],
    // DeviceListResponse in apps/api/app/routers/v1/devices.py
    'GET /api/v1/devices/': () => ({
      trusted_devices: [
        {
          id: 'dev-1',
          device_name: 'Safari on iPhone',
          device_fingerprint: 'abcdef12****',
          last_ip_address: '192.0.2.10',
          last_location: null,
          last_used_at: null,
          trust_expires_at: '2027-01-01T12:00:00',
          created_at: '2026-12-01T12:00:00',
          is_current_device: true,
        },
      ],
      active_sessions: [{ id: 'session-1', device_name: 'Not a trusted device' }],
    }),
  })
})

describe('passkeys', () => {
  it('lists them, including one without a name', async () => {
    await openTab('Security')
    expect(await screen.findByText('Work laptop')).toBeInTheDocument()
    expect(screen.getByText('Unnamed passkey')).toBeInTheDocument()
  })

  it('says the list did not load, never that there are none', async () => {
    delete api.routes['GET /api/v1/passkeys/']
    await openTab('Security')
    expect(await screen.findByText('Your passkeys could not be loaded.')).toBeInTheDocument()
    expect(screen.queryByText('No passkeys registered')).not.toBeInTheDocument()
  })

  it('removes one after asking for the password, which goes in the body', async () => {
    api.routes['DELETE /api/v1/passkeys/pk-1'] = () => ({ message: 'Passkey deleted successfully' })
    await openTab('Security')
    fireEvent.click(await screen.findByRole('button', { name: 'Remove Work laptop' }))
    expect(api.sent('DELETE /api/v1/passkeys/pk-1')).toHaveLength(0)

    fireEvent.change(passwordField(), { target: { value: 'fixture-password' } })
    fireEvent.click(screen.getByRole('button', { name: 'Remove passkey' }))

    expect(await screen.findByText('Passkey removed')).toBeInTheDocument()
    expect(screen.queryByText('Work laptop')).not.toBeInTheDocument()
    expect(screen.getByText('Unnamed passkey')).toBeInTheDocument()
    expect(api.sent('DELETE /api/v1/passkeys/pk-1')).toEqual([
      {
        route: 'DELETE /api/v1/passkeys/pk-1',
        body: { password: 'fixture-password' },
        params: {},
      },
    ])
  })

  it('keeps the passkey and says why when the password is refused', async () => {
    api.routes['DELETE /api/v1/passkeys/pk-1'] = () => {
      throw new Error('Invalid password')
    }
    await openTab('Security')
    fireEvent.click(await screen.findByRole('button', { name: 'Remove Work laptop' }))
    fireEvent.change(passwordField(), { target: { value: 'wrong' } })
    fireEvent.click(screen.getByRole('button', { name: 'Remove passkey' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid password')
    expect(passwordField()).toHaveValue('')
    expect(screen.getByText('Work laptop')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByRole('button', { name: 'Remove Work laptop' })).toBeInTheDocument()
  })
})

describe('trusted devices', () => {
  it('lists the trusted devices and not the sessions that come with them', async () => {
    await openTab('Devices')
    expect(await screen.findByText('Safari on iPhone')).toBeInTheDocument()
    expect(screen.getByText('Current Device')).toBeInTheDocument()
    expect(screen.getByText('192.0.2.10')).toBeInTheDocument()
    expect(screen.queryByText('Not a trusted device')).not.toBeInTheDocument()
  })

  it('says the list did not load, then loads it on a second try', async () => {
    const served = api.routes['GET /api/v1/devices/']
    delete api.routes['GET /api/v1/devices/']
    await openTab('Devices')
    expect(await screen.findByText('Your trusted devices could not be loaded.')).toBeInTheDocument()
    expect(screen.queryByText('No trusted devices')).not.toBeInTheDocument()

    api.routes['GET /api/v1/devices/'] = served
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(screen.getByText('Safari on iPhone')).toBeInTheDocument())
  })
})
