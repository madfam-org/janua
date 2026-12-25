'use client'

import { Loader2 } from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@janua/ui'
import { Button } from '@janua/ui'
import type { PrivacySettings } from '@/lib/api'
import { PROFILE_VISIBILITY_OPTIONS } from '../constants'
import { ToggleSetting } from './toggle-setting'

interface PrivacySettingsSectionProps {
  preferences: PrivacySettings
  onPreferencesChange: (preferences: PrivacySettings) => void
  onSave: () => void
  saving: boolean
}

export function PrivacySettingsSection({
  preferences,
  onPreferencesChange,
  onSave,
  saving,
}: PrivacySettingsSectionProps) {
  const updatePref = <K extends keyof PrivacySettings>(key: K, value: PrivacySettings[K]) => {
    onPreferencesChange({ ...preferences, [key]: value })
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Privacy Settings</CardTitle>
        <CardDescription>Control how your data is collected, used, and shared</CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {/* Data Collection */}
        <div className="space-y-4">
          <h3 className="text-lg font-semibold">Data Collection & Analytics</h3>
          <ToggleSetting
            label="Analytics"
            description="Allow your usage to be measured to improve the product"
            checked={preferences.analytics_tracking}
            onChange={(checked) => updatePref('analytics_tracking', checked)}
          />
          <ToggleSetting
            label="Personalization"
            description="Allow your activity to be used for personalized recommendations"
            checked={preferences.personalization}
            onChange={(checked) => updatePref('personalization', checked)}
          />
        </div>

        {/* Marketing */}
        <div className="space-y-4">
          <h3 className="text-lg font-semibold">Marketing & Communications</h3>
          <ToggleSetting
            label="Marketing Emails"
            description="Receive promotional emails"
            checked={preferences.email_marketing}
            onChange={(checked) => updatePref('email_marketing', checked)}
          />
          <ToggleSetting
            label="Product Updates"
            description="Receive emails about changes to the product"
            checked={preferences.email_product_updates}
            onChange={(checked) => updatePref('email_product_updates', checked)}
          />
          <ToggleSetting
            label="Security Alerts"
            description="Receive emails about the security of your account"
            checked={preferences.email_security_alerts}
            onChange={(checked) => updatePref('email_security_alerts', checked)}
          />
        </div>

        {/* Data Sharing */}
        <div className="space-y-4">
          <h3 className="text-lg font-semibold">Data Sharing</h3>
          <ToggleSetting
            label="Third-Party Sharing"
            description="Allow sharing anonymized data with trusted partners"
            checked={preferences.third_party_sharing}
            onChange={(checked) => updatePref('third_party_sharing', checked)}
          />

          <div className="space-y-2 rounded-lg border p-4">
            <p className="font-medium">Profile Visibility</p>
            <p className="text-muted-foreground text-sm">Control who can see your profile</p>
            <div className="mt-3 space-y-2">
              {PROFILE_VISIBILITY_OPTIONS.map((option) => (
                <label
                  key={option.value}
                  className={`flex cursor-pointer items-start space-x-3 rounded-lg border p-3 ${
                    preferences.profile_visibility === option.value
                      ? 'border-primary bg-primary/5'
                      : 'border-border hover:border-primary/50'
                  }`}
                >
                  <input
                    type="radio"
                    name="profile_visibility"
                    value={option.value}
                    checked={preferences.profile_visibility === option.value}
                    onChange={(e) => updatePref('profile_visibility', e.target.value)}
                    className="mt-1 size-4"
                  />
                  <div>
                    <p className="font-medium">{option.label}</p>
                    <p className="text-muted-foreground text-sm">{option.description}</p>
                  </div>
                </label>
              ))}
            </div>
          </div>
        </div>

        <div className="flex justify-end border-t pt-4">
          <Button onClick={onSave} disabled={saving}>
            {saving ? (
              <>
                <Loader2 className="mr-2 size-4 animate-spin" />
                Saving...
              </>
            ) : (
              'Save Settings'
            )}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
