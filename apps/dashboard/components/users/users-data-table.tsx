'use client'

import * as React from 'react'
import {
  RowSelectionState,
  SortingState,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
} from '@tanstack/react-table'
import { Search, X, Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@janua/ui'
import { Input } from '@janua/ui'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@janua/ui'
import { listUsers } from '@/lib/api'
import { LoadFailed } from '@/components/load-failed'
import type { User, UserAction, UserRole, UserStatus } from './types'
import { columns } from './columns'
import { FacetedFilter } from './faceted-filter'
import { BulkActionsToolbar } from './bulk-actions-toolbar'
import { ActionDialog } from './action-dialog'

const STATUS_OPTIONS: { label: string; value: UserStatus }[] = [
  { label: 'Active', value: 'active' },
  { label: 'Inactive', value: 'inactive' },
  { label: 'Suspended', value: 'suspended' },
  { label: 'Pending', value: 'pending' },
  { label: 'Deleted', value: 'deleted' },
]

const ROLE_OPTIONS: { label: string; value: UserRole }[] = [
  { label: 'Admin', value: 'admin' },
  { label: 'Member', value: 'member' },
]

const SEARCH_DELAY_MS = 300

interface UsersDataTableProps {
  pageSize?: number
}

export function UsersDataTable({ pageSize = 20 }: UsersDataTableProps) {
  const [data, setData] = React.useState<User[]>([])
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [message, setMessage] = React.useState<string | null>(null)

  const [searchText, setSearchText] = React.useState('')
  // What the list shows. Any change to a filter starts again from page 1.
  const [query, setQuery] = React.useState<{
    page: number
    search?: string
    status?: UserStatus
    role?: UserRole
  }>({ page: 1 })

  const [sorting, setSorting] = React.useState<SortingState>([])
  const [rowSelection, setRowSelection] = React.useState<RowSelectionState>({})
  const [action, setAction] = React.useState<UserAction | null>(null)

  const latestRequest = React.useRef(0)

  const fetchUsers = React.useCallback(async () => {
    const request = ++latestRequest.current
    setLoading(true)
    setError(null)
    try {
      const users = await listUsers({
        page: query.page,
        per_page: pageSize,
        search: query.search,
        status: query.status,
        is_admin: query.role && query.role === 'admin',
      })
      // An earlier, slower answer must not replace a later one.
      if (request !== latestRequest.current) return
      setData(users)
      setRowSelection({})
    } catch (err) {
      if (request !== latestRequest.current) return
      console.error('Failed to fetch users:', err)
      setError(err instanceof Error ? err.message : 'Failed to load users')
    }
    setLoading(false)
  }, [query, pageSize])

  React.useEffect(() => {
    fetchUsers()
  }, [fetchUsers])

  React.useEffect(() => {
    const search = searchText.trim() || undefined
    const timer = setTimeout(
      () => setQuery((prev) => (prev.search === search ? prev : { ...prev, search, page: 1 })),
      SEARCH_DELAY_MS
    )
    return () => clearTimeout(timer)
  }, [searchText])

  const table = useReactTable({
    data,
    columns,
    getRowId: (user) => user.id,
    enableRowSelection: (row) => row.original.status !== 'deleted',
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    onRowSelectionChange: setRowSelection,
    state: { sorting, rowSelection },
    meta: {
      onAction: (next: UserAction) => {
        setMessage(null)
        setAction(next)
      },
    },
  })

  const selectedUsers = table.getSelectedRowModel().rows.map((row) => row.original)
  const isFiltered = Boolean(searchText || query.status || query.role)

  return (
    <div className="space-y-4">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {/* Search */}
          <div className="relative">
            <Search className="text-muted-foreground absolute left-2 top-2.5 size-4" />
            <Input
              aria-label="Search users by name or email"
              placeholder="Search users..."
              value={searchText}
              onChange={(event) => setSearchText(event.target.value)}
              className="w-[250px] pl-8"
            />
          </div>

          <FacetedFilter
            title="Status"
            options={STATUS_OPTIONS}
            value={query.status}
            onChange={(status) => setQuery((prev) => ({ ...prev, status, page: 1 }))}
          />
          <FacetedFilter
            title="Role"
            options={ROLE_OPTIONS}
            value={query.role}
            onChange={(role) => setQuery((prev) => ({ ...prev, role, page: 1 }))}
          />

          {isFiltered && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setSearchText('')
                setQuery({ page: 1 })
              }}
            >
              Clear all
              <X className="ml-2 size-4" />
            </Button>
          )}
        </div>

        <div className="flex items-center gap-2">
          {loading && <Loader2 className="text-muted-foreground size-4 animate-spin" />}
          <Button variant="outline" size="sm" onClick={fetchUsers}>
            <RefreshCw className="mr-2 size-4" />
            Refresh
          </Button>
        </div>
      </div>

      {message && (
        <p role="status" className="bg-muted rounded-lg px-3 py-2 text-sm">
          {message}
        </p>
      )}

      {selectedUsers.length > 0 && (
        <BulkActionsToolbar
          selectedCount={selectedUsers.length}
          onDelete={() => {
            setMessage(null)
            setAction({ type: 'delete', users: selectedUsers })
          }}
          onClear={() => setRowSelection({})}
        />
      )}

      {error ? (
        <LoadFailed what="The list of users" reason={error} onRetry={fetchUsers} />
      ) : (
        <div className="rounded-md border">
          <Table>
            <TableHeader>
              {table.getHeaderGroups().map((headerGroup) => (
                <TableRow key={headerGroup.id}>
                  {headerGroup.headers.map((header) => (
                    <TableHead key={header.id}>
                      {header.isPlaceholder
                        ? null
                        : flexRender(
                            header.column.columnDef.header,
                            header.getContext()
                          )}
                    </TableHead>
                  ))}
                </TableRow>
              ))}
            </TableHeader>
            <TableBody>
              {data.length > 0 ? (
                table.getRowModel().rows.map((row) => (
                  <TableRow
                    key={row.id}
                    data-state={row.getIsSelected() && 'selected'}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <TableCell key={cell.id}>
                        {flexRender(
                          cell.column.columnDef.cell,
                          cell.getContext()
                        )}
                      </TableCell>
                    ))}
                  </TableRow>
                ))
              ) : (
                <TableRow>
                  <TableCell
                    colSpan={columns.length}
                    className="h-24 text-center"
                  >
                    {loading
                      ? 'Loading users...'
                      : query.page > 1
                        ? 'No more users.'
                        : 'No users found.'}
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      )}

      {/* The API does not say how many people there are, so a full page may be the last one. */}
      <div className="flex items-center justify-between px-2">
        <div className="text-muted-foreground text-sm">Page {query.page}</div>
        <div className="flex items-center space-x-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setQuery((prev) => ({ ...prev, page: prev.page - 1 }))}
            disabled={query.page <= 1 || loading}
          >
            Previous
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setQuery((prev) => ({ ...prev, page: prev.page + 1 }))}
            disabled={error !== null || data.length < pageSize || loading}
          >
            Next
          </Button>
        </div>
      </div>

      {action && (
        <ActionDialog
          action={action}
          onClose={() => setAction(null)}
          onPartlyDone={fetchUsers}
          onDone={(done) => {
            setAction(null)
            setMessage(done)
            fetchUsers()
          }}
        />
      )}
    </div>
  )
}
