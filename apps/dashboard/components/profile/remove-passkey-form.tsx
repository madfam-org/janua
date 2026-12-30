'use client'

import { useId, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Button } from '@janua/ui'
import { Input } from '@janua/ui'
import { Label } from '@janua/ui'

interface RemovePasskeyFormProps {
  /** Removes the passkey, or rejects with the reason it was refused. */
  onRemove: (password: string) => Promise<void>
  onCancel: () => void
}

/** Asks for the account's password, which the API needs to remove a passkey. */
export function RemovePasskeyForm({ onRemove, onCancel }: RemovePasskeyFormProps) {
  const id = useId()
  const [password, setPassword] = useState('')
  const [removing, setRemoving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setRemoving(true)
    setError(null)
    try {
      await onRemove(password)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The passkey could not be removed')
      setPassword('')
      setRemoving(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="basis-full space-y-3 border-t pt-4">
      <p className="text-sm">You will no longer be able to sign in with this passkey.</p>
      <div className="max-w-sm space-y-2">
        <Label htmlFor={id}>Current password</Label>
        <Input
          id={id}
          type="password"
          autoComplete="current-password"
          required
          autoFocus
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          aria-invalid={error !== null}
          aria-describedby={error ? `${id}-error` : undefined}
        />
        {error && (
          <p id={`${id}-error`} role="alert" className="text-destructive text-sm">
            {error}
          </p>
        )}
      </div>
      <div className="flex gap-2">
        <Button type="submit" variant="destructive" size="sm" disabled={removing || !password}>
          {removing && <Loader2 className="mr-2 size-4 animate-spin" />}
          Remove passkey
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={onCancel} disabled={removing}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
