export type Role = 'admin' | 'manager' | 'viewer'
export interface User { id: number; email: string; full_name: string; role: Role; is_active: boolean; client_ids?: number[] }
export interface Session { user: User; ai_engine: string; ai_live: boolean }
export interface Client { id: number; name: string; industry: string | null; brand_voice: string | null }

export interface Filters {
  niche?: string[]; country?: string | null; city?: string | null; min_followers?: number | null; max_followers?: number | null
  minimum_engagement_rate?: number | null; language?: string[]; audience_country?: string | null
  budget_min?: number | null; budget_max?: number | null; budget_currency?: string | null; objective?: string | null
}
export interface Requirements extends Filters {
  keywords?: string[]; collaboration_type?: string | null; missing_required?: string[]; missing_optional?: string[]; questions?: string[]; notes?: string[]
}
export type Weights = Record<'niche' | 'engagement' | 'location' | 'followers' | 'content', number>
export interface MessageSettings {
  brand_name: string; sender_name: string; tone: 'formal' | 'casual'; language: string; length: 'short' | 'medium' | 'long'
  collaboration_type: string; campaign_details: string; variations: number
}
export interface Campaign {
  id: number; name: string; brief: string; client_id: number; client_name: string; requirements: Requirements; filters: Filters
  scoring_weights: Weights; message_settings: MessageSettings; created_at: string; influencers?: number; funnel?: Funnel
  latest_run?: { id: string; status: RunStatus; workflow_type: string } | null
}
export interface Funnel {
  total_influencers: number; in_campaigns: number; discovered: number; uploaded: number; analysed: number; shortlisted: number; failed: number
  messages_drafted: number; messages_approved: number; messages_sent: number; messages_failed: number; manual_required: number; responses: number
  positive_responses: number; opted_out: number; pending_responses: number; phones_collected: number; emails_collected: number; public_contacts: number
  response_rate: number | null
}
export type RunStatus =
  | 'queued' | 'running' | 'waiting_clarification' | 'waiting_shortlist_approval' | 'waiting_message_approval' | 'waiting_responses'
  | 'interrupted' | 'failed' | 'completed' | 'cancelled'
export interface Run {
  id: string; campaign_id: number; campaign_name: string; workflow_type: 'existing_database' | 'discovery'; status: RunStatus
  current_stage: string | null; current_agent: string | null; total_records: number; stage_total: number; stage_processed: number
  retry_count: number; error: string | null; started_at: string | null; finished_at: string | null; created_at: string; elapsed_seconds: number
  is_retry: boolean; filename?: string | null
}
export interface AgentLog {
  id: number; agent: string; stage: string; status: string; records_processed: number; records_succeeded: number; records_failed: number
  retry_count: number; engine: string | null; message: string | null; errors: Record<string, string | number>[]; started_at: string; duration_ms: number | null
}
export interface RunDetail extends Run {
  funnel: Funnel; requirements: Requirements; message_counts: Record<string, number>; failed_records: number; engine: string; logs: AgentLog[]
  approvals: { type: string; status: string; detail: Record<string, number>; requested_at: string; decided_at: string | null }[]
}
export interface ComponentScore { points: number | null; max_points: number; explanation: string }
export interface Person {
  id: number; influencer_id: number; campaign_id: number; campaign_name: string; username: string; full_name: string | null; profile_url: string
  niche: string[]; city: string | null; country: string | null; followers: number | null; engagement_rate: number | null; score: number | null
  confidence: number | null; recommendation: string | null; reason: string | null; scores: Record<string, ComponentScore>; missing_fields: string[]
  flags: string[]; rank: number | null; suggested: boolean; shortlisted: boolean | null; stage: string; error: string | null; source: string
  is_simulated: boolean; data_retrieved_at: string | null; execution_id: string | null; analysis_engine?: string | null
}
export interface Page<T> { total: number; page: number; page_size: number; items: T[] }
export interface Variant { id: number; variant: number; body: string; selected: boolean; status: string; warnings: string[] }
export interface Message {
  id: number; campaign_influencer_id: number; campaign_id: number; campaign_name: string; influencer_id: number; username: string; profile_url: string
  is_simulated: boolean; score: number | null; variant: number; selected: boolean; body: string; engine: string; warnings: string[]; status: string
  approved_at: string | null; provider: string | null; sent_at: string | null; attempts: number; error: string | null; next_follow_up_at: string | null
  execution_id: string | null; variants: Variant[]; response_category: string | null; last_interaction_at: string
}
export interface Reply {
  id: number; campaign_id: number; campaign_name: string; influencer_id: number; username: string; body: string | null; category: string | null
  summary: string | null; engine: string | null; requires_human_review: boolean; source: string; received_at: string; processed: boolean; is_simulated: boolean
}
export interface Contact {
  id: number; influencer_id: number; username: string; type: 'phone' | 'email'; masked: string; provenance: string; source: string
  validation_status: string; flags: string[]; verified_at: string | null; created_at: string; is_simulated: boolean; campaign_id: number | null
}
export interface Dashboard {
  funnel: Funnel; responses: Record<string, number>; recommendations: Record<string, number>; follow_ups_due: number; simulated_records: number
  attention: { id: string; campaign_id: number; campaign_name: string; status: RunStatus }[]
  activity: { at: string; kind: string; detail: string | null; username: string; influencer_id: number }[]
}
export interface Options { niches: string[]; countries: string[]; languages: string[]; cities: string[]; city_country: Record<string, string> }
