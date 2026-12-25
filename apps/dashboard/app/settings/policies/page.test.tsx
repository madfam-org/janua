import React from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const { Organizations } = jest.requireActual(
    '../../../../../packages/typescript-sdk/src/organizations'
  )
  const api = new FakeApi()
  return { api, januaClient: { http: api.http, organizations: new Organizations(api.http) } }
})

import PoliciesPage from './page'

const { api } = jest.requireMock('@/lib/janua-client')

/** A policy as `PolicyResponse` in apps/api/app/models/policy.py sends it. */
const policy = (id: string, over: Record<string, unknown> = {}) => ({
  id,
  tenant_id: 'org-1',
  organization_id: 'org-1',
  name: id,
  description: null,
  rules: {},
  effect: 'allow',
  priority: 0,
  enabled: true,
  version: 1,
  target_type: 'organization',
  target_id: null,
  resource_type: null,
  resource_pattern: null,
  actions: [],
  conditions: {},
  expires_at: null,
  created_at: '2026-12-01T12:00:00',
  updated_at: '2026-12-01T12:00:00',
  ...over,
})

const organizations = (...names: string[]) => () => ({
  organizations: names.map((name, i) => ({ id: `org-${i + 1}`, name, slug: `org-${i + 1}` })),
  total: names.length,
  page: 1,
  per_page: 100,
})

const READ_DOCS = policy('read-docs', { resource_pattern: 'documents:*', actions: ['read', 'list'] })

beforeEach(() => {
  jest.spyOn(console, 'error').mockImplementation(() => {})
  api.reset({
    'GET /api/v1/policies/': () => [READ_DOCS, policy('paused', { enabled: false, effect: 'deny' })],
    'GET /api/v1/organizations/': organizations('First'),
    'POST /api/v1/policies/': ({ body }: any) => policy('new', body),
    'PATCH /api/v1/policies/read-docs': ({ body }: any) => ({ ...READ_DOCS, ...body }),
  })
})

async function fillNewPolicy() {
  render(<PoliciesPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Create Policy' }))
  const dialog = await screen.findByRole('dialog')
  const type = (label: string, value: string) =>
    fireEvent.change(within(dialog).getByLabelText(label), { target: { value } })
  type('Name', 'finance only')
  type('Resource', 'invoices:*')
  type('Actions (comma-separated)', 'read, export')
  return { dialog, save: () => fireEvent.click(within(dialog).getByRole('button', { name: 'Create Policy' })) }
}

describe('policies', () => {
  it('lists policies as the API describes them', async () => {
    render(<PoliciesPage />)
    const row = (await screen.findByText('read-docs')).closest('tr')!
    expect(row).toHaveTextContent('documents:*')
    expect(row).toHaveTextContent('read, list')
    expect(within(row).getByText('Active')).toBeInTheDocument()
    const paused = screen.getByText('paused').closest('tr')!
    expect(within(paused).getByText('Inactive')).toBeInTheDocument()
    expect(within(paused).getByText('Deny')).toBeInTheDocument()
  })

  it('says the list did not load, never that there are no policies', async () => {
    api.routes['GET /api/v1/policies/'] = () => {
      throw new Error('Admin privileges required')
    }
    render(<PoliciesPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Your policies could not be loaded.Admin privileges required'
    )
    expect(screen.queryByText('No policies yet')).not.toBeInTheDocument()

    api.routes['GET /api/v1/policies/'] = () => [READ_DOCS]
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('read-docs')).toBeInTheDocument()
  })

  it('creates a policy the API will apply, in the only organization there is', async () => {
    const { save } = await fillNewPolicy()
    await waitFor(() => expect(api.sent('GET /api/v1/organizations/')).toHaveLength(1))
    save()
    await waitFor(() => expect(api.sent('POST /api/v1/policies/')).toHaveLength(1))
    expect(api.sent('POST /api/v1/policies/')[0].body).toEqual({
      organization_id: 'org-1',
      target_type: 'organization',
      name: 'finance only',
      description: null,
      effect: 'allow',
      resource_pattern: 'invoices:*',
      actions: ['read', 'export'],
      conditions: {},
    })
  })

  it('asks which organization when there are several, and creates nothing until told', async () => {
    api.routes['GET /api/v1/organizations/'] = organizations('First', 'Second')
    const { dialog, save } = await fillNewPolicy()
    const choice = await within(dialog).findByLabelText('Organization')
    save()
    expect(await within(dialog).findByText(/Choose the organization/)).toBeInTheDocument()
    expect(api.sent('POST /api/v1/policies/')).toHaveLength(0)

    fireEvent.change(choice, { target: { value: 'org-2' } })
    save()
    await waitFor(() => expect(api.sent('POST /api/v1/policies/')).toHaveLength(1))
    expect(api.sent('POST /api/v1/policies/')[0].body.organization_id).toBe('org-2')
  })

  it('edits a policy without moving it to another target', async () => {
    render(<PoliciesPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Edit read-docs' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByLabelText('Resource')).toHaveValue('documents:*')
    fireEvent.change(within(dialog).getByLabelText('Resource'), { target: { value: '' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save Changes' }))
    await waitFor(() => expect(api.sent('PATCH /api/v1/policies/read-docs')).toHaveLength(1))
    const { body } = api.sent('PATCH /api/v1/policies/read-docs')[0]
    expect(body).toMatchObject({ resource_pattern: null, actions: ['read', 'list'] })
    expect(body).not.toHaveProperty('target_type')
    expect(body).not.toHaveProperty('organization_id')
  })

  it('tests a request in the terms the API reads, and names what matched', async () => {
    api.routes['POST /api/v1/policies/evaluate'] = () => ({
      allowed: true,
      matched_policies: ['read-docs'],
      denied_by: null,
      reason: 'read-docs: Policy matched and allowed',
      metadata: {},
    })
    render(<PoliciesPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Test Policies' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Resource'), { target: { value: 'documents:7' } })
    fireEvent.change(within(dialog).getByLabelText('Action'), { target: { value: 'read' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Test' }))
    expect(await within(dialog).findByText('Allowed')).toBeInTheDocument()
    expect(within(dialog).getByText(/^read-docs$/)).toBeInTheDocument()
    expect(api.sent('POST /api/v1/policies/evaluate')[0].body).toEqual({
      resource_type: 'documents',
      resource_id: '7',
      action: 'read',
      context: {},
    })
  })
})
