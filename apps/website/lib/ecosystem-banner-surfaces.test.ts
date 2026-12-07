// Guards the MADFAM ecosystem banner rules on this site:
//   - UI-6 (2026-12-06): it never renders inside an app (here: the interactive
//     demo of Janua's sign-in, sign-up, MFA, profile and admin screens);
//   - CS-3 (2026-12-06, RFC 0079): never as the ticker of every product;
//   - L-3 (2026-12-06, RFC 0079 R0): one worded offer, Enclii Sovereign
//     (`enclii__pro`), on the eleven marketing pages R0 named, until its review
//     date (CS-14).
//
// The guard fails when:
//   - a route starts rendering the offer without this file's pinned list being
//     changed too (two edits, so it cannot happen by accident);
//   - a path that looks like an app surface is put on the list at all;
//   - the ticker is imported anywhere, or the offer is mounted anywhere but the
//     one gated mount in the footer, or the mount stops asking the gate;
//   - the pinned placement (id, offer, decision record, review date, link)
//     changes, or its wording prints a price;
//   - the review date has passed: an expired placement comes off (CS-14).
import { readFileSync, readdirSync } from 'node:fs'
import path from 'node:path'

import { ECOSYSTEM_BANNER_LANDING_PATHS, isEcosystemBannerSurface } from './ecosystem-banner-surfaces'
import offer from './ecosystem-offer.json'

const ROOT = path.resolve(__dirname, '..')
const APP = path.join(ROOT, 'app')
const SOURCE_DIRS = ['app', 'components', 'hooks', 'lib']

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? walk(full) : [full]
  })
}

const rel = (file: string) => path.relative(ROOT, file).split(path.sep).join('/')

/** Every page route of the site, as a URL path. Route groups `(name)` are not part of the URL. */
function pageRoutes(): string[] {
  return walk(APP)
    .filter((file) => /[\\/]page\.(tsx|ts|jsx|js)$/.test(file))
    .map((file) => {
      const segments = path
        .relative(APP, path.dirname(file))
        .split(path.sep)
        .filter((segment) => segment && !/^\(.*\)$/.test(segment))
      return `/${segments.join('/')}`
    })
    .sort()
}

function sourceFiles(): string[] {
  return SOURCE_DIRS.flatMap((dir) => walk(path.join(ROOT, dir))).filter(
    (file) => /\.(tsx|ts)$/.test(file) && !/\.test\.(tsx|ts)$/.test(file),
  )
}

// The only routes that may render the offer: the eleven marketing pages of
// owner ruling L-3. Changing this list is a product decision (an owner ruling),
// not a refactor.
const PINNED_BANNER_ROUTES: readonly string[] = [
  '/',
  '/about',
  '/blog',
  '/careers',
  '/contact',
  '/deploy/enclii',
  '/pricing',
  '/solutions/ecommerce',
  '/solutions/enterprise',
  '/solutions/healthcare',
  '/solutions/saas',
]

// The placement as ruled. Every field is pinned.
const PINNED_PLACEMENT = {
  placementId: 'rfc0079-l3-janua-enclii-pro',
  offer: 'enclii__pro',
  decisionRecord:
    'madfam-org/internal-devops:decisions/2026-12-06-offer-relations-r0-owner-rulings.md',
  reviewBy: '2027-03-06',
  linkHost: 'enclii.dev',
  utmSource: 'janua.dev',
} as const

// Segments that mark an app surface. None may ever render the banner or the offer.
const APP_SURFACE =
  /(^|\/)(auth|login|signin|sign-in|signup|sign-up|register|password-reset|verification|mfa|onboarding|dashboard|account|profile|security|settings|admin|organizations|rbac|sso|invitations|compliance|billing|checkout|portal|demo)(\/|$)/i

// A price, in any form the estate prints one: a currency sign or code, a figure
// (only «3D» is allowed), a period, or the word «free».
const PRICE = /[$€£]|\b(MXN|USD|EUR|IVA)\b|\d+(?!D\b)|\bper (month|year)\b|\/\s*(mo|month|yr|year)\b|\bfree\b/i

describe('ecosystem banner surfaces', () => {
  it('reads the route tree (a guard that read nothing must not pass)', () => {
    const routes = pageRoutes()
    expect(routes.length).toBeGreaterThanOrEqual(20)
    for (const expected of ['/', '/pricing', '/demo', '/demo/signin', '/demo/mfa']) {
      expect(routes).toContain(expected)
    }
  })

  it('renders on the pinned landing routes and on no other route', () => {
    expect(ECOSYSTEM_BANNER_LANDING_PATHS).toEqual(PINNED_BANNER_ROUTES)
    expect(pageRoutes().filter((route) => isEcosystemBannerSurface(route))).toEqual(
      PINNED_BANNER_ROUTES,
    )
  })

  it('never lists an app surface, pinned or not', () => {
    for (const route of PINNED_BANNER_ROUTES) {
      expect(route).not.toMatch(APP_SURFACE)
    }
    for (const route of pageRoutes().filter((r) => APP_SURFACE.test(r))) {
      expect(isEcosystemBannerSurface(route)).toBe(false)
    }
  })

  it('renders nothing on the demo of sign-in, sign-up and account screens', () => {
    for (const appPath of [
      '/demo',
      '/demo/',
      '/demo/signin',
      '/demo/signup',
      '/demo/mfa',
      '/demo/password-reset',
      '/demo/profile',
      '/demo/organizations',
    ]) {
      expect(isEcosystemBannerSurface(appPath)).toBe(false)
    }
  })

  it('renders nothing on an unknown, legal or missing path (default-deny)', () => {
    for (const unknown of ['/a-route-added-later', '/legal/privacy', '/legal/terms', '/legal/cookies', '/pricing/teams', '/blog/some-post', '', null, undefined]) {
      expect(isEcosystemBannerSurface(unknown)).toBe(false)
    }
  })

  it('matches a pinned path with or without a trailing slash', () => {
    expect(isEcosystemBannerSurface('/pricing/')).toBe(true)
    expect(isEcosystemBannerSurface('/')).toBe(true)
  })

  it('never imports the ticker, and has one gated mount of the offer, in the footer', () => {
    const sources = sourceFiles()
    const read = (file: string) => readFileSync(file, 'utf8')

    // The vendored ticker stays in the tree but no source may import it (CS-3).
    expect(sources.filter((file) => /from ['"]@\/vendor\/ecosystem-banner['"]/.test(read(file))).map(rel)).toEqual([])

    // The offer component is used only by the gated mount.
    expect(
      sources
        .filter((file) => !file.endsWith(`${path.sep}EcosystemOffer.tsx`))
        .filter((file) => /from ['"]@\/components\/EcosystemOffer['"]/.test(read(file)))
        .map(rel),
    ).toEqual(['components/EcosystemOfferClient.tsx'])

    const mount = read(path.join(ROOT, 'components', 'EcosystemOfferClient.tsx'))
    expect(mount).toMatch(/if \(!isEcosystemBannerSurface\(pathname\)\) return null/)

    // The gated mount is placed once: in the footer, after Janua's own ask.
    expect(
      sources
        .filter((file) => !file.endsWith(`${path.sep}EcosystemOfferClient.tsx`))
        .filter((file) => /<EcosystemOfferClient\b/.test(read(file)))
        .map(rel),
    ).toEqual(['components/footer.tsx'])
  })
})

describe('ecosystem offer placement (RFC 0079 L-3)', () => {
  it('pins the ruled placement id, offer, decision record and review date', () => {
    expect(offer.placementId).toBe(PINNED_PLACEMENT.placementId)
    expect(offer.offer).toBe(PINNED_PLACEMENT.offer)
    expect(offer.decisionRecord).toBe(PINNED_PLACEMENT.decisionRecord)
    expect(offer.reviewBy).toBe(PINNED_PLACEMENT.reviewBy)
    expect(offer.paths).toEqual(PINNED_BANNER_ROUTES)
  })

  it('links to the offer with the placement id as utm_content', () => {
    const url = new URL(offer.href)
    expect(url.protocol).toBe('https:')
    expect(url.hostname).toBe(PINNED_PLACEMENT.linkHost)
    expect(url.searchParams.get('utm_content')).toBe(PINNED_PLACEMENT.placementId)
    expect(url.searchParams.get('utm_source')).toBe(PINNED_PLACEMENT.utmSource)
    expect(url.searchParams.get('utm_medium')).toBe('ecosystem')
    expect(url.searchParams.get('utm_campaign')).toBe('banner')
  })

  it('is worded in English, the site language, and prints no price', () => {
    expect(offer.lang).toBe('en')
    for (const text of Object.values(offer.wording)) {
      expect(text).not.toMatch(PRICE)
    }
  })

  it('is still inside its review date (CS-14: an expired placement comes off)', () => {
    const today = new Date().toISOString().slice(0, 10)
    if (today > offer.reviewBy) {
      throw new Error(
        `Placement ${offer.placementId} passed its review date ${offer.reviewBy} (CS-14). ` +
          'Take the offer off (empty the paths in lib/ecosystem-offer.json and this test) ' +
          'or record a new owner ruling with a new review date.',
      )
    }
    expect(offer.reviewBy).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })
})
