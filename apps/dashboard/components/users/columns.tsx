'use client'

import Link from 'next/link'
import { ColumnDef } from '@tanstack/react-table'
import {
  MoreHorizontal,
  ArrowUpDown,
  KeyRound,
  Trash2,
  Shield,
  Pause,
  Play,
  ExternalLink,
} from 'lucide-react'
import { Button } from '@janua/ui'
import { Checkbox } from '@janua/ui'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@janua/ui'
import { displayName, type User, type UserAction, type UserActionType } from './types'
import { StatusBadge } from './status-badge'
import { RoleBadge } from './role-badge'
import { parseApiDate } from '@/lib/dates'

export const columns: ColumnDef<User>[] = [
  {
    id: 'select',
    header: ({ table }) => (
      <Checkbox
        checked={
          table.getIsAllPageRowsSelected() ||
          (table.getIsSomePageRowsSelected() && 'indeterminate')
        }
        onCheckedChange={(value) => table.toggleAllPageRowsSelected(!!value)}
        aria-label="Select all"
      />
    ),
    cell: ({ row }) => (
      <Checkbox
        checked={row.getIsSelected()}
        disabled={!row.getCanSelect()}
        onCheckedChange={(value) => row.toggleSelected(!!value)}
        aria-label={`Select ${displayName(row.original)}`}
      />
    ),
    enableSorting: false,
  },
  {
    accessorKey: 'email',
    header: ({ column }) => {
      return (
        <Button
          variant="ghost"
          onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
        >
          User
          <ArrowUpDown className="ml-2 size-4" />
        </Button>
      )
    },
    cell: ({ row }) => {
      const user = row.original
      return (
        <Link
          href={`/users/${user.id}`}
          title={user.email}
          className="flex max-w-64 flex-col text-left hover:underline"
        >
          <span className="truncate font-medium">{displayName(user)}</span>
          {displayName(user) !== user.email && (
            <span className="text-muted-foreground truncate text-sm">{user.email}</span>
          )}
        </Link>
      )
    },
  },
  {
    accessorKey: 'status',
    header: 'Status',
    cell: ({ row }) => <StatusBadge status={row.original.status} />,
  },
  {
    accessorKey: 'is_admin',
    header: 'Role',
    cell: ({ row }) => <RoleBadge role={row.original.is_admin ? 'admin' : 'member'} />,
  },
  {
    accessorKey: 'mfa_enabled',
    header: 'MFA',
    cell: ({ row }) =>
      row.original.mfa_enabled ? (
        <Shield className="size-4 text-green-600 dark:text-green-400" role="img" aria-label="On" />
      ) : (
        <span className="text-muted-foreground text-sm">Off</span>
      ),
  },
  {
    accessorKey: 'sessions_count',
    header: 'Sessions',
    cell: ({ row }) => <span className="text-sm">{row.original.sessions_count}</span>,
  },
  {
    accessorKey: 'last_sign_in_at',
    header: ({ column }) => {
      return (
        <Button
          variant="ghost"
          onClick={() => column.toggleSorting(column.getIsSorted() === 'asc')}
        >
          Last Sign In
          <ArrowUpDown className="ml-2 size-4" />
        </Button>
      )
    },
    cell: ({ row }) => {
      const lastSignIn = row.original.last_sign_in_at
      if (!lastSignIn) return <span className="text-muted-foreground text-sm">Never</span>
      return (
        <span className="text-sm">
          {parseApiDate(lastSignIn).toLocaleDateString()}
        </span>
      )
    },
  },
  {
    id: 'actions',
    cell: ({ row, table }) => {
      const user = row.original
      const meta = table.options.meta as { onAction: (action: UserAction) => void }
      const ask = (type: UserActionType) => () => meta.onAction({ type, users: [user] })

      return (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" className="size-8 p-0">
              <span className="sr-only">Actions for {displayName(user)}</span>
              <MoreHorizontal className="size-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuLabel>Actions</DropdownMenuLabel>
            <DropdownMenuItem asChild>
              <Link href={`/users/${user.id}`}>
                <ExternalLink className="mr-2 size-4" />
                View Details
              </Link>
            </DropdownMenuItem>
            {user.status === 'active' && (
              <DropdownMenuItem onClick={ask('reset_password')}>
                <KeyRound className="mr-2 size-4" />
                Send Password Reset
              </DropdownMenuItem>
            )}
            {user.status !== 'deleted' && <DropdownMenuSeparator />}
            {user.status === 'suspended' && (
              <DropdownMenuItem onClick={ask('reactivate')}>
                <Play className="mr-2 size-4" />
                Reactivate User
              </DropdownMenuItem>
            )}
            {user.status === 'active' && (
              <DropdownMenuItem className="text-destructive" onClick={ask('suspend')}>
                <Pause className="mr-2 size-4" />
                Suspend User
              </DropdownMenuItem>
            )}
            {user.status !== 'deleted' && (
              <DropdownMenuItem className="text-destructive" onClick={ask('delete')}>
                <Trash2 className="mr-2 size-4" />
                Delete User
              </DropdownMenuItem>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )
    },
  },
]
