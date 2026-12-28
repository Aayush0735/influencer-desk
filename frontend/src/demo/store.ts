/** Everything the full platform keeps in PostgreSQL. In the public demo it stays in the visitor's own browser. */
import type { AgentLog, Campaign, Client, ComponentScore, Filters, MessageSettings, Requirements, RunStatus, User, Weights } from '../services/types'

export interface Influencer {
  id: number; username: string; profile_url: string; is_simulated: boolean; source: string; verification_status: string; data_retrieved_at: string | null
  values: {
    full_name?: string; bio?: string; niche?: string[]; captions?: string[]; city?: string; country?: string; languages?: string[]; followers?: number; following?: number
    posts_count?: number; engagement_rate?: number; audience?: Record<string, unknown>; rate_min?: number; rate_currency?: string
  }
  sources: Record<string, string>; providers: Record<string, string[]>; uploaded: Record<string, unknown> | null
}
export interface Link {
  id: number; campaign_id: number; influencer_id: number; execution_id: string; origin: 'discovery' | 'upload'; stage: string; error: string | null
  score: number | null; confidence: number | null; scores: Record<string, ComponentScore>; recommendation: string | null; reason: string | null; missing_fields: string[]
  flags: string[]; engine: string | null; rank: number | null; suggested: boolean; shortlisted: boolean | null; created_at: string
}
export interface Draft {
  id: number; link_id: number; variant: number; selected: boolean; body: string; engine: string; warnings: string[]; status: string; approved_body: string | null
  approved_at: string | null; provider: string | null; sent_at: string | null; attempts: number; error: string | null; next_follow_up_at: string | null
  events: { at: string; kind: string; detail: string | null }[]
}
export interface Answer {
  id: number; link_id: number; body: string; category: string | null; summary: string | null; engine: string | null; requires_human_review: boolean; source: string
  received_at: string; processed: boolean; contacts: import('./agents').FoundContact[]
}
export interface Detail {
  id: number; influencer_id: number; campaign_id: number; type: 'phone' | 'email'; value: string; masked: string; provenance: string; source: string; validation_status: string
  flags: string[]; verified_at: string | null; created_at: string
}
export interface Job {
  id: string; campaign_id: number; workflow_type: 'existing_database' | 'discovery'; status: RunStatus; next: string; stage: string | null; agent: string | null
  total: number; stage_total: number; stage_processed: number; retry_count: number; error: string | null; started_at: string; finished_at: string | null; updated_at: string
  target: number; shortlist_size: number; filename: string | null; upload_id: number | null; mapping: Record<string, string | null>; names: string[]; logs: AgentLog[]
  approvals: { type: string; status: string; detail: Record<string, number>; requested_at: string; decided_at: string | null }[]
}
export interface Upload { id: number; filename: string; columns: string[]; rows: string[][] }
export interface Plan {
  id: number; name: string; brief: string; client_id: number; requirements: Requirements; filters: Filters; scoring_weights: Weights; message_settings: MessageSettings; created_at: string
}
export interface State {
  version: number; seq: number; role: User['role']; clients: Client[]; campaigns: Plan[]; runs: Job[]; influencers: Influencer[]; links: Link[]; drafts: Draft[]; answers: Answer[]
  contacts: Detail[]; uploads: Upload[]; suppressed: { id: number; username: string; reason: string; source: string; created_at: string }[]
  audit: { id: number; at: string; user: string; action: string; entity: string | null; entity_id: string | null }[]
}
export type { Campaign }

const KEY = 'influencer-desk-demo'
const VERSION = 1
export const now = () => new Date().toISOString()

const fresh = (): State => ({
  version: VERSION, seq: 100, role: 'manager', clients: [{ id: 1, name: 'Aurora Threads (demo)', industry: 'Fashion', brand_voice: 'Warm, confident and down to earth' }],
  campaigns: [], runs: [], influencers: [], links: [], drafts: [], answers: [], contacts: [], uploads: [], suppressed: [], audit: [],
})

function load(): State {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? 'null') as State | null
    if (saved?.version === VERSION) {
      // Work that was under way when the page closed stopped with it, like a server restart. "Resume" continues it.
      for (const r of saved.runs) if (r.status === 'running' || r.status === 'queued') r.status = 'interrupted'
      return saved
    }
  } catch { /* storage is blocked or damaged: start again */ }
  return fresh()
}

export const db: State = load()
export const nextId = () => ++db.seq

export function save() {
  try { localStorage.setItem(KEY, JSON.stringify(db)) } catch { /* private window or full storage: the demo still works until the page closes */ }
}
export function reset() {
  Object.assign(db, fresh(), { role: db.role })
  save()
}
export function audit(action: string, entity: string | null = null, id: string | number | null = null) {
  db.audit.unshift({ id: nextId(), at: now(), user: `${db.role}@agency.example.com`, action, entity, entity_id: id === null ? null : String(id) })
  db.audit.length = Math.min(db.audit.length, 200)
}
