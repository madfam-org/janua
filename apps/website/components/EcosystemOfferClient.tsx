'use client'

import { usePathname } from 'next/navigation'

import { EcosystemOffer } from '@/components/EcosystemOffer'
import { isEcosystemBannerSurface } from '@/lib/ecosystem-banner-surfaces'

/**
 * The only mount of the ecosystem offer. It renders on the landing paths in
 * `lib/ecosystem-offer.json` (through `lib/ecosystem-banner-surfaces.ts`) and
 * nowhere else: never on the interactive demo of Janua's sign-in and account
 * screens, never on a legal page.
 */
export function EcosystemOfferClient() {
  const pathname = usePathname()
  if (!isEcosystemBannerSurface(pathname)) return null
  return <EcosystemOffer />
}
