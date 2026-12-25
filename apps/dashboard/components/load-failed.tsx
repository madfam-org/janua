'use client'

import { AlertCircle } from 'lucide-react'
import { Button } from '@janua/ui'

interface LoadFailedProps {
  /** What is missing, as the start of a sentence: "Your passkeys". */
  what: string
  /** The reason the API gave, when there is one worth reading. */
  reason?: string | null
  onRetry?: () => void
}

/** Shown in place of a list that did not load, so it never reads as empty. */
export function LoadFailed({ what, reason, onRetry }: LoadFailedProps) {
  return (
    <div role="alert" className="py-8 text-center">
      <AlertCircle className="text-destructive mx-auto mb-2 size-8" aria-hidden="true" />
      <p className="text-sm font-medium">{what} could not be loaded.</p>
      {reason && <p className="text-muted-foreground mt-1 text-sm">{reason}</p>}
      {onRetry && (
        <Button type="button" variant="outline" size="sm" className="mt-4" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}
