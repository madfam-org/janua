// node consoles.mjs <name> <url> <package.json that has @playwright/test> <output folder>
import { createRequire } from 'module'
import fs from 'fs'
import path from 'path'
const [, , name, url, pkg, outArg] = process.argv
const { chromium } = createRequire(path.resolve(pkg))('@playwright/test')
const out = path.resolve(outArg); fs.mkdirSync(out, { recursive: true })
const b = await chromium.launch()
for (const sys of ['light', 'dark']) {
  const p = await (await b.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: sys, reducedMotion: 'reduce' })).newPage()
  const errors = []; p.on('pageerror', e => errors.push(e.message.slice(0, 120)))
  const r = await p.goto(url, { waitUntil: 'load' })
  const btn = p.locator('button[aria-label^="Current theme"]'); await btn.waitFor({ timeout: 10000 })
  for (const pick of ['System', 'Light', 'Dark']) {
    if (pick !== 'System') await btn.click()
    await p.waitForTimeout(400)
    const m = await p.evaluate(() => [document.documentElement.className, getComputedStyle(document.body).backgroundColor, getComputedStyle(document.body).color])
    console.log(JSON.stringify({ name, status: r.status(), computer: sys, chosen: pick, label: (await btn.getAttribute('aria-label')).slice(15, 21), page: m }))
    await p.screenshot({ path: `${out}/${name}-system_${sys}-button_${pick.toLowerCase()}.png` })
  }
  if (errors.length) console.log('page errors', errors.slice(0, 3))
}
await b.close()
