'use client'

import { Trash2, X } from 'lucide-react'
import { Button } from '@janua/ui'

interface BulkActionsToolbarProps {
  selectedCount: number
  onDelete: () => void
  onClear: () => void
}

export function BulkActionsToolbar({ selectedCount, onDelete, onClear }: BulkActionsToolbarProps) {
  return (
    <div className="bg-muted animate-fade-in flex items-center gap-2 rounded-lg p-2">
      <span className="text-sm font-medium">
        {selectedCount} selected
      </span>
      <Button variant="destructive" size="sm" onClick={onDelete}>
        <Trash2 className="mr-2 size-4" />
        Delete selected
      </Button>
      <Button variant="ghost" size="sm" onClick={onClear} aria-label="Clear selection">
        <X className="size-4" />
      </Button>
    </div>
  )
}
