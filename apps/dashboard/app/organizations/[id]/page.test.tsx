import React from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useParams, useSearchParams } from 'next/navigation'
import OrganizationDetailPage from './page'
import { januaClient } from '@/lib/janua-client'

/**
 * Changing a member's role from the Members tab. The API is the authority and
 * lists memberships without names or emails, so these tests pin what the page
 * does with its answers: everyone can be told apart, a role the page does not
 * know is shown as it is, and a refusal is said.
 */

jest.mock('@/components/organizations/administered-apps', () => ({
  AdministeredApps: () => null,
}))

jest.mock('@/lib/janua-client', () => ({
  januaClient: {
    organizations: {
      getOrganization: jest.fn(),
      listMembers: jest.fn(),
      listRoles: jest.fn(),
      updateMemberRole: jest.fn(),
    },
  },
}))

const api = januaClient.organizations as unknown as Record<string, jest.Mock>

const ORG = '0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0'
const OWNER = '11111111-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
const PERSON = '22222222-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
const PERSON_LABEL = 'Member 22222222'

function membership(user_id: string, role: string) {
  return { id: `m-${user_id}`, user_id, role, joined_at: '2026-09-02T12:00:00Z' }
}

async function openMembers(role = 'member') {
  api.listMembers.mockResolvedValue([membership(OWNER, 'owner'), membership(PERSON, role)])
  render(<OrganizationDetailPage />)
  fireEvent.click(await screen.findByRole('button', { name: `Role of ${PERSON_LABEL}: ${role}` }))
  return screen.getByRole('combobox', { name: `Change role for ${PERSON_LABEL}` })
}

describe('OrganizationDetailPage, changing a role', () => {
  beforeEach(() => {
    jest.clearAllMocks()
    jest.spyOn(console, 'error').mockImplementation(() => {})
    ;(useParams as jest.Mock).mockReturnValue({ id: ORG })
    ;(useSearchParams as jest.Mock).mockReturnValue(new URLSearchParams('tab=members'))
    api.getOrganization.mockResolvedValue({
      id: ORG,
      name: 'Fixture',
      slug: 'fixture',
      owner: { id: OWNER, email: 'owner@example.com' },
      created_at: '2026-09-01T12:00:00Z',
    })
    api.listRoles.mockRejectedValue(new Error('not served'))
    api.updateMemberRole.mockResolvedValue({})
  })

  afterEach(() => jest.restoreAllMocks())

  it('saves the chosen role, says so and reads the list again', async () => {
    const select = await openMembers()
    fireEvent.change(select, { target: { value: 'admin' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save role' }))

    expect(await screen.findByRole('status')).toHaveTextContent(
      `${PERSON_LABEL} now has the role admin.`
    )
    expect(api.updateMemberRole).toHaveBeenCalledWith(ORG, PERSON, 'admin')
    expect(api.listMembers).toHaveBeenCalledTimes(2)
  })

  it('shows a role it does not know as it is, not as Member', async () => {
    const select = await openMembers('product:older-text')

    expect(select).toHaveValue('product:older-text')
    expect(screen.getByRole('button', { name: 'Save role' })).toBeDisabled()
  })

  it.each([
    [400, 'That role cannot be set here.'],
    [403, 'Not allowed.'],
    [404, 'That person is not an active member'],
    [500, 'The role was not changed.'],
  ])('says why a change was refused (%s)', async (statusCode, text) => {
    api.updateMemberRole.mockRejectedValue(Object.assign(new Error('x'), { statusCode }))
    const select = await openMembers()
    fireEvent.change(select, { target: { value: 'admin' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save role' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(text)
    await waitFor(() => expect(select).toHaveValue('admin'))
  })

  it('knows the owner from the answer, and keeps their role closed', async () => {
    await openMembers()

    expect(screen.getByText('owner@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Role of owner@example.com: owner' })).toBeDisabled()
  })
})
