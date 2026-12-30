'use client'

import { useState, useEffect } from 'react'
import { Card, CardContent } from '@janua/ui'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@janua/ui'
import Link from 'next/link'
import {
  FileCheck,
  ArrowLeft,
  Shield,
  Settings,
  FileText,
  Loader2,
  AlertCircle,
  CheckCircle2,
} from 'lucide-react'
import {
  createDataRequest,
  getConsents,
  getPrivacySettings,
  getRequestedData,
  updatePrivacySettings,
  withdrawConsent,
} from '@/lib/api'
import type { Consent, DataRequest, DataRequestType, PrivacySettings } from '@/lib/api'

import {
  PrivacySettingsSection,
  DSRForm,
  RequestReceipt,
  ConsentRecords,
  PrivacyRightsInfo,
} from './components'
import { LoadFailed } from '@/components/load-failed'

const reason = (err: unknown) => (err instanceof Error ? ` (${err.message})` : '')

export default function CompliancePage() {
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ done: boolean; text: string } | null>(null)
  const [activeTab, setActiveTab] = useState('privacy')

  // null means it did not load, which is not the same as empty.
  const [preferences, setPreferences] = useState<PrivacySettings | null>(null)
  const [consents, setConsents] = useState<Consent[] | null>(null)

  const [requestType, setRequestType] = useState<DataRequestType>('access')
  const [requestReason, setRequestReason] = useState('')
  const [savedRequest, setSavedRequest] = useState<DataRequest | null>(null)

  const loadPreferences = async () => setPreferences(await getPrivacySettings().catch(() => null))
  const loadConsents = async () => setConsents(await getConsents().catch(() => null))

  useEffect(() => {
    Promise.all([loadPreferences(), loadConsents()]).then(() => setLoading(false))
  }, [])

  const handleSavePreferences = async () => {
    if (!preferences) return

    setBusy(true)
    setMessage(null)
    try {
      await updatePrivacySettings(preferences)
      setMessage({ done: true, text: 'Privacy settings saved' })
    } catch (err) {
      // The API can save and still answer with an error, so show what it holds.
      await loadPreferences()
      setMessage({
        done: false,
        text: `Janua reported an error while saving${reason(err)}. The settings below are the ones it holds now.`,
      })
    } finally {
      setBusy(false)
    }
  }

  const handleWithdraw = async (consent: Consent) => {
    setMessage(null)
    try {
      await withdrawConsent(consent)
      setMessage({ done: true, text: 'Consent withdrawn' })
    } catch (err) {
      setMessage({
        done: false,
        text: `Janua reported an error while withdrawing the consent${reason(err)}. The records below are the ones it holds now.`,
      })
    }
    await loadConsents()
  }

  const handleSubmitRequest = async (e: React.FormEvent) => {
    e.preventDefault()

    setBusy(true)
    setMessage(null)
    setSavedRequest(null)
    try {
      setSavedRequest(
        await createDataRequest({
          request_type: requestType,
          description: requestReason.trim() || undefined,
        })
      )
      setRequestReason('')
    } catch (err) {
      setMessage({
        done: false,
        text: `Janua reported an error${reason(err)}. Your request may still have been saved, so ask an administrator before sending it again.`,
      })
    } finally {
      setBusy(false)
    }
  }

  const handleDownload = async () => {
    if (!savedRequest) return

    setBusy(true)
    setMessage(null)
    try {
      const data = await getRequestedData(savedRequest.request_id)
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      )
      const link = document.createElement('a')
      link.href = url
      link.download = `my-data-${savedRequest.request_id}.json`
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      setMessage({ done: false, text: `Your data could not be downloaded${reason(err)}.` })
    } finally {
      setBusy(false)
    }
  }

  if (loading) {
    return (
      <div className="bg-background flex min-h-screen items-center justify-center">
        <div className="text-center">
          <Loader2 className="text-muted-foreground mx-auto size-8 animate-spin" />
          <p className="text-muted-foreground mt-2 text-sm">Loading your privacy settings...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="bg-background min-h-screen">
      {/* Header */}
      <header className="border-b">
        <div className="container mx-auto p-4">
          <div className="flex items-center space-x-4">
            <Link
              href="/settings"
              aria-label="Back to settings"
              className="text-muted-foreground hover:text-foreground"
            >
              <ArrowLeft className="size-5" />
            </Link>
            <FileCheck className="text-primary size-8" aria-hidden="true" />
            <div>
              <h1 className="text-2xl font-bold">Privacy & Compliance</h1>
              <p className="text-muted-foreground text-sm">
                Manage your privacy settings and exercise your data rights
              </p>
            </div>
          </div>
        </div>
      </header>

      <div className="container mx-auto px-4 py-8">
        {message && (
          <Card
            role={message.done ? 'status' : 'alert'}
            className={`mb-6 ${message.done ? 'border-green-500' : 'border-destructive'}`}
          >
            <CardContent className="pt-6">
              <div
                className={`flex items-center gap-2 ${
                  message.done ? 'text-green-700 dark:text-green-400' : 'text-destructive'
                }`}
              >
                {message.done ? (
                  <CheckCircle2 className="size-5 shrink-0" aria-hidden="true" />
                ) : (
                  <AlertCircle className="size-5 shrink-0" aria-hidden="true" />
                )}
                <span>{message.text}</span>
              </div>
            </CardContent>
          </Card>
        )}

        <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-6">
          <TabsList className="grid h-auto w-full grid-cols-1 sm:grid-cols-3">
            <TabsTrigger value="privacy" className="flex items-center gap-2">
              <Settings className="size-4" />
              Privacy Settings
            </TabsTrigger>
            <TabsTrigger value="requests" className="flex items-center gap-2">
              <FileText className="size-4" />
              Data Requests
            </TabsTrigger>
            <TabsTrigger value="consent" className="flex items-center gap-2">
              <Shield className="size-4" />
              Consent Management
            </TabsTrigger>
          </TabsList>

          {/* Privacy Settings Tab */}
          <TabsContent value="privacy" className="space-y-6">
            {preferences ? (
              <PrivacySettingsSection
                preferences={preferences}
                onPreferencesChange={setPreferences}
                onSave={handleSavePreferences}
                saving={busy}
              />
            ) : (
              <LoadFailed what="Your privacy settings" onRetry={loadPreferences} />
            )}
          </TabsContent>

          {/* Data Requests Tab */}
          <TabsContent value="requests" className="space-y-6">
            {savedRequest && (
              <RequestReceipt
                request={savedRequest}
                onDownload={handleDownload}
                downloading={busy}
              />
            )}
            <DSRForm
              selectedType={requestType}
              reason={requestReason}
              onTypeChange={setRequestType}
              onReasonChange={setRequestReason}
              onSubmit={handleSubmitRequest}
              submitting={busy}
            />
          </TabsContent>

          {/* Consent Management Tab */}
          <TabsContent value="consent" className="space-y-6">
            <ConsentRecords
              consents={consents ?? []}
              failed={consents === null}
              onRetry={loadConsents}
              onWithdraw={handleWithdraw}
            />
            <PrivacyRightsInfo />
          </TabsContent>
        </Tabs>
      </div>
    </div>
  )
}
