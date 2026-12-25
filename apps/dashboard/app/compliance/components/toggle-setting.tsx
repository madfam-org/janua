'use client'

import { useId } from 'react'

interface ToggleSettingProps {
  label: string
  description: string
  checked: boolean
  onChange: (checked: boolean) => void
}

export function ToggleSetting({ label, description, checked, onChange }: ToggleSettingProps) {
  const id = useId()

  return (
    <div className="flex items-start justify-between space-x-4 rounded-lg border p-4">
      <div className="flex-1">
        <label htmlFor={id} className="font-medium">
          {label}
        </label>
        <p id={`${id}-description`} className="text-muted-foreground mt-1 text-sm">
          {description}
        </p>
      </div>
      <label className="relative inline-flex cursor-pointer items-center">
        <input
          id={id}
          type="checkbox"
          aria-describedby={`${id}-description`}
          checked={checked}
          onChange={(e) => onChange(e.target.checked)}
          className="peer sr-only"
        />
        <div className="bg-muted after:border-border after:bg-background peer-checked:bg-primary peer-checked:after:border-background peer-focus-visible:ring-ring peer-focus-visible:ring-offset-background peer h-6 w-11 rounded-full peer-focus-visible:ring-2 peer-focus-visible:ring-offset-2 after:absolute after:left-[2px] after:top-[2px] after:size-5 after:rounded-full after:border after:transition-all after:content-[''] peer-checked:after:translate-x-full"></div>
      </label>
    </div>
  )
}
