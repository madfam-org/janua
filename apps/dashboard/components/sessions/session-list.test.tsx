import React from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

jest.mock('@janua/ui', () => ({
  Button: ({ children, variant, size, ...props }: any) => <button {...props}>{children}</button>,
  Badge: ({ children }: any) => <span>{children}</span>,
  Input: (props: any) => <input {...props} />,
  DropdownMenu: ({ children }: any) => <div>{children}</div>,
  DropdownMenuContent: ({ children }: any) => <div>{children}</div>,
  DropdownMenuItem: ({ children, onClick }: any) => <button onClick={onClick}>{children}</button>,
  DropdownMenuTrigger: ({ children }: any) => <div>{children}</div>,
}))

// The real SDK runs here, over a fake HTTP client that answers as the API does
// (SessionsListResponse in apps/api/app/routers/v1/sessions.py). A list read
// from the wrong address, or with the wrong shape, fails these tests.
jest.mock('@/lib/janua-client', () => {
  const http = { get: jest.fn(), delete: jest.fn(), request: jest.fn() }
  const { Users } = jest.requireActual('../../../../packages/typescript-sdk/src/users')
  const { Sessions } = jest.requireActual('../../../../packages/typescript-sdk/src/sessions')
  return { http, januaClient: { users: new Users(http), sessions: new Sessions(http) } }
})

import { SessionList } from './session-list'

const mockHttp = jest.requireMock('@/lib/janua-client').http

/** A time as the API sends it: UTC, with no zone. */
const hoursAgo = (hours: number) =>
  new Date(Date.now() - hours * 3_600_000).toISOString().replace('Z', '')

const session = (id: string, over: Record<string, unknown> = {}) => ({
  id,
  user_id: 'user-1',
  ip_address: '192.0.2.10',
  user_agent: 'test agent',
  device_name: null,
  device_type: 'desktop',
  browser: 'Chrome',
  os: 'macOS',
  is_current: false,
  created_at: hoursAgo(72),
  last_activity_at: hoursAgo(0),
  expires_at: hoursAgo(-24),
  revoked: false,
  ...over,
})

const CURRENT = session('current', { is_current: true })
const OTHER = session('other', {
  browser: 'Firefox',
  os: 'Windows',
  ip_address: '198.51.100.7',
  last_activity_at: hoursAgo(5),
})

let live = [CURRENT, OTHER]

beforeEach(() => {
  jest.clearAllMocks()
  jest.spyOn(console, 'error').mockImplementation(() => {})
  live = [CURRENT, OTHER]
  mockHttp.get.mockImplementation(async (url: string) => {
    if (url !== '/api/v1/sessions/') throw new Error(`the API does not serve GET ${url}`)
    return { data: { sessions: live, total: live.length } }
  })
  mockHttp.delete.mockImplementation(async (url: string) => {
    live = url === '/api/v1/sessions/' ? [CURRENT] : live.filter((s) => !url.endsWith(`/${s.id}`))
    return { data: { message: 'ok', revoked_count: 1 } }
  })
  mockHttp.request.mockImplementation(async ({ method, url }: any) => {
    throw new Error(`the API does not serve ${method} ${url}`)
  })
})

afterEach(() => jest.restoreAllMocks())

const rowOf = async (text: string) => (await screen.findByText(text)).closest('tr') as HTMLElement

describe('SessionList', () => {
  it('lists each session with its address and last activity', async () => {
    render(<SessionList />)

    const other = await rowOf('198.51.100.7')
    expect(within(other).getByText(/Firefox on Windows/)).toBeInTheDocument()
    expect(within(other).getByText('5h ago')).toBeInTheDocument()

    const current = await rowOf('192.0.2.10')
    expect(within(current).getByText('Current')).toBeInTheDocument()
    expect(within(current).getByText('Just now')).toBeInTheDocument()
    expect(screen.queryByText('Failed to Load Sessions')).not.toBeInTheDocument()
  })

  it('revokes one session and drops it from the list', async () => {
    render(<SessionList />)
    fireEvent.click(within(await rowOf('198.51.100.7')).getByText('Revoke Session'))

    await waitFor(() => expect(mockHttp.delete).toHaveBeenCalledWith('/api/v1/sessions/other'))
    expect(await screen.findByText('192.0.2.10')).toBeInTheDocument()
    expect(screen.queryByText('198.51.100.7')).not.toBeInTheDocument()
  })

  it('revokes every other session through the route the API serves', async () => {
    render(<SessionList />)
    fireEvent.click(await screen.findByText('Revoke All Others'))

    await waitFor(() => expect(mockHttp.delete).toHaveBeenCalledWith('/api/v1/sessions/'))
    expect(await screen.findByText('192.0.2.10')).toBeInTheDocument()
    expect(screen.queryByText('198.51.100.7')).not.toBeInTheDocument()
  })

  it('says so when a session could not be revoked', async () => {
    mockHttp.delete.mockRejectedValue(new Error('refused'))
    render(<SessionList />)
    fireEvent.click(await screen.findByText('Revoke All Others'))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not revoke the other sessions')
    expect(screen.getByText('198.51.100.7')).toBeInTheDocument()
  })

  it('shows an error, not an empty list, when the list cannot be read', async () => {
    mockHttp.get.mockRejectedValue(new Error('Network request failed'))
    render(<SessionList />)

    expect(await screen.findByText('Failed to Load Sessions')).toBeInTheDocument()
    expect(screen.queryByText('No active sessions')).not.toBeInTheDocument()
  })
})
