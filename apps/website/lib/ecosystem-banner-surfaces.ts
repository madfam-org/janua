import offer from './ecosystem-offer.json'

/**
 * Where the MADFAM ecosystem offer may render on this site.
 *
 * Standing rule UI-6 (2026-12-06): the ecosystem banner never shows inside an
 * app. The interactive demo (`/demo/*`) imitates Janua's own sign-in, sign-up,
 * MFA, profile and admin screens, so it counts as the app and carries nothing.
 * On a landing the banner may show only as one worded offer that the owner
 * ruled for this product; never as the ticker of every product (ruling CS-3).
 *
 * Owner ruling L-3 (2026-12-06, RFC 0079 R0): this site carries one offer,
 * Enclii Sovereign (`enclii__pro`), on the eleven marketing pages R0 named. The
 * offer, its paths, its placement id and its review date live in
 * `lib/ecosystem-offer.json`. A path that is not listed renders nothing
 * (default-deny), so a new route is offer-free until someone adds it on
 * purpose, with a ruling.
 *
 * `lib/ecosystem-banner-surfaces.test.ts` pins this list: adding a path fails CI
 * until the test is changed too, and an app path can never be added.
 */
export const ECOSYSTEM_BANNER_LANDING_PATHS: readonly string[] = offer.paths

export function isEcosystemBannerSurface(pathname: string | null | undefined): boolean {
  if (!pathname) return false
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname
  return ECOSYSTEM_BANNER_LANDING_PATHS.includes(path)
}
