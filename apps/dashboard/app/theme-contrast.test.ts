import { readFileSync } from 'fs'
import { join } from 'path'

const css = readFileSync(join(__dirname, 'globals.css'), 'utf8')

type Rgb = [number, number, number]

/** A token's colour in one theme, from its `H S% L%` value in globals.css. */
function token(theme: ':root' | '.dark', name: string): Rgb {
  const block = css.slice(css.indexOf(`${theme} {`))
  const match = block.match(new RegExp(`--${name}: ([\\d.]+) ([\\d.]+)% ([\\d.]+)%`))
  if (!match) throw new Error(`no --${name} in ${theme}`)
  const [h, s, l] = [Number(match[1]), Number(match[2]) / 100, Number(match[3]) / 100]
  const channel = (n: number) => {
    const k = (n + h / 30) % 12
    return l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))
  }
  return [channel(0), channel(8), channel(4)]
}

const over = (top: Rgb, bottom: Rgb, alpha: number) =>
  top.map((c, i) => c * alpha + bottom[i] * (1 - alpha)) as Rgb

function contrast(a: Rgb, b: Rgb) {
  const luminance = (c: Rgb) =>
    c
      .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4))
      .reduce((sum, x, i) => sum + x * [0.2126, 0.7152, 0.0722][i], 0)
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (light + 0.05) / (dark + 0.05)
}

describe.each([':root', '.dark'] as const)('error text in %s', (theme) => {
  const text = token(theme, 'destructive-text')
  const page = token(theme, 'background')
  const fill = token(theme, 'destructive')

  // The surfaces error messages sit on: the page, and red tints of 10% and 15%.
  it.each([0, 0.1, 0.15])('is readable over a %d red tint', (alpha) => {
    expect(contrast(text, over(fill, page, alpha))).toBeGreaterThanOrEqual(4.5)
  })
})
