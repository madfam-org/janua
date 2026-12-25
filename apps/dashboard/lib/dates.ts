/**
 * Times from the Janua API.
 *
 * The API stores UTC and sends it without a zone ("2026-12-24T23:58:00").
 * JavaScript reads such a string as local time, so west of Greenwich every
 * event looks hours more recent than it is. Read API times through here.
 */

const TIME_WITHOUT_ZONE = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/

/**
 * Parse a time from the API, reading one without a zone as UTC. A missing or
 * malformed value gives an invalid date, never an exception.
 */
export function parseApiDate(value: string | null | undefined): Date {
  if (!value) return new Date(NaN)
  return new Date(TIME_WITHOUT_ZONE.test(value) ? `${value.replace(' ', 'T')}Z` : value)
}
