import type { DataRequestType } from '@/lib/api'

export const REQUEST_TYPES: Array<{
  value: DataRequestType
  label: string
  description: string
  gdprArticle: string
}> = [
  {
    value: 'access',
    label: 'Access My Data',
    description: 'Request a copy of all personal data we hold about you',
    gdprArticle: 'GDPR Article 15',
  },
  {
    value: 'erasure',
    label: 'Delete My Data',
    description: 'Request deletion of your personal data (Right to be Forgotten)',
    gdprArticle: 'GDPR Article 17',
  },
  {
    value: 'rectification',
    label: 'Correct My Data',
    description: 'Request correction of inaccurate or incomplete personal data',
    gdprArticle: 'GDPR Article 16',
  },
  {
    value: 'restriction',
    label: 'Restrict Processing',
    description: 'Request restriction of processing of your personal data',
    gdprArticle: 'GDPR Article 18',
  },
  {
    value: 'portability',
    label: 'Data Portability',
    description: 'Request your data in a structured, machine-readable format',
    gdprArticle: 'GDPR Article 20',
  },
  {
    value: 'objection',
    label: 'Object to Processing',
    description: 'Object to processing of your personal data',
    gdprArticle: 'GDPR Article 21',
  },
]

export const PROFILE_VISIBILITY_OPTIONS = [
  { value: 'public', label: 'Public', description: 'Anyone can view' },
  { value: 'private', label: 'Private', description: 'Only you' },
]
