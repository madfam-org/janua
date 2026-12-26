import React from 'react'
import { configure, fireEvent, render, screen } from '@testing-library/react'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const api = new FakeApi()
  return { api, januaClient: { http: api.http } }
})

import RolesPage from './page'

const { api } = jest.requireMock('@/lib/janua-client')

// These render whole pages, which can take seconds on a busy machine.
jest.setTimeout(20_000)
configure({ asyncUtilTimeout: 5000 })

it('saves a change to a role, a cleared description included', async () => {
  // RoleResponse in apps/api/app/routers/v1/roles.py
  let role = {
    id: 'role-1',
    organization_id: 'org-1',
    name: 'Support',
    description: 'Old description',
    permissions: ['users:read'],
    is_system: false,
    created_at: '2026-12-01T12:00:00',
    updated_at: '2026-12-01T12:00:00',
  }
  api.reset({
    'GET /api/v1/roles': () => ({ items: [role], total: 1, page: 1, per_page: 20 }),
    'GET /api/v1/roles/system': () => [],
    'GET /api/v1/roles/permissions': () => [],
    'PATCH /api/v1/roles/role-1': ({ body }: any) => (role = { ...role, ...body }),
  })
  render(<RolesPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Edit' }))
  fireEvent.change(screen.getByLabelText('Role Name'), { target: { value: 'Helpdesk' } })
  fireEvent.change(screen.getByLabelText('Description'), { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))

  expect(await screen.findByText('Role updated successfully')).toBeInTheDocument()
  expect(await screen.findByText('Helpdesk')).toBeInTheDocument()
  expect(screen.queryByText('Old description')).not.toBeInTheDocument()
})
