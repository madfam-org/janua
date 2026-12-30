'use client'

import { useState, useEffect, useCallback } from 'react'
import { useParams, useRouter } from 'next/navigation'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Button,
  Badge,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from '@janua/ui'
import {
  ArrowLeft,
  Shield,
  Mail,
  Calendar,
  Clock,
  Building2,
  Key,
  Link as LinkIcon,
  Smartphone,
  Loader2,
  Play,
  Pause,
  Trash2,
  Unlock,
  CheckCircle2,
  XCircle,
} from 'lucide-react'
import { getUserDetail, type AdminUserDetail } from '@/lib/api'
import { StatusBadge } from '@/components/users/status-badge'
import { RoleBadge } from '@/components/users/role-badge'
import { ActionDialog } from '@/components/users/action-dialog'
import { displayName, type UserAction, type UserActionType } from '@/components/users/types'
import { parseApiDate } from '@/lib/dates'
import { LoadFailed } from '@/components/load-failed'

function UserDetailLoading() {
  return (
    <div className="flex items-center justify-center py-12">
      <Loader2 className="text-muted-foreground size-8 animate-spin" />
      <span className="text-muted-foreground ml-2">Loading user details...</span>
    </div>
  )
}

export default function UserDetailPage() {
  const params = useParams()
  const router = useRouter()
  const userId = params.id as string

  const [user, setUser] = useState<AdminUserDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [action, setAction] = useState<UserAction | null>(null)

  const fetchUser = useCallback(async () => {
    try {
      setError(null)
      setUser(await getUserDetail(userId))
    } catch (err) {
      console.error('Failed to fetch user:', err)
      setError(err instanceof Error ? err.message : 'Failed to load user')
    } finally {
      setLoading(false)
    }
  }, [userId])

  useEffect(() => {
    fetchUser()
  }, [fetchUser])

  if (loading) {
    return <UserDetailLoading />
  }

  if (error || !user) {
    return (
      <div className="space-y-4">
        <Button onClick={() => router.push('/users')} variant="ghost" size="sm">
          <ArrowLeft className="mr-2 size-4" />
          Back to Users
        </Button>
        <LoadFailed what="This user" reason={error} onRetry={fetchUser} />
      </div>
    )
  }

  const ask = (type: UserActionType) => () => {
    setMessage(null)
    setAction({ type, users: [user] })
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Back to users"
            onClick={() => router.push('/users')}
          >
            <ArrowLeft className="size-4" />
          </Button>
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <h2 className="text-2xl font-bold">{displayName(user)}</h2>
              <StatusBadge status={user.status} />
              <RoleBadge role={user.is_admin ? 'admin' : 'member'} />
              {user.is_locked && (
                <Badge variant="destructive">Locked</Badge>
              )}
            </div>
            <p className="text-muted-foreground">{user.email}</p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {user.is_locked && (
            <Button variant="outline" size="sm" onClick={ask('unlock')}>
              <Unlock className="mr-2 size-4" />
              Unlock
            </Button>
          )}
          {user.status === 'suspended' && (
            <Button variant="outline" size="sm" onClick={ask('reactivate')}>
              <Play className="mr-2 size-4" />
              Reactivate
            </Button>
          )}
          {user.status === 'active' && (
            <Button variant="outline" size="sm" onClick={ask('suspend')}>
              <Pause className="mr-2 size-4" />
              Suspend
            </Button>
          )}
          {user.status !== 'deleted' && (
            <Button variant="destructive" size="sm" onClick={ask('delete')}>
              <Trash2 className="mr-2 size-4" />
              Delete
            </Button>
          )}
        </div>
      </div>

      {message && (
        <p role="status" className="bg-muted rounded-lg px-3 py-2 text-sm">
          {message}
        </p>
      )}

      {/* Tabs */}
      <Tabs defaultValue="profile">
        <TabsList>
          <TabsTrigger value="profile">Profile</TabsTrigger>
          <TabsTrigger value="security">Security</TabsTrigger>
          <TabsTrigger value="audit">Audit Trail</TabsTrigger>
        </TabsList>

        {/* Profile Tab */}
        <TabsContent value="profile" className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Account Information</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <InfoRow icon={<Mail className="size-4" />} label="Email" value={user.email} />
                <InfoRow
                  icon={user.email_verified ? <CheckCircle2 className="size-4 text-green-500" /> : <XCircle className="size-4 text-red-500" />}
                  label="Email Verified"
                  value={user.email_verified ? 'Yes' : 'No'}
                />
                {user.phone_number && (
                  <InfoRow icon={<Smartphone className="size-4" />} label="Phone" value={user.phone_number} />
                )}
                <InfoRow icon={<Calendar className="size-4" />} label="Created" value={parseApiDate(user.created_at).toLocaleDateString()} />
                <InfoRow
                  icon={<Clock className="size-4" />}
                  label="Last Sign In"
                  value={user.last_sign_in_at ? parseApiDate(user.last_sign_in_at).toLocaleString() : 'Never'}
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Security</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <InfoRow
                  icon={<Shield className="size-4" />}
                  label="MFA"
                  value={user.mfa_enabled ? 'Enabled' : 'Disabled'}
                />
                <InfoRow
                  icon={<Key className="size-4" />}
                  label="Passkeys"
                  value={String(user.passkeys_count)}
                />
                <InfoRow
                  icon={<LinkIcon className="size-4" />}
                  label="Linked Accounts"
                  value={user.oauth_providers.join(', ') || 'None'}
                />
                <InfoRow
                  icon={<Smartphone className="size-4" />}
                  label="Active Sessions"
                  value={String(user.sessions_count)}
                />
                <InfoRow
                  icon={<Building2 className="size-4" />}
                  label="Organizations"
                  value={String(user.organizations_count)}
                />
              </CardContent>
            </Card>
          </div>

        </TabsContent>

        {/* Security Tab */}
        <TabsContent value="security">
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Multi-Factor Authentication</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Shield className={`size-5 ${user.mfa_enabled ? 'text-green-500' : 'text-muted-foreground'}`} />
                    <span className="text-sm">{user.mfa_enabled ? 'MFA is enabled' : 'MFA is not enabled'}</span>
                  </div>
                  <Badge variant={user.mfa_enabled ? 'default' : 'secondary'}>
                    {user.mfa_enabled ? 'Active' : 'Inactive'}
                  </Badge>
                </div>
              </CardContent>
            </Card>

            {user.status === 'active' && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Account Actions</CardTitle>
                </CardHeader>
                <CardContent>
                  <Button
                    variant="outline"
                    size="sm"
                    className="w-full justify-start"
                    onClick={ask('reset_password')}
                  >
                    <Key className="mr-2 size-4" />
                    Send Password Reset Email
                  </Button>
                </CardContent>
              </Card>
            )}
          </div>
        </TabsContent>

        {/* Audit Tab */}
        <TabsContent value="audit">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Audit Trail</CardTitle>
              <CardDescription>Recent activity for this user.</CardDescription>
            </CardHeader>
            <CardContent>
              <p className="text-muted-foreground py-8 text-center">
                Audit trail data is available in the main Audit Logs section.
              </p>
              <div className="flex justify-center">
                <Button variant="outline" onClick={() => router.push(`/?tab=audit&userId=${userId}`)}>
                  View in Audit Logs
                </Button>
              </div>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {action && (
        <ActionDialog
          action={action}
          onClose={() => setAction(null)}
          onDone={(done) => {
            setAction(null)
            if (action.type === 'delete') {
              router.push('/users')
              return
            }
            setMessage(done)
            fetchUser()
          }}
        />
      )}
    </div>
  )
}

function InfoRow({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="flex items-center justify-between">
      <div className="text-muted-foreground flex items-center gap-2 text-sm">
        {icon}
        {label}
      </div>
      <span className="text-sm font-medium">{value}</span>
    </div>
  )
}
