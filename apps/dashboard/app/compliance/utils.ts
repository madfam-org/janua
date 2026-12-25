import { parseApiDate } from '@/lib/dates'

// Compliance utilities

export function formatDate(dateString: string): string {
  return parseApiDate(dateString).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}
