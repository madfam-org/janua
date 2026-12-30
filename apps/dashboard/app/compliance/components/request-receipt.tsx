'use client'

import { Download, Loader2 } from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@janua/ui'
import { Button } from '@janua/ui'
import type { DataRequest } from '@/lib/api'
import { REQUEST_TYPES } from '../constants'
import { formatDate } from '../utils'

interface RequestReceiptProps {
  request: DataRequest
  onDownload: () => void
  downloading: boolean
}

/** The number and date the API gave the request, which it does not list later. */
export function RequestReceipt({ request, onDownload, downloading }: RequestReceiptProps) {
  const type = REQUEST_TYPES.find((option) => option.value === request.request_type)

  return (
    <Card role="status">
      <CardHeader>
        <CardTitle>Your request was saved</CardTitle>
        <CardDescription>Keep its number: past requests are not listed here yet</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-end justify-between gap-4">
        <dl className="grid grid-cols-1 gap-4 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-muted-foreground">Number</dt>
            <dd className="font-mono font-medium">{request.request_id}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Request</dt>
            <dd className="font-medium">{type?.label || request.request_type}</dd>
          </div>
          <div>
            <dt className="text-muted-foreground">To be answered by</dt>
            <dd className="font-medium">{formatDate(request.response_due_date)}</dd>
          </div>
        </dl>
        {request.request_type === 'access' && (
          <Button variant="outline" size="sm" onClick={onDownload} disabled={downloading}>
            {downloading ? (
              <Loader2 className="mr-2 size-4 animate-spin" />
            ) : (
              <Download className="mr-2 size-4" />
            )}
            Download my data
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
