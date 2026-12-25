import React from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const api = new FakeApi()
  return { api, januaClient: { http: api.http } }
})

import { AuditList } from './audit-list'

const { api } = jest.requireMock('@/lib/janua-client')

beforeEach(() => {
  jest.spyOn(console, 'error').mockImplementation(() => {})
  api.reset({
    'GET /api/v1/audit-logs/': () => ({ logs: [], total: 0, has_more: false, cursor: null }),
    'GET /api/v1/audit-logs/stats': () => ({ total_events: 0, events_by_action: {}, unique_users: 0 }),
    'GET /api/v1/audit-logs/actions/list': () => ({
      actions: ['login', 'logout'],
      counts: { login: 4, logout: 2 },
    }),
  })
})

describe('audit log action filter', () => {
  it('offers the actions the API names and asks for the one just chosen', async () => {
    render(<AuditList />)
    fireEvent.click(await screen.findByRole('button', { name: /filter/i }))
    const filter = await screen.findByLabelText('Action Type:')
    await waitFor(() =>
      expect(within(filter).getAllByRole('option').map((o) => o.textContent)).toEqual([
        'All Actions',
        'login',
        'logout',
      ])
    )

    const lastAsked = () => api.sent('GET /api/v1/audit-logs/').at(-1).params.action
    fireEvent.change(filter, { target: { value: 'login' } })
    await waitFor(() => expect(lastAsked()).toBe('login'))
  })
})
