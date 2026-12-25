import { Metadata } from 'next'
import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { ArrowRight } from 'lucide-react'

export const metadata: Metadata = {
  title: 'Careers | Janua',
  description: 'Janua has no open positions right now.',
}

export default function CareersPage() {
  return (
    <div className="min-h-screen bg-white dark:bg-slate-950">
      <section className="relative pt-12 pb-20">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-3xl mx-auto">
            <h1 className="text-5xl font-bold tracking-tight text-slate-900 dark:text-white mb-8">
              Careers at{' '}
              <span className="text-brand-gradient">
                Janua
              </span>
            </h1>
            <p className="text-2xl font-semibold text-slate-900 dark:text-white mb-4">
              We have no open positions right now.
            </p>
            <p className="text-xl text-slate-600 dark:text-slate-300 mb-10">
              Janua is made by MADFAM. If you would still like to introduce yourself,
              write to us through MADFAM's contact form and tell us what you build.
            </p>
            <Button variant="outline" className="group" asChild>
              <Link href="https://madfam.io/en/contact">
                Write to MADFAM
                <ArrowRight className="ml-2 w-4 h-4 transition-transform group-hover:translate-x-1" />
              </Link>
            </Button>
          </div>
        </div>
      </section>
    </div>
  )
}
