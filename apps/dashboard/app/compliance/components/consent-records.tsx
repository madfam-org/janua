'use client'

import { Shield } from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@janua/ui'
import { Button } from '@janua/ui'
import { Badge } from '@janua/ui'
import type { Consent } from '@/lib/api'
import { formatDate } from '../utils'
import { LoadFailed } from '@/components/load-failed'

interface ConsentRecordsProps {
  consents: Consent[]
  failed: boolean
  onRetry: () => void
  onWithdraw: (consent: Consent) => void
}

const STATUS_LABELS: Record<Consent['status'], string> = {
  given: 'Given',
  withdrawn: 'Withdrawn',
  expired: 'Expired',
  pending: 'Pending',
}

/** 'legitimate_interests' as the API sends it, readable. */
const words = (value: string) => value.replace(/_/g, ' ')

export function ConsentRecords({ consents, failed, onRetry, onWithdraw }: ConsentRecordsProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Consent Records</CardTitle>
        <CardDescription>View and manage your consent preferences for data processing purposes</CardDescription>
      </CardHeader>
      <CardContent>
        {failed ? (
          <LoadFailed what="Your consent records" onRetry={onRetry} />
        ) : consents.length === 0 ? (
          <div className="text-muted-foreground py-8 text-center">
            <Shield className="mx-auto mb-4 size-12 opacity-50" />
            <p>No consent records found</p>
            <p className="mt-2 text-sm">
              Your consent preferences will appear here once you interact with consent prompts
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {consents.map((consent) => (
              <div
                key={consent.id}
                className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border p-4 ${
                  consent.status === 'given'
                    ? 'border-green-500/30 bg-green-500/10'
                    : 'border-border'
                }`}
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{consent.purpose}</span>
                    <Badge variant={consent.status === 'given' ? 'default' : 'outline'}>
                      {STATUS_LABELS[consent.status]}
                    </Badge>
                  </div>
                  <div className="text-muted-foreground mt-1 text-sm">
                    {words(consent.consent_type)} &bull; Legal basis: {words(consent.legal_basis)}
                    {consent.given_at && <> &bull; Given {formatDate(consent.given_at)}</>}
                    {consent.withdrawn_at && (
                      <> &bull; Withdrawn {formatDate(consent.withdrawn_at)}</>
                    )}
                  </div>
                </div>
                {consent.status === 'given' && (
                  <Button variant="outline" size="sm" onClick={() => onWithdraw(consent)}>
                    Withdraw
                  </Button>
                )}
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
