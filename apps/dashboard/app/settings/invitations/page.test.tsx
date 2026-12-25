import React from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const { Organizations } = jest.requireActual(
    '../../../../../packages/typescript-sdk/src/organizations'
  )
  const api = new FakeApi()
  return { api, januaClient: { http: api.http, organizations: new Organizations(api.http) } }
})

import InvitationsPage from './page'

const { api } = jest.requireMock('@/lib/janua-client')

/** An invitation as `InvitationResponse` in apps/api/app/models/invitation.py sends it. */
const invitation = (over: Record<string, unknown> = {}) => ({
  id: 'inv-1',
  organization_id: 'org-1',
  email: 'first@example.invalid',
  role: 'member',
  status: 'accepted',
  invited_by: 'user-1',
  message: null,
  expires_at: '2026-12-08T12:00:00',
  created_at: '2026-12-01T12:00:00',
  invite_url: '',
  email_sent: true,
  email_status: 'acknowledged',
  ...over,
})

const organizations = (...names: string[]) => () => ({
  organizations: names.map((name, i) => ({ id: `org-${i + 1}`, name, slug: `org-${i + 1}` })),
  total: names.length,
  page: 1,
  per_page: 100,
})

beforeEach(() => {
  jest.spyOn(console, 'error').mockImplementation(() => {})
  api.reset({
    'GET /api/v1/invitations/': () => ({
      invitations: [invitation()],
      total: 140,
      pending_count: 31,
      accepted_count: 92,
      expired_count: 17,
    }),
    'GET /api/v1/organizations/': organizations('First'),
    'POST /api/v1/invitations/': ({ body }: any) => invitation({ ...body, status: 'pending' }),
  })
})

const typeEmail = async (email: string) =>
  fireEvent.change(await screen.findByLabelText('Email Address'), { target: { value: email } })
const sendButton = () => screen.getByRole('button', { name: 'Send Invitation' })

describe('invitations', () => {
  it('lists invitations and counts all of them, not only the ones on the page', async () => {
    render(<InvitationsPage />)
    expect(await screen.findByText('first@example.invalid')).toBeInTheDocument()
    for (const count of ['140', '31', '92', '17']) {
      expect(screen.getByText(count)).toBeInTheDocument()
    }
  })

  it('says the list did not load, never that there are none', async () => {
    api.routes['GET /api/v1/invitations/'] = () => {
      throw new Error('Network request failed')
    }
    render(<InvitationsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Your invitations could not be loaded.'
    )
    expect(screen.queryByText('No invitations found')).not.toBeInTheDocument()
    expect(screen.queryByText('0')).not.toBeInTheDocument()
  })

  it('names the organization the API requires, and says the email was sent', async () => {
    render(<InvitationsPage />)
    await typeEmail('new@example.invalid')
    await waitFor(() => expect(sendButton()).toBeEnabled())
    fireEvent.click(sendButton())
    expect(await screen.findByText('Invitation sent to new@example.invalid.')).toBeInTheDocument()
    expect(api.sent('POST /api/v1/invitations/')).toHaveLength(1)
    expect(api.sent('POST /api/v1/invitations/')[0].body).toMatchObject({
      organization_id: 'org-1',
      email: 'new@example.invalid',
      role: 'member',
    })
  })

  it('does not claim an email went out when the API could not confirm it', async () => {
    api.routes['POST /api/v1/invitations/'] = ({ body }: any) =>
      invitation({ ...body, status: 'pending', email_sent: false, email_status: 'unconfirmed' })
    render(<InvitationsPage />)
    await typeEmail('new@example.invalid')
    await waitFor(() => expect(sendButton()).toBeEnabled())
    fireEvent.click(sendButton())
    expect(await screen.findByText(/the email could not be confirmed/)).toBeInTheDocument()
    expect(screen.queryByText(/Invitation sent to/)).not.toBeInTheDocument()
  })

  it('cannot send until one of several organizations is chosen', async () => {
    api.routes['GET /api/v1/organizations/'] = organizations('First', 'Second')
    render(<InvitationsPage />)
    await typeEmail('new@example.invalid')
    const choice = await screen.findByLabelText('Organization')
    expect(choice).toHaveValue('')
    expect(sendButton()).toBeDisabled()

    fireEvent.change(choice, { target: { value: 'org-2' } })
    fireEvent.click(sendButton())
    await waitFor(() => expect(api.sent('POST /api/v1/invitations/')).toHaveLength(1))
    expect(api.sent('POST /api/v1/invitations/')[0].body.organization_id).toBe('org-2')
  })

  it('cannot send when the organizations did not load, and says why', async () => {
    delete api.routes['GET /api/v1/organizations/']
    render(<InvitationsPage />)
    await typeEmail('new@example.invalid')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Your organizations could not be loaded'
    )
    expect(sendButton()).toBeDisabled()
  })
})
