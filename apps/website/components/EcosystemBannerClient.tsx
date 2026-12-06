'use client'

import { usePathname } from 'next/navigation'

import { isEcosystemBannerSurface } from '@/lib/ecosystem-banner-surfaces'
import { EcosystemBanner } from '@/vendor/ecosystem-banner'

/**
 * The only mount of the ecosystem banner. It renders on the landing paths in
 * `lib/ecosystem-banner-surfaces.ts` and nowhere else: never on the
 * interactive demo of Janua's sign-in and account screens.
 */
export function EcosystemBannerClient() {
  const pathname = usePathname()
  if (!isEcosystemBannerSurface(pathname)) return null
  return (
    <>
      {/* Room for the fixed banner, so it never covers the end of the page. */}
      <div aria-hidden="true" className="h-[calc(2.75rem+env(safe-area-inset-bottom,0px))]" />
      <EcosystemBanner testId="ecosystem-banner" />
    </>
  )
}
