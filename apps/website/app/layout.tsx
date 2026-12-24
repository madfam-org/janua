import { Sora, DM_Sans } from 'next/font/google'
import { Suspense } from 'react'
import { Analytics } from '@vercel/analytics/react'
import { ThemeProvider, FloatingThemeToggle } from '@janua/ui'
import { PostHogProvider } from '@/components/PostHogProvider'
import '../styles/globals.css'

const sora = Sora({
  subsets: ['latin'],
  variable: '--font-display',
  display: 'swap',
})

const dmSans = DM_Sans({
  subsets: ['latin'],
  variable: '--font-sans',
  display: 'swap',
})

export const metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_APP_URL || 'https://janua.dev'),
  title: 'Janua - Edge-Fast Identity Platform',
  description: 'Secure substrate for identity. Edge-fast verification with full control. The modern alternative to Auth0 and Clerk.',
  keywords: ['identity', 'authentication', 'auth', 'JWT', 'passkeys', 'WebAuthn', 'edge computing'],
  authors: [{ name: 'Innovaciones MADFAM' }],
  openGraph: {
    title: 'Janua - Edge-Fast Identity Platform',
    description: 'Secure substrate for identity. Edge-fast verification with full control.',
    url: 'https://janua.dev',
    siteName: 'Janua',
    images: [
      {
        url: 'https://janua.dev/og-image.png',
        width: 1200,
        height: 630,
        type: 'image/png',
        alt: 'Janua: self-hosted identity platform. A gatehouse with its door open.'
      }
    ],
    locale: 'en_US',
    type: 'website'
  },
  twitter: {
    card: 'summary_large_image',
    title: 'Janua - Edge-Fast Identity Platform',
    description: 'Secure substrate for identity. Edge-fast verification with full control.',
    images: [
      {
        url: 'https://janua.dev/og-image.png',
        width: 1200,
        height: 630,
        type: 'image/png',
        alt: 'Janua: self-hosted identity platform. A gatehouse with its door open.'
      }
    ]
  },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      'max-video-preview': -1,
      'max-image-preview': 'large',
      'max-snippet': -1
    }
  }
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en" className="scroll-smooth" suppressHydrationWarning>
      <body
        className={`${dmSans.variable} ${sora.variable} font-sans antialiased`}
      >
        <ThemeProvider>
          <Suspense fallback={null}>
            <PostHogProvider>
              <div className="relative">
                {children}
              </div>
            </PostHogProvider>
          </Suspense>
          <FloatingThemeToggle className="!bottom-[calc(2.75rem+env(safe-area-inset-bottom,0px)+0.5rem)]" />
        </ThemeProvider>
        <Analytics />
      </body>
    </html>
  )
}
