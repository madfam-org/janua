'use client'

import { useCallback, useEffect, useState } from 'react'
import { Button, Label } from '@janua/ui'
import { listMyOrganizations, type MyOrganization } from '@/lib/api'

interface OrganizationFieldProps {
  id: string
  value: string
  /** Must be stable between renders, like a state setter. */
  onChange: (organizationId: string) => void
}

/**
 * The organization a form acts on. The API needs it on every invitation and,
 * for people in several organizations, on every policy. With one organization
 * there is nothing to choose, so it is set without showing a field. With
 * several, none is chosen in advance: the wrong one would send the email or
 * apply the rule in the wrong place.
 */
export function OrganizationField({ id, value, onChange }: OrganizationFieldProps) {
  const [organizations, setOrganizations] = useState<MyOrganization[] | null>(null)
  const [failed, setFailed] = useState(false)

  const load = useCallback(async () => {
    setFailed(false)
    try {
      const mine = await listMyOrganizations()
      setOrganizations(mine)
      if (mine.length === 1) onChange(mine[0].id)
    } catch (err) {
      console.error('Failed to fetch organizations:', err)
      setFailed(true)
    }
  }, [onChange])

  useEffect(() => {
    load()
  }, [load])

  if (failed) {
    return (
      <div role="alert" className="text-destructive flex flex-wrap items-center gap-2 text-sm">
        <span>Your organizations could not be loaded, so this form cannot be sent yet.</span>
        <Button type="button" variant="outline" size="sm" onClick={load}>
          Try again
        </Button>
      </div>
    )
  }

  if (organizations?.length === 0) {
    return (
      <p className="text-muted-foreground text-sm">
        You need to belong to an organization before you can use this form.
      </p>
    )
  }

  if (!organizations || organizations.length === 1) return null

  return (
    <div className="space-y-2">
      <Label htmlFor={id}>Organization</Label>
      <select
        id={id}
        className="bg-background h-10 w-full rounded-md border px-3 text-sm"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        required
      >
        <option value="" disabled>
          Choose an organization
        </option>
        {organizations.map((organization) => (
          <option key={organization.id} value={organization.id}>
            {organization.name}
          </option>
        ))}
      </select>
    </div>
  )
}
