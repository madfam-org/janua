import React from 'react'
import { render, screen } from '@testing-library/react'

const mockGetActivityLogs = jest.fn()
jest.mock('@/lib/janua-client', () => ({
  januaClient: { admin: { getActivityLogs: (...args: unknown[]) => mockGetActivityLogs(...args) } },
}))

import { RecentActivity } from './recent-activity'

/** A time as the API sends it: UTC, with no zone. */
const minutesAgo = (minutes: number) =>
  new Date(Date.now() - minutes * 60_000).toISOString().replace('Z', '')

const signin = (id: string, minutes: number) => ({
  id,
  user_id: 'user-1',
  user_email: `${id}@example.test`,
  action: 'signin',
  details: { method: 'password' },
  created_at: minutesAgo(minutes),
})

describe('RecentActivity', () => {
  it('shows how long ago each event was', async () => {
    mockGetActivityLogs.mockResolvedValue({
      data: [signin('now', 0), signin('ninety-minutes', 90), signin('seven-hours', 7 * 60 + 5)],
    })

    render(<RecentActivity />)

    expect(await screen.findByText('now@example.test')).toBeInTheDocument()
    expect(screen.getAllByText('Just now')).toHaveLength(1)
    expect(screen.getByText('1 hour ago')).toBeInTheDocument()
    expect(screen.getByText('7 hours ago')).toBeInTheDocument()
  })
})
