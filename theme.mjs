// node theme.mjs <before|after> <base url> <package.json that has @playwright/test> <output folder>
import { createRequire } from 'module'
import fs from 'fs'
import path from 'path'
const [, , which, base, pkg, outArg] = process.argv
const { chromium } = createRequire(pkg)('@playwright/test')
const out = path.resolve(outArg); fs.mkdirSync(out, { recursive: true })
const pages = ['', 'about', 'contact', 'pricing', 'careers', 'solutions/ecommerce', 'demo']
const CLICKS = { system: 0, light: 1, dark: 2 } // the button goes System -> Light -> Dark
const jobs = []
for (const page of pages) for (const sys of ['light', 'dark']) for (const pick of ['system', 'light', 'dark']) jobs.push({ page, sys, pick, w: 1280, h: 900 })
for (const sys of ['light', 'dark']) for (const pick of ['light', 'dark']) jobs.push({ page: 'careers', sys, pick, w: 390, h: 844 })
const measure = () => {
  const cv = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true }), memo = {}
  const rgba = c => memo[c] ??= (cv.clearRect(0, 0, 1, 1), cv.fillStyle = c, cv.fillRect(0, 0, 1, 1), [...cv.getImageData(0, 0, 1, 1).data])
  const lum = ([r, g, b]) => { const f = v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b) }
  const over = (t, u) => { const a = t[3] / 255; return [0, 1, 2].map(i => t[i] * a + u[i] * (1 - a)).concat(255) }
  const toggle = document.querySelector('button[aria-label^="Current theme"]')
  const style = [], low = []
  for (const e of document.body.querySelectorAll('*')) {
    if (toggle?.contains(e) || ['SCRIPT', 'STYLE', 'NEXT-ROUTE-ANNOUNCER'].includes(e.tagName) || !e.getClientRects().length) continue
    const c = getComputedStyle(e), foot = !!e.closest('footer')
    style.push([e.tagName + (foot ? ':footer' : ''), c.color, c.backgroundColor, c.borderTopColor, c.backgroundImage].join('|'))
    const text = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data.trim()).join(' ').trim()
    if (!text || c.visibility === 'hidden' || rgba(c.color)[3] === 0) continue
    const layers = []; let n = e, picture = false
    for (; n; n = n.parentElement) { const s = getComputedStyle(n), b = rgba(s.backgroundColor); if (s.backgroundImage !== 'none') { picture = true; break } if (b[3]) layers.push(b); if (b[3] === 255) break }
    if (picture) continue
    let bg = [255, 255, 255, 255]; for (const l of layers.reverse()) bg = over(l, bg)
    const a = lum(over(rgba(c.color), bg)), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
    const px = parseFloat(c.fontSize), big = px >= 24 || (px >= 18.66 && +c.fontWeight >= 700)
    if (ratio < (big ? 3 : 4.5)) low.push({ ratio: +ratio.toFixed(2), foot, tag: e.tagName, text: text.slice(0, 50) })
  }
  return { htmlDark: document.documentElement.classList.contains('dark'), button: toggle?.getAttribute('aria-label'), style, low, sideways: document.documentElement.scrollWidth > innerWidth }
}
const b = await chromium.launch(); const results = []; let failed = 0
async function run({ page, sys, pick, w, h }) {
  const ctx = await b.newContext({ viewport: { width: w, height: h }, colorScheme: sys, reducedMotion: 'reduce' })
  const p = await ctx.newPage(); const errors = []; p.on('pageerror', e => errors.push(e.message))
  const r = await p.goto(`${base}/${page}`, { waitUntil: 'load', timeout: 30000 })
  await p.evaluate(() => document.fonts.ready)
  const btn = p.locator('button[aria-label^="Current theme"]'); await btn.waitFor({ timeout: 10000 })
  for (let i = 0; i < CLICKS[pick]; i++) { await btn.click(); await p.waitForTimeout(120) }
  const H = await p.evaluate(() => document.body.scrollHeight)
  for (let y = 0; y < H; y += 700) { await p.evaluate(v => window.scrollTo({ top: v, behavior: 'instant' }), y); await p.waitForTimeout(70) }
  await p.waitForTimeout(800)
  const name = `${which}-${page.replace('/', '-') || 'home'}-system_${sys}-button_${pick}${w < 500 ? '-mobile' : ''}`
  const m = await p.evaluate(measure)
  const block = p.locator('footer h3', { hasText: 'Build with open identity' })
  let docs = null
  if (page === 'careers' && await block.count()) {
    await block.scrollIntoViewIfNeeded(); await p.waitForTimeout(700)
    await p.locator('footer > div > div').first().screenshot({ path: `${out}/${name}-footer.png` })
    const d = p.locator('footer a', { hasText: 'Documentation' }).first(); const look = () => d.evaluate(e => { const c = getComputedStyle(e); return [c.color, c.backgroundColor] })
    docs = { rest: await look() }; await d.hover(); await p.waitForTimeout(350); docs.hover = await look(); await p.mouse.move(0, 0)
  }
  await p.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' })); await p.waitForTimeout(250)
  await p.screenshot({ path: `${out}/${name}.png` })
  let afterReload = null
  if (page === 'careers' && pick !== 'system') { await p.reload({ waitUntil: 'load' }); await btn.waitFor(); afterReload = await p.evaluate(() => document.documentElement.classList.contains('dark') ? 'dark' : 'light') }
  results.push({ name, page: page || 'home', sys, pick, mobile: w < 500, status: r.status(), errors, docs, afterReload, ...m })
  await ctx.close()
}
await Promise.all([0, 1, 2, 3].map(async () => { for (let j; (j = jobs.shift());) await run(j).catch(e => { failed++; console.log('FAILED', JSON.stringify(j), e.message.split('\n')[0]) }) }))
await b.close(); fs.writeFileSync(`${out}/${which}.json`, JSON.stringify(results))
console.log(`${results.length} views measured, ${failed} failed`); process.exit(failed ? 1 : 0)
