import { ArrowUpRight } from 'lucide-react'

import offer from '@/lib/ecosystem-offer.json'

/**
 * The one ecosystem offer this site carries: a single worded cross-sell, not the
 * ticker (RFC 0079 placement L-3, owner ruling 2026-12-06; rollout open item 4).
 *
 * It sits in the footer, after Janua's own ask, so the host product speaks first.
 * It prints no price. Its link carries the placement id as `utm_content` and opens
 * the offer's own landing in a new tab. `rel="noopener"` without `noreferrer`
 * follows the estate's own-site link policy (keep the Referer between MADFAM
 * sites, drop the opener).
 *
 * Rendered only through `EcosystemOfferClient`, which asks the path gate.
 */
export function EcosystemOffer() {
  return (
    <aside
      aria-label={offer.wording.regionLabel}
      data-testid="ecosystem-offer"
      data-placement-id={offer.placementId}
      className="border-b border-slate-800 py-8"
    >
      <div className="flex flex-col gap-5 md:flex-row md:items-center md:justify-between md:gap-12">
        <p className="max-w-3xl text-pretty text-base leading-7 text-slate-400">
          <span className="font-display font-semibold text-white">{offer.wording.name}</span>{' '}
          {offer.wording.text}
        </p>
        <a
          href={offer.href}
          target="_blank"
          rel="noopener"
          className="group inline-flex h-11 shrink-0 items-center gap-2 self-start rounded-lg border border-slate-700 px-5 text-sm font-medium text-white transition-colors duration-150 ease-out hover:border-slate-500 hover:bg-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950 md:self-auto"
        >
          {offer.wording.linkLabel}
          <ArrowUpRight
            aria-hidden="true"
            className="h-4 w-4 text-slate-400 transition-transform duration-150 ease-out group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-white motion-reduce:transition-none"
          />
          <span className="sr-only"> {offer.wording.newTabNote}</span>
        </a>
      </div>
    </aside>
  )
}
