import { parseApiDate } from './dates'

describe('parseApiDate', () => {
  it('runs in a zone where reading UTC as local time is wrong', () => {
    expect(new Date('2026-12-24T23:58:00').toISOString()).not.toBe('2026-12-24T23:58:00.000Z')
  })

  it.each([
    ['2026-12-24T23:58:00', '2026-12-24T23:58:00.000Z'],
    ['2026-12-24T23:58:00.123456', '2026-12-24T23:58:00.123Z'],
    ['2026-12-24 23:58:00', '2026-12-24T23:58:00.000Z'],
    ['2026-12-24T23:58', '2026-12-24T23:58:00.000Z'],
  ])('reads %s, which has no zone, as UTC', (value, expected) => {
    expect(parseApiDate(value).toISOString()).toBe(expected)
  })

  it.each([
    ['2026-12-24T23:58:00Z', '2026-12-24T23:58:00.000Z'],
    ['2026-12-24T17:58:00-06:00', '2026-12-24T23:58:00.000Z'],
    ['2026-12-24T23:58:00.5+00:00', '2026-12-24T23:58:00.500Z'],
    ['2026-12-24', '2026-12-24T00:00:00.000Z'],
  ])('leaves %s as it is', (value, expected) => {
    expect(parseApiDate(value).toISOString()).toBe(expected)
  })

  it.each(['soon', '', null, undefined])('gives an invalid date for %p instead of throwing', (value) => {
    expect(Number.isNaN(parseApiDate(value).getTime())).toBe(true)
  })
})
