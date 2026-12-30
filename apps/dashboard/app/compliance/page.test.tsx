import React from 'react'
import { configure, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const api = new FakeApi()
  return { api, januaClient: { http: api.http } }
})

import CompliancePage from './page'

const { api } = jest.requireMock('@/lib/janua-client')

// These render whole pages, which can take seconds on a busy machine.
jest.setTimeout(20_000)
configure({ asyncUtilTimeout: 5000 })

// Answers shaped as apps/api/app/routers/v1/compliance.py returns them.
const answer = (data: unknown = null) => ({ success: true, message: 'ok', data })
const SETTINGS = {
  email_marketing: false,
  email_product_updates: true,
  email_security_alerts: true,
  analytics_tracking: true,
  personalization: true,
  third_party_sharing: false,
  profile_visibility: 'private',
  essential_cookies: true,
  functional_cookies: true,
  analytics_cookies: false,
  marketing_cookies: false,
  updated_at: '2026-12-24T18:00:00',
}
const CONSENT = {
  id: 'consent-1',
  consent_type: 'third_party',
  purpose: 'Partner newsletter',
  status: 'given',
  legal_basis: 'consent',
  given_at: '2026-12-20T12:00:00',
  withdrawn_at: null,
}
const BASE = '/api/v1/compliance'

let stored: typeof SETTINGS
let consents: object[]

beforeEach(() => {
  stored = SETTINGS
  consents = [CONSENT]
  api.reset({
    [`GET ${BASE}/privacy-settings`]: () => answer({ privacy_settings: stored }),
    [`PUT ${BASE}/privacy-settings`]: ({ body }: any) => {
      stored = { ...stored, ...body }
      return answer()
    },
    [`GET ${BASE}/consent`]: () => answer({ consents }),
    [`POST ${BASE}/consent/withdraw`]: () => {
      consents = [{ ...CONSENT, status: 'withdrawn', withdrawn_at: '2026-12-24T18:00:00' }]
      return answer()
    },
    [`POST ${BASE}/data-subject-request`]: ({ body }: any) =>
      answer({
        request_id: 'DSR-20261224-TEST',
        request_type: body.request_type,
        status: 'received',
        response_due_date: '2027-01-23T18:00:00',
        received_at: '2026-12-24T18:00:00',
      }),
    [`GET ${BASE}/data-subject-request/DSR-20261224-TEST/data`]: () => answer({ profile: {} }),
  })
})

async function openTab(name: string) {
  render(<CompliancePage />)
  await userEvent.click(await screen.findByRole('tab', { name }))
}

describe('privacy settings', () => {
  it('shows the stored settings and saves a change under the names the API uses', async () => {
    render(<CompliancePage />)
    expect(await screen.findByRole('checkbox', { name: 'Analytics' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Marketing Emails' })).not.toBeChecked()
    expect(screen.getByRole('radio', { name: /^Private/ })).toBeChecked()

    await userEvent.click(screen.getByRole('checkbox', { name: 'Marketing Emails' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save Settings' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Privacy settings saved')
    expect(api.sent(`PUT ${BASE}/privacy-settings`)[0].body).toMatchObject({
      email_marketing: true,
      analytics_tracking: true,
    })
  })

  it('shows what the API holds when saving ends in an error', async () => {
    api.routes[`PUT ${BASE}/privacy-settings`] = () => {
      throw new Error('Failed to update privacy settings')
    }
    render(<CompliancePage />)
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Marketing Emails' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save Settings' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Failed to update privacy settings')
    expect(screen.getByRole('checkbox', { name: 'Marketing Emails' })).not.toBeChecked()
  })

  it('does not offer defaults to save when the settings did not load', async () => {
    delete api.routes[`GET ${BASE}/privacy-settings`]
    render(<CompliancePage />)
    expect(
      await screen.findByText('Your privacy settings could not be loaded.')
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save Settings' })).not.toBeInTheDocument()
  })
})

describe('consents', () => {
  it('lists the consents and withdraws the one that was chosen', async () => {
    await openTab('Consent Management')
    expect(screen.getByText('Partner newsletter')).toBeInTheDocument()
    expect(screen.getByText(/third party • Legal basis: consent • Given Dec 20, 2026/)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Withdraw' }))
    expect(await screen.findByText('Withdrawn')).toBeInTheDocument()
    expect(api.sent(`POST ${BASE}/consent/withdraw`)[0].body).toEqual({
      consent_type: 'third_party',
      purpose: 'Partner newsletter',
    })
    // The API leaves withdrawn consents out unless it is asked for them.
    expect(api.sent(`GET ${BASE}/consent`)[0].params).toEqual({ include_withdrawn: 'true' })
  })
})

describe('data requests', () => {
  it('sends the request and shows its number and date', async () => {
    await openTab('Data Requests')
    await userEvent.click(screen.getByRole('radio', { name: /Delete My Data/ }))
    await userEvent.type(screen.getByLabelText('Reason for Request'), 'Closing my account')
    await userEvent.click(screen.getByRole('button', { name: 'Submit Request' }))

    expect(await screen.findByText('DSR-20261224-TEST')).toBeInTheDocument()
    expect(screen.getByText('Jan 23, 2027')).toBeInTheDocument()
    expect(api.sent(`POST ${BASE}/data-subject-request`)).toHaveLength(1)
    expect(api.sent(`POST ${BASE}/data-subject-request`)[0].body).toEqual({
      request_type: 'erasure',
      description: 'Closing my account',
    })
    expect(screen.queryByRole('button', { name: 'Download my data' })).not.toBeInTheDocument()
  })

  it('downloads the data an access request asked for', async () => {
    const createObjectURL = jest.fn(() => 'blob:data')
    Object.assign(URL, { createObjectURL, revokeObjectURL: jest.fn() })
    const click = jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    await openTab('Data Requests')
    await userEvent.click(screen.getByRole('button', { name: 'Submit Request' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Download my data' }))

    await waitFor(() => expect(click).toHaveBeenCalledTimes(1))
    expect(createObjectURL).toHaveBeenCalledTimes(1)
    click.mockRestore()
  })

  it('does not claim success or failure it cannot know when the API answers with an error', async () => {
    api.routes[`POST ${BASE}/data-subject-request`] = () => {
      throw new Error('Failed to create data subject request')
    }
    await openTab('Data Requests')
    await userEvent.click(screen.getByRole('button', { name: 'Submit Request' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('may still have been saved')
    expect(screen.queryByText('Your request was saved')).not.toBeInTheDocument()
  })
})
