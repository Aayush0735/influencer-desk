import type { RunStatus } from './types'

export const UNAVAILABLE = 'Unavailable'
const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 })
export const count = (n: number | null | undefined) => (n === null || n === undefined ? UNAVAILABLE : n >= 10_000 ? compact.format(n) : n.toLocaleString('en'))
export const percent = (n: number | null | undefined) => (n === null || n === undefined ? UNAVAILABLE : `${n}%`)
export const date = (s: string | null | undefined) => (s ? new Date(s).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '')
export const dateTime = (s: string | null | undefined) =>
  s ? new Date(s).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''
export const words = (s: string | null | undefined) => {
  const text = (s ?? '').replaceAll('_', ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}
export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString('en')} ${n === 1 ? one : many}`
export const duration = (seconds: number) =>
  seconds < 60 ? `${seconds}s` : seconds < 3600 ? `${Math.floor(seconds / 60)}m ${seconds % 60}s` : seconds < 86400 ? `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m` : `${Math.floor(seconds / 86400)}d`
export function age(s: string | null) {
  if (!s) return UNAVAILABLE
  const hours = (Date.now() - new Date(s).getTime()) / 3.6e6
  return hours < 1 ? 'Under an hour old' : hours < 48 ? `${Math.round(hours)}h old` : `${Math.round(hours / 24)} days old`
}
export const engine = (name: string | null | undefined) => {
  if (!name) return ''
  const edited = name.endsWith('+edited')
  const base = name.replace('+edited', '')
  const label = base === 'rules-v1' ? 'Offline rules' : base === 'person' ? 'A person' : base
  return edited ? `${label}, edited by a person` : label
}
export const source = (name: string | null | undefined) =>
  ({ csv: 'Agency upload', upload: 'Agency upload', mock: 'Simulated dataset', meta: 'Meta Graph API', third_party: 'Data vendor', inferred_from_bio: 'Read from bio',
    inferred_from_city: 'Derived from city', inferred_from_content: 'Read from content', discovery: 'Discovery' })[name ?? ''] ?? words(name)

type Tone = 'good' | 'warn' | 'bad' | 'info' | 'plain'
export const RUN: Record<RunStatus, { label: string; tone: Tone }> = {
  queued: { label: 'Queued', tone: 'info' }, running: { label: 'Running', tone: 'info' },
  waiting_clarification: { label: 'Needs answers', tone: 'warn' }, waiting_shortlist_approval: { label: 'Shortlist needs approval', tone: 'warn' },
  waiting_message_approval: { label: 'Messages need approval', tone: 'warn' }, waiting_responses: { label: 'Waiting for replies', tone: 'plain' },
  interrupted: { label: 'Interrupted', tone: 'bad' }, failed: { label: 'Failed', tone: 'bad' }, completed: { label: 'Completed', tone: 'good' }, cancelled: { label: 'Cancelled', tone: 'plain' },
}
export const tone = (value: string | null | undefined): Tone => {
  switch (value) {
    case 'Highly Recommended': case 'Recommended': case 'sent': case 'delivered': case 'replied': case 'approved': case 'succeeded': case 'valid_format': case 'Interested':
    case 'Shared Phone Number': case 'Shared Email': return 'good'
    case 'Review Needed': case 'pending_approval': case 'manual_required': case 'follow_up_required': case 'partial': case 'incomplete': case 'Negotiating Pricing':
    case 'Follow-up Required': case 'interrupted': return 'warn'
    case 'failed': case 'invalid': case 'opted_out': case 'Opted Out': return 'bad'
    case 'sending': case 'running': case 'Requesting More Information': return 'info'
    default: return 'plain'
  }
}
export const STAGES: Record<string, string> = {
  input_validation: 'Checking the file', campaign_understanding: 'Reading the brief', influencer_discovery: 'Searching for influencers', duplicate_detection: 'Removing duplicates',
  profile_enrichment: 'Enriching profiles', influencer_evaluation: 'Scoring influencers', ranking: 'Ranking', message_generation: 'Writing messages',
  outreach_execution: 'Sending approved messages', response_classification: 'Classifying replies', contact_validation: 'Checking contact details', crm_update: 'Updating records',
  final_report: 'Writing the final report', completed: 'Completed',
}
export const stage = (s: string | null) => (s ? STAGES[s] ?? RUN[s as RunStatus]?.label ?? words(s) : 'Starting')
export const COMPONENTS: Record<string, string> = { niche: 'Niche relevance', engagement: 'Engagement quality', location: 'Audience and location', followers: 'Follower range', content: 'Content and brand fit' }
