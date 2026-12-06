// Guards the standing rule on the MADFAM ecosystem banner (2026-12-06): it never
// renders inside an app (here: the interactive demo of Janua's sign-in, sign-up,
// MFA, profile and admin screens); only on the landing paths of
// lib/ecosystem-banner-surfaces.ts.
//
// Since owner ruling CS-3 (2026-12-06, RFC 0079) the list is empty: the banner
// renders on no route at all until a single-offer placement is ruled.
//
// The guard fails when:
//   - a route starts rendering the banner without this file's pinned list
//     being changed too (two edits, so it cannot happen by accident);
//   - a path that looks like an app surface is put on the list at all;
//   - the banner component is imported anywhere but the one gated mount, or the
//     mount stops asking the gate.
import { readFileSync, readdirSync } from 'node:fs'
import path from 'node:path'

import { isEcosystemBannerSurface } from './ecosystem-banner-surfaces'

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

// The only routes that may render the banner: none since CS-3. Changing this
// list is a product decision (an owner-ruled single-offer placement), not a
// refactor.
const PINNED_BANNER_ROUTES: readonly string[] = []

// Segments that mark an app surface. None may ever render the banner.
const APP_SURFACE =
  /(^|\/)(auth|login|signin|sign-in|signup|sign-up|register|password-reset|verification|mfa|onboarding|dashboard|account|profile|security|settings|admin|organizations|rbac|sso|invitations|compliance|billing|checkout|portal|demo)(\/|$)/i

describe('ecosystem banner surfaces', () => {
  it('reads the route tree (a guard that read nothing must not pass)', () => {
    const routes = pageRoutes()
    expect(routes.length).toBeGreaterThanOrEqual(20)
    for (const expected of ['/', '/pricing', '/demo', '/demo/signin', '/demo/mfa']) {
      expect(routes).toContain(expected)
    }
  })

  it('renders on the pinned landing routes and on no other route', () => {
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

  it('renders nothing on an unknown or missing path (default-deny)', () => {
    for (const unknown of ['/', '/about', '/blog', '/careers', '/contact', '/deploy/enclii', '/pricing', '/solutions/ecommerce', '/solutions/enterprise', '/solutions/healthcare', '/solutions/saas', '/a-route-added-later', '/legal/privacy', '/pricing/teams', '', null, undefined]) {
      expect(isEcosystemBannerSurface(unknown)).toBe(false)
    }
  })

  it('has one mount, and that mount asks the gate', () => {
    const sources = SOURCE_DIRS.flatMap((dir) => walk(path.join(ROOT, dir))).filter(
      (file) => /\.(tsx|ts)$/.test(file) && !/\.test\.(tsx|ts)$/.test(file),
    )
    const importers = sources
      .filter((file) => /from ['"]@\/vendor\/ecosystem-banner['"]/.test(readFileSync(file, 'utf8')))
      .map(rel)
    expect(importers).toEqual(['components/EcosystemBannerClient.tsx'])

    const mount = readFileSync(path.join(ROOT, 'components', 'EcosystemBannerClient.tsx'), 'utf8')
    expect(mount).toMatch(/if \(!isEcosystemBannerSurface\(pathname\)\) return null/)
    expect(mount).not.toMatch(/forceVisible/)

    const users = sources
      .filter((file) => !file.endsWith(`${path.sep}EcosystemBannerClient.tsx`))
      .filter((file) => /\bEcosystemBannerClient\b/.test(readFileSync(file, 'utf8')))
      .map(rel)
    expect(users).toEqual(['app/layout.tsx'])
  })
})
