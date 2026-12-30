'use client'

import { useState, useEffect } from 'react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@janua/ui'
import { Button } from '@janua/ui'
import { Badge } from '@janua/ui'
import Link from 'next/link'
import {
  Bell,
  ArrowLeft,
  Loader2,
  AlertCircle,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Mail,
  Webhook,
  RefreshCw,
  Settings,
} from 'lucide-react'
import {
  getAlertingHealth,
  getActiveAlerts,
  getAlertChannels,
  getAlertRules,
  acknowledgeAlert,
  resolveAlert,
} from '@/lib/api'
import type { Alert, AlertChannel, AlertRule, AlertSeverity } from '@/lib/api'
import { TOAST_DISMISS_MS } from '@/lib/constants'
import { parseApiDate } from '@/lib/dates'
import { LoadFailed } from '@/components/load-failed'

const severityIcons: Record<AlertSeverity, React.ReactNode> = {
  critical: <XCircle className="text-destructive size-4 shrink-0" aria-hidden="true" />,
  high: <AlertTriangle className="size-4 shrink-0 text-orange-500" aria-hidden="true" />,
  medium: <AlertCircle className="size-4 shrink-0 text-yellow-500" aria-hidden="true" />,
  low: <Bell className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />,
}

const severityColors = {
  critical: 'destructive',
  high: 'default',
  medium: 'secondary',
  low: 'outline',
} as const

export default function AlertsPage() {
  // null while unknown, so a status that did not load never reads as running.
  const [running, setRunning] = useState<boolean | null>(null)
  const [activeAlerts, setActiveAlerts] = useState<Alert[]>([])
  const [channels, setChannels] = useState<AlertChannel[]>([])
  const [rules, setRules] = useState<AlertRule[]>([])
  const [failed, setFailed] = useState({ alerts: false, channels: false, rules: false })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  useEffect(() => {
    fetchAlertData()
  }, [])

  const fetchAlertData = async () => {
    setLoading(true)
    setError(null)

    const [health, alertsData, channelsData, rulesData] = await Promise.all([
      getAlertingHealth().catch(() => null),
      getActiveAlerts().catch(() => null),
      getAlertChannels().catch(() => null),
      getAlertRules().catch(() => null),
    ])
    setRunning(health ? health.status === 'healthy' : null)
    setFailed({
      alerts: !Array.isArray(alertsData),
      channels: !Array.isArray(channelsData),
      rules: !Array.isArray(rulesData),
    })
    setActiveAlerts(Array.isArray(alertsData) ? alertsData : [])
    setChannels(Array.isArray(channelsData) ? channelsData : [])
    setRules(Array.isArray(rulesData) ? rulesData : [])
    setLoading(false)
  }

  const handleAlert = async (
    action: (alertId: string) => Promise<unknown>,
    alertId: string,
    done: string,
    failure: string
  ) => {
    try {
      await action(alertId)
      await fetchAlertData()
      setSuccess(done)
      setTimeout(() => setSuccess(null), TOAST_DISMISS_MS)
    } catch (err) {
      setError(err instanceof Error ? err.message : failure)
    }
  }

  if (loading) {
    return (
      <div className="bg-background flex min-h-screen items-center justify-center">
        <div className="text-center">
          <Loader2 className="text-muted-foreground mx-auto size-8 animate-spin" />
          <p className="text-muted-foreground mt-2 text-sm">Loading alerts...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="bg-background min-h-screen">
      {/* Header */}
      <header className="border-b">
        <div className="container mx-auto p-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center space-x-4">
              <Link
                href="/settings"
                aria-label="Back to settings"
                className="text-muted-foreground hover:text-foreground"
              >
                <ArrowLeft className="size-5" />
              </Link>
              <Bell className="text-primary size-8" aria-hidden="true" />
              <div>
                <h1 className="text-2xl font-bold">Security Alerts</h1>
                <p className="text-muted-foreground text-sm">
                  Active alerts, and the rules and channels set on the server
                </p>
              </div>
            </div>
            <Button variant="outline" size="sm" onClick={fetchAlertData}>
              <RefreshCw className="mr-2 size-4" />
              Refresh
            </Button>
          </div>
        </div>
      </header>

      <div className="container mx-auto space-y-6 px-4 py-8">
        {error && (
          <Card className="border-destructive" role="alert">
            <CardContent className="pt-6">
              <div className="text-destructive flex items-center gap-2">
                <AlertCircle className="size-5 shrink-0" aria-hidden="true" />
                <span>{error}</span>
              </div>
            </CardContent>
          </Card>
        )}

        {success && (
          <Card className="border-green-500" role="status">
            <CardContent className="pt-6">
              <div className="flex items-center gap-2 text-green-700 dark:text-green-400">
                <CheckCircle2 className="size-5 shrink-0" aria-hidden="true" />
                <span>{success}</span>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Whether anything on this page is being checked at all */}
        {running !== true && (
          <Card>
            <CardContent className="pt-6">
              <div className="flex items-start gap-3">
                <AlertTriangle
                  className="mt-0.5 size-5 shrink-0 text-orange-500"
                  aria-hidden="true"
                />
                <div>
                  <p className="font-medium">
                    {running === false
                      ? 'Alerting is not running on this server'
                      : 'Janua could not tell whether alerting is running'}
                  </p>
                  <p className="text-muted-foreground mt-1 text-sm">
                    {running === false
                      ? 'The rules below are not being checked, so no alert will be raised and no notification will be sent.'
                      : 'Until it can, do not read an empty list as a sign that everything is fine.'}
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Active Alerts */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              Active Alerts
              {activeAlerts.length > 0 && (
                <Badge variant="destructive">{activeAlerts.length}</Badge>
              )}
            </CardTitle>
            <CardDescription>Alerts that have not been resolved</CardDescription>
          </CardHeader>
          <CardContent>
            {failed.alerts ? (
              <LoadFailed what="Active alerts" onRetry={fetchAlertData} />
            ) : activeAlerts.length === 0 ? (
              <div className="py-6 text-center">
                <Bell className="text-muted-foreground mx-auto size-8" aria-hidden="true" />
                <p className="text-muted-foreground mt-2 text-sm">No active alerts</p>
              </div>
            ) : (
              <div className="space-y-3">
                {activeAlerts.map((alert) => (
                  <div
                    key={alert.alert_id}
                    className="flex flex-wrap items-start justify-between gap-3 rounded-lg border p-4"
                  >
                    <div className="flex min-w-0 items-start gap-3">
                      <span className="mt-1">{severityIcons[alert.severity]}</span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium">{alert.title}</span>
                          <Badge variant={severityColors[alert.severity]}>{alert.severity}</Badge>
                          {alert.acknowledged_at && <Badge variant="outline">Acknowledged</Badge>}
                        </div>
                        <p className="text-muted-foreground mt-1 text-sm">{alert.description}</p>
                        <p className="text-muted-foreground mt-1 text-xs">
                          {parseApiDate(alert.triggered_at).toLocaleString()}
                        </p>
                      </div>
                    </div>
                    <div className="flex gap-2">
                      {!alert.acknowledged_at && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            handleAlert(
                              acknowledgeAlert,
                              alert.alert_id,
                              'Alert acknowledged',
                              'The alert could not be acknowledged'
                            )
                          }
                        >
                          Acknowledge
                        </Button>
                      )}
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          handleAlert(
                            resolveAlert,
                            alert.alert_id,
                            'Alert resolved',
                            'The alert could not be resolved'
                          )
                        }
                      >
                        Resolve
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Notification Channels */}
        <Card>
          <CardHeader>
            <CardTitle>Notification Channels</CardTitle>
            <CardDescription>Where alert notifications are sent</CardDescription>
          </CardHeader>
          <CardContent>
            {failed.channels ? (
              <LoadFailed what="Notification channels" onRetry={fetchAlertData} />
            ) : channels.length === 0 ? (
              <div className="py-6 text-center">
                <Mail className="text-muted-foreground mx-auto size-8" aria-hidden="true" />
                <p className="text-muted-foreground mt-2 text-sm">
                  No notification channels. Alerts appear only on this page.
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {channels.map((channel) => (
                  <div
                    key={channel.channel_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3"
                  >
                    <div className="flex items-center gap-3">
                      {channel.channel_type === 'email' ? (
                        <Mail className="text-muted-foreground size-5" aria-hidden="true" />
                      ) : (
                        <Webhook className="text-muted-foreground size-5" aria-hidden="true" />
                      )}
                      <span className="font-medium">{channel.name}</span>
                      <Badge variant="outline">{channel.channel_type}</Badge>
                    </div>
                    <Badge variant={channel.enabled ? 'default' : 'secondary'}>
                      {channel.enabled ? 'On' : 'Off'}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Alert Rules */}
        <Card>
          <CardHeader>
            <CardTitle>Alert Rules</CardTitle>
            <CardDescription>What raises an alert</CardDescription>
          </CardHeader>
          <CardContent>
            {failed.rules ? (
              <LoadFailed what="Alert rules" onRetry={fetchAlertData} />
            ) : rules.length === 0 ? (
              <div className="py-6 text-center">
                <Settings className="text-muted-foreground mx-auto size-8" aria-hidden="true" />
                <p className="text-muted-foreground mt-2 text-sm">
                  No alert rules, so nothing can raise an alert.
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {rules.map((rule) => (
                  <div
                    key={rule.rule_id}
                    className="flex flex-wrap items-start justify-between gap-2 rounded-lg border p-3"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium">{rule.name}</span>
                        <Badge variant={severityColors[rule.severity]}>{rule.severity}</Badge>
                      </div>
                      <p className="text-muted-foreground mt-1 text-sm">{rule.description}</p>
                      <p className="text-muted-foreground mt-1 break-words font-mono text-xs">
                        {rule.metric_name} {rule.comparison_operator} {rule.threshold_value}
                      </p>
                    </div>
                    <Badge variant={rule.enabled ? 'default' : 'secondary'}>
                      {rule.enabled ? 'On' : 'Off'}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
