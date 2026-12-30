import React from 'react'
import { configure, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

jest.mock('@/lib/janua-client', () => {
  const { FakeApi } = jest.requireActual('@/lib/testing/fake-api')
  const api = new FakeApi()
  return { api, januaClient: { http: api.http } }
})

import AlertsPage from './page'

const { api } = jest.requireMock('@/lib/janua-client')

// These render whole pages, which can take seconds on a busy machine.
jest.setTimeout(20_000)
configure({ asyncUtilTimeout: 5000 })

// Answers shaped as apps/api/app/routers/v1/alerts.py returns them.
const ALERT = {
  alert_id: 'alert-1',
  rule_id: 'high_error_rate',
  severity: 'critical',
  status: 'triggered',
  title: 'High Error Rate',
  description: 'Error rate is above acceptable threshold',
  metric_value: 0.2,
  threshold_value: 0.05,
  triggered_at: '2026-12-24T18:00:00.123456',
  acknowledged_at: null,
  acknowledged_by: null,
  context: {},
  notifications_sent: [],
}
const RULE = {
  rule_id: 'high_error_rate',
  name: 'High Error Rate',
  description: 'Error rate is above acceptable threshold',
  severity: 'critical',
  metric_name: 'error_rate',
  threshold_value: 0.05,
  comparison_operator: '>',
  evaluation_window: 300,
  trigger_count: 2,
  cooldown_period: 300,
  enabled: true,
  channels: ['email'],
  conditions: {},
  metadata: {},
}
const CHANNEL = {
  channel_id: 'channel-1',
  channel_type: 'slack',
  name: 'On-call room',
  config: { webhook_url: '[MASKED]' },
  enabled: false,
  rate_limit: 10,
}

function serve({
  status = 'healthy',
  alerts = [] as object[],
  rules = [RULE] as object[],
  channels = [] as object[],
} = {}) {
  let open = alerts
  api.reset({
    'GET /api/v1/alerts/health': () => ({ status, active_alerts: open.length }),
    'GET /api/v1/alerts/active': () => open,
    'GET /api/v1/alerts/rules': () => rules,
    'GET /api/v1/alerts/channels': () => channels,
    'POST /api/v1/alerts/alert-1/acknowledge': () => {
      open = open.map((alert) => ({ ...alert, acknowledged_at: '2026-12-24T18:05:00' }))
      return { message: 'Alert acknowledged successfully' }
    },
    'POST /api/v1/alerts/alert-1/resolve': () => {
      open = []
      return { message: 'Alert resolved successfully' }
    },
  })
}

describe('Security Alerts', () => {
  it('shows what the API sends for alerts, rules and channels', async () => {
    serve({ alerts: [ALERT], channels: [CHANNEL] })
    render(<AlertsPage />)

    expect(
      await screen.findByText(new Date('2026-12-24T18:00:00.123Z').toLocaleString())
    ).toBeInTheDocument()
    expect(screen.getByText('error_rate > 0.05')).toBeInTheDocument()
    const channel = screen.getByText('On-call room').parentElement!.parentElement!
    expect(within(channel).getByText('slack')).toBeInTheDocument()
    expect(within(channel).getByText('Off')).toBeInTheDocument()
    expect(screen.queryByText(/alerting is not running/i)).not.toBeInTheDocument()
  })

  it('acknowledges and then resolves the alert that was chosen', async () => {
    serve({ alerts: [ALERT] })
    render(<AlertsPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Acknowledge' }))
    expect(await screen.findByText('Alert acknowledged')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Acknowledge' })).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Resolve' }))
    expect(await screen.findByText('No active alerts')).toBeInTheDocument()
  })

  it('says so when an alert could not be resolved, and keeps it', async () => {
    serve({ alerts: [ALERT] })
    api.routes['POST /api/v1/alerts/alert-1/resolve'] = () => {
      throw new Error('Alert not found')
    }
    render(<AlertsPage />)

    await userEvent.click(await screen.findByRole('button', { name: 'Resolve' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Alert not found')
    expect(screen.getByRole('button', { name: 'Resolve' })).toBeInTheDocument()
  })

  it('says that nothing is being checked while alerting is not running', async () => {
    serve({ status: 'stopped' })
    render(<AlertsPage />)

    expect(await screen.findByText('Alerting is not running on this server')).toBeInTheDocument()
    expect(screen.queryByText(/checks are passing|always active/i)).not.toBeInTheDocument()
  })

  it('does not assume alerting is running when its status did not load', async () => {
    serve()
    delete api.routes['GET /api/v1/alerts/health']
    render(<AlertsPage />)

    expect(
      await screen.findByText('Janua could not tell whether alerting is running')
    ).toBeInTheDocument()
  })
})
