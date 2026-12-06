/**
 * Where the MADFAM ecosystem banner may render on this site.
 *
 * Standing rule (2026-12-06): the banner never shows inside an app. The
 * interactive demo (`/demo/*`) imitates Janua's own sign-in, sign-up, MFA,
 * profile and admin screens, so it counts as the app and carries no banner.
 * The banner may show only on the landing paths listed here, and a path that is
 * not listed renders none (default-deny), so a new route is banner-free until
 * someone adds it on purpose.
 *
 * `lib/ecosystem-banner-surfaces.test.ts` pins this list: adding a path here
 * fails CI until the test is changed too, and an app path can never be added.
 */
export const ECOSYSTEM_BANNER_LANDING_PATHS: readonly string[] = [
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

export function isEcosystemBannerSurface(pathname: string | null | undefined): boolean {
  if (!pathname) return false
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname
  return ECOSYSTEM_BANNER_LANDING_PATHS.includes(path)
}
