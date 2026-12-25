import React from 'react'
import { render, screen } from '@testing-library/react'

// Every list request fails here. No screen may answer that with "none".
jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const { Organizations } = jest.requireActual(
    '../../../packages/typescript-sdk/src/organizations'
  )
  const api = new FakeApi()
  return {
    api,
    januaClient: {
      http: api.http,
      auth: {
        getCurrentUser: async () => ({ id: 'user-1', email: 'member@example.invalid' }),
      },
      organizations: new Organizations(api.http),
    },
  }
})
jest.mock('@/lib/auth', () => ({ useAuth: () => ({ user: { is_admin: false } }) }))
jest.mock('next/navigation', () => ({
  useParams: () => ({ id: '00000000-0000-4000-8000-000000000001' }),
  useRouter: () => ({ push: jest.fn(), replace: jest.fn() }),
  useSearchParams: () => new URLSearchParams(''),
}))
jest.mock('@/components/audit/audit-stream', () => ({ AuditStream: () => null }))

import AlertsPage from './settings/alerts/page'
import AuditLogsPage from './audit-logs/page'
import BillingPage from './settings/billing/page'
import RolesPage from './settings/roles/page'
import { ConsentRecords, RequestHistory } from './compliance/components'

beforeEach(() => {
  jest.spyOn(console, 'error').mockImplementation(() => {})
})

describe('a list that did not load', () => {
  it.each([
    [
      'alerts',
      <AlertsPage key="alerts" />,
      ['Active alerts', 'Notification channels', 'Alert rules'],
      /no active alerts|checks are passing|no notification channels|no custom alert rules/i,
    ],
    ['audit logs', <AuditLogsPage key="audit" />, ['The audit logs'], /no audit logs found/i],
    [
      'billing',
      <BillingPage key="billing" />,
      ['Your payment methods', 'Your invoices'],
      /no payment methods|no invoices yet/i,
    ],
    ['roles', <RolesPage key="roles" />, ['Roles'], /no custom roles yet/i],
    [
      'data requests',
      <RequestHistory key="requests" requests={[]} failed onRefresh={() => {}} />,
      ['Your data requests'],
      /no data requests/i,
    ],
    [
      'consents',
      <ConsentRecords key="consents" consents={[]} failed onRetry={() => {}} onWithdraw={() => {}} />,
      ['Your consent records'],
      /no consent records/i,
    ],
  ])('is not shown as empty: %s', async (_name, screenUnderTest, missing, claimsNone) => {
    render(screenUnderTest)
    for (const what of missing) {
      expect(await screen.findByText(`${what} could not be loaded.`)).toBeInTheDocument()
    }
    expect(screen.queryByText(claimsNone)).not.toBeInTheDocument()
  })
})
