import fs from 'fs'
import path from 'path'
import { SALES_CONTACT_URL, isContactSalesPlan, plans } from './billing-plans'

describe('the plans', () => {
  /** The plans as janua.dev's pricing section declares them, read from its source. */
  const published = () => {
    const source = fs
      .readFileSync(path.join(__dirname, '../../website/components/sections/pricing.tsx'), 'utf8')
      .replace(/^\s*\/\/.*$/gm, '')
    const list = source.slice(source.indexOf('const plans: Plan[] = ['), source.indexOf('return ('))
    return list
      .split(/^ {4}\{$/m)
      .slice(1)
      .map((plan) => {
        const value = (key: string) => plan.match(new RegExp(`^ {6}${key}: '(.*)',?$`, 'm'))?.[1]
        const texts = (key: string) => {
          const block = plan.match(new RegExp(`^ {6}${key}: \\[([^\\]]*)\\]`, 'm'))?.[1] ?? ''
          return [...block.matchAll(/'(.*?)'/g)].map((text) => text[1])
        }
        return {
          name: value('name'),
          description: value('description'),
          price: plan.match(/monthly: '?(\w+)/)?.[1],
          features: texts('features'),
          limitations: texts('limitations'),
        }
      })
  }

  it('cost and include what janua.dev says', () => {
    const price = { Free: '0' } as Record<string, string>
    expect(
      plans.map((plan) => ({
        name: plan.name,
        description: plan.description,
        price: price[plan.price] ?? plan.price.replace('$', ''),
        features: plan.features,
        limitations: plan.limitations,
      }))
    ).toEqual(published())
  })
})

describe('billing plans sold through a conversation', () => {
  it('routes Business and Enterprise to sales, never to a checkout', () => {
    expect(isContactSalesPlan('business')).toBe(true)
    expect(isContactSalesPlan('enterprise')).toBe(true)
  })

  it('keeps Pro (the only priced janua tier in the catalog) on the checkout', () => {
    expect(isContactSalesPlan('pro')).toBe(false)
    expect(isContactSalesPlan('community')).toBe(false)
  })

  it('sends sales contact to the discovery-call booking, not a janua.dev mailbox', () => {
    const url = new URL(SALES_CONTACT_URL)
    expect(url.protocol).toBe('https:')
    expect(url.hostname).toBe('kalya.app')
    expect(url.pathname).toBe('/madfam')
    expect(url.searchParams.get('product')).toBe('janua')
  })
})
