/** Answers the dashboard's API requests in the public demo, from the visitor's own browser. Mirrors backend/app/api. */
import type { Funnel, User } from '../services/types'
import { agent, DemoError, start, type BriefResult } from './agents'
import { audit, db, nextId, now, reset, save, type Draft, type Job, type Link } from './store'
import {
  addDrafts, advance, analyse, applyOutcome, chosenDraft, decide, dispatch, event, isBlocked, launch, linksOf, markSent, order, person, planOf, profile, settingsFor, storeContacts, suppress,
} from './workflow'

type Json = Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any -- request bodies, read field by field
interface Ask { params: URLSearchParams; json: Json; form?: FormData; id: string }
class FileAnswer { constructor(readonly content: Blob, readonly name: string) {} }

const CATEGORIES = ['Interested', 'Not Interested', 'Requesting More Information', 'Shared Phone Number', 'Shared Email', 'Negotiating Pricing', 'Follow-up Required', 'No Response', 'Opted Out']
const POSITIVE = ['Interested', 'Requesting More Information', 'Shared Phone Number', 'Shared Email', 'Negotiating Pricing']
const PEOPLE: User[] = [
  { id: 1, email: 'admin@agency.example.com', full_name: 'Demo Admin', role: 'admin', is_active: true },
  { id: 2, email: 'manager@agency.example.com', full_name: 'Demo Manager', role: 'manager', is_active: true, client_ids: [1] },
  { id: 3, email: 'viewer@agency.example.com', full_name: 'Demo Viewer', role: 'viewer', is_active: true, client_ids: [1] },
]
const refuse = (message: string, status = 409): never => { throw new DemoError(message, status) }
const found = <T>(x: T | undefined, what: string): T => x ?? refuse(`${what} not found.`, 404)
const round = (n: number) => Math.round(n * 10) / 10
const linkOf = (id: number) => db.links.find((l) => l.id === id)!
const scoped = (campaign: number | null, run?: string) => db.links.filter((l) => (!campaign || l.campaign_id === campaign) && (!run || l.execution_id === run))

// ---------------------------------------------------------------- figures

function funnel(campaign: number | null, run?: string): Funnel {
  const people = scoped(campaign, run), ids = new Set(people.map((l) => l.id))
  const drafts = db.drafts.filter((d) => ids.has(d.link_id)), answers = db.answers.filter((a) => ids.has(a.link_id))
  const each = (list: { link_id: number }[]) => new Set(list.map((x) => x.link_id)).size
  const sent = new Set(drafts.filter((d) => d.sent_at).map((d) => d.link_id)), replied = each(answers.filter((a) => sent.has(a.link_id)))
  const contacts = db.contacts.filter((c) => c.validation_status === 'valid_format' && people.some((l) => l.influencer_id === c.influencer_id && l.campaign_id === c.campaign_id))
  const distinct = (provenance: string, type?: string) => new Set(contacts.filter((c) => c.provenance === provenance && (!type || c.type === type)).map((c) => c.value)).size
  return {
    total_influencers: campaign || run ? new Set(people.map((l) => l.influencer_id)).size : db.influencers.length, in_campaigns: people.length,
    discovered: people.filter((l) => l.origin === 'discovery').length, uploaded: people.filter((l) => l.origin === 'upload').length,
    analysed: people.filter((l) => l.score !== null).length, shortlisted: people.filter((l) => l.shortlisted).length, failed: people.filter((l) => l.stage === 'failed').length,
    messages_drafted: each(drafts), messages_approved: each(drafts.filter((d) => d.approved_at)), messages_sent: sent.size, messages_failed: each(drafts.filter((d) => d.status === 'failed')),
    manual_required: each(drafts.filter((d) => d.status === 'manual_required')), responses: replied, positive_responses: each(answers.filter((a) => POSITIVE.includes(a.category ?? ''))),
    opted_out: each(answers.filter((a) => a.category === 'Opted Out')), pending_responses: sent.size - replied, phones_collected: distinct('provided', 'phone'), emails_collected: distinct('provided', 'email'),
    public_contacts: distinct('publicly_listed'), response_rate: sent.size ? round((replied / sent.size) * 100) : null,
  }
}

function breakdown(campaign: number | null) {
  const latest = new Map<number, string>()
  const ids = new Set(scoped(campaign).map((l) => l.id))
  for (const a of db.answers) if (a.category && ids.has(a.link_id)) latest.set(a.link_id, a.category)
  const result = Object.fromEntries(CATEGORIES.map((c) => [c, [...latest.values()].filter((v) => v === c).length]))
  result['No Response'] = funnel(campaign).pending_responses
  return result
}

// ---------------------------------------------------------------- shapes the pages expect

const campaignOut = (c: (typeof db.campaigns)[number]) => ({ ...c, client_name: db.clients.find((x) => x.id === c.client_id)!.name })
const elapsed = (r: Job) => Math.round((Date.parse(r.finished_at ?? (r.status === 'running' ? now() : r.updated_at)) - Date.parse(r.started_at)) / 1000)
const runOut = (r: Job) => ({
  id: r.id, campaign_id: r.campaign_id, campaign_name: planOf(r.campaign_id).name, workflow_type: r.workflow_type, status: r.status, current_stage: r.status === 'running' ? r.stage : r.status,
  current_agent: r.status === 'running' ? r.agent : null, total_records: r.total, stage_total: r.stage_total, stage_processed: r.stage_processed, retry_count: r.retry_count, error: r.error,
  started_at: r.started_at, finished_at: r.finished_at, created_at: r.started_at, elapsed_seconds: Math.max(0, elapsed(r)), is_retry: false, filename: r.filename,
})
const personOut = (l: Link) => {
  const i = person(l), v = i.values
  return {
    id: l.id, influencer_id: i.id, campaign_id: l.campaign_id, campaign_name: planOf(l.campaign_id).name, username: i.username, full_name: v.full_name ?? null, profile_url: i.profile_url,
    niche: v.niche ?? [], city: v.city ?? null, country: v.country ?? null, followers: v.followers ?? null, engagement_rate: v.engagement_rate ?? null, score: l.score, confidence: l.confidence,
    recommendation: l.recommendation, reason: l.reason, scores: l.scores, missing_fields: l.missing_fields, flags: l.flags, rank: l.rank, suggested: l.suggested, shortlisted: l.shortlisted, stage: l.stage,
    error: l.error, source: i.source, is_simulated: i.is_simulated, data_retrieved_at: i.data_retrieved_at, execution_id: l.execution_id, analysis_engine: l.engine,
  }
}
const messageOut = (d: Draft) => {
  const l = linkOf(d.link_id), i = person(l)
  const variants = db.drafts.filter((x) => x.link_id === l.id).map((x) => ({ id: x.id, variant: x.variant, body: x.body, selected: x.selected, status: x.status, warnings: x.warnings }))
  const reply = db.answers.filter((a) => a.link_id === l.id).at(-1)
  return {
    id: d.id, campaign_influencer_id: l.id, campaign_id: l.campaign_id, campaign_name: planOf(l.campaign_id).name, influencer_id: i.id, username: i.username, profile_url: i.profile_url,
    is_simulated: i.is_simulated, score: l.score, variant: d.variant, selected: d.selected, body: d.body, engine: d.engine, warnings: d.warnings, status: d.status, approved_at: d.approved_at,
    provider: d.provider, sent_at: d.sent_at, attempts: d.attempts, error: d.error, next_follow_up_at: d.next_follow_up_at, execution_id: l.execution_id, variants,
    response_category: reply?.category ?? null, last_interaction_at: d.events.at(-1)?.at ?? l.created_at,
  }
}
const answerOut = (a: (typeof db.answers)[number]) => {
  const l = linkOf(a.link_id), i = person(l)
  return {
    id: a.id, campaign_id: l.campaign_id, campaign_name: planOf(l.campaign_id).name, influencer_id: i.id, username: i.username, body: a.body, category: a.category, summary: a.summary, engine: a.engine,
    requires_human_review: a.requires_human_review, source: a.source, received_at: a.received_at, processed: a.processed, is_simulated: i.is_simulated,
  }
}
const contactOut = (c: (typeof db.contacts)[number]) => {
  const i = db.influencers.find((x) => x.id === c.influencer_id)!
  return { ...c, value: undefined, username: i.username, is_simulated: i.is_simulated } // the full value needs /reveal
}

// ---------------------------------------------------------------- message rules, as in backend/app/services/messages.py

const draftFor = (id: string) => found(db.drafts.find((d) => d.id === Number(id)), 'Message')
function approve(d: Draft) {
  if (!['pending_approval', 'rejected'].includes(d.status)) refuse(`A message with status '${d.status}' cannot be approved.`)
  if (isBlocked(person(linkOf(d.link_id)).username)) refuse('This influencer opted out.')
  const blocking = d.warnings.filter((w) => /placeholder|limit$|empty/i.test(w))
  if (blocking.length) refuse(`Fix this first: ${blocking.join('; ')}.`)
  const others = db.drafts.filter((x) => x.link_id === d.link_id && x !== d)
  const other = others.find((x) => !['pending_approval', 'rejected'].includes(x.status))
  if (other && !['approved', 'manual_required'].includes(other.status)) refuse('Another version was already sent to this influencer.')
  if (other) Object.assign(other, { status: 'pending_approval', approved_body: null })
  for (const x of others) x.selected = false
  Object.assign(d, { selected: true, status: 'approved', approved_body: d.body, approved_at: now() })
  event(d, 'approved')
}
function reject(d: Draft, reason: string | null = null) {
  if (!['pending_approval', 'approved', 'manual_required'].includes(d.status)) refuse(`A message with status '${d.status}' cannot be rejected.`)
  Object.assign(d, { status: 'rejected', approved_body: null, approved_at: null })
  event(d, 'rejected', reason)
}

// ---------------------------------------------------------------- replies

const key = (text: string) => text.split(/\s+/).join(' ').trim().toLowerCase()
function storeReply(l: Link, body: string, source: string) {
  if (db.answers.some((a) => a.link_id === l.id && key(a.body) === key(body))) return false
  db.answers.push({ id: nextId(), link_id: l.id, body: body.slice(0, 5000), category: null, summary: null, engine: null, requires_human_review: false, source, received_at: now(), processed: false, contacts: [] })
  return true
}
async function importRows(campaign: number, rows: { username: string; message: string }[], source: string) {
  const { results } = await agent<{ results: { handle: string | null; problem: string | null }[] }>('handles', { names: rows.map((r) => r.username) })
  const out = { imported: 0, duplicates: 0, skipped: [] as { row: number; username: string; reason: string }[] }
  rows.forEach((r, n) => {
    const l = scoped(campaign).find((x) => person(x).username === results[n].handle)
    const reason = results[n].problem ?? (!r.message.trim() ? 'Empty message' : !l ? 'Not in this campaign' : !db.drafts.some((d) => d.link_id === l.id && d.sent_at) ? 'Not contacted yet' : null)
    if (reason) out.skipped.push({ row: n + 2, username: r.username.slice(0, 60), reason })
    else out[storeReply(l!, r.message.trim(), source) ? 'imported' : 'duplicates']++
  })
  return out
}
async function processReplies(campaign: number) {
  for (const run of db.runs.filter((r) => r.campaign_id === campaign && r.status === 'waiting_responses')) void advance(run)
  // Replies that arrive after a run has finished are handled directly, by the same agents.
  const done = new Set(db.runs.filter((r) => ['completed', 'cancelled'].includes(r.status)).map((r) => r.id))
  const late = db.answers.filter((a) => !a.processed && linkOf(a.link_id).campaign_id === campaign && done.has(linkOf(a.link_id).execution_id))
  if (late.length) { await analyse(late); late.forEach(storeContacts); late.forEach(applyOutcome) }
}
const base64 = async (file: Blob) => {
  const bytes = new Uint8Array(await file.arrayBuffer())
  let text = ''
  for (let i = 0; i < bytes.length; i += 32_768) text += String.fromCharCode(...bytes.subarray(i, i + 32_768))
  return btoa(text)
}
const readFile = async (file: File) => {
  if (file.size > 1_000_000) refuse('The public demo reads files up to 1 MB.', 422)
  return agent<{ columns: string[]; rows: string[][]; mapping: Record<string, string | null>; fields: Record<string, string> }>('upload', { name: file.name, file: await base64(file) })
}

// ---------------------------------------------------------------- reports, as in backend/app/services/reports.py

const REPORTS: Record<string, string> = { influencers: 'Campaign influencers', discovery: 'Discovery', outreach: 'Outreach', contacts: 'Contact collection', responses: 'Response analysis', conversion: 'Conversion' }
const known = (v: unknown) => (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length) ? 'Unavailable' : Array.isArray(v) ? v.join(', ') : v)
const yes = (v: unknown) => (v ? 'Yes' : 'No')
const stamp = (s: string | null) => (s ? s.slice(0, 16).replace('T', ' ') : '')
function report(kind: string, campaign: number | null, full: boolean): [string[], unknown[][]] {
  const people = scoped(campaign).sort((a, b) => a.campaign_id - b.campaign_id || (a.rank ?? 1e9) - (b.rank ?? 1e9) || a.id - b.id).map(personOut), ids = new Set(people.map((p) => p.id))
  switch (kind) {
    case 'influencers': return [['Campaign', 'Username', 'Profile URL', 'Niche', 'City', 'Country', 'Followers', 'Engagement %', 'Score', 'Confidence %', 'Recommendation', 'Reason', 'Missing data', 'Flags', 'Stage', 'Simulated'],
      people.map((p) => [p.campaign_name, p.username, p.profile_url, known(p.niche), known(p.city), known(p.country), known(p.followers), known(p.engagement_rate), known(p.score), known(p.confidence), known(p.recommendation), p.reason ?? '', p.missing_fields.join(', '), p.flags.join('; '), p.stage, yes(p.is_simulated)])]
    case 'discovery': return [['Campaign', 'Rank', 'Username', 'Source', 'Retrieved at (UTC)', 'Followers', 'Engagement %', 'Niche', 'Country', 'Score', 'Recommendation', 'Proposed', 'Shortlisted', 'Simulated'],
      people.filter((p) => linkOf(p.id).origin === 'discovery').map((p) => [p.campaign_name, p.rank ?? '', p.username, p.source, stamp(p.data_retrieved_at), known(p.followers), known(p.engagement_rate), known(p.niche), known(p.country), known(p.score), known(p.recommendation), yes(p.suggested), p.shortlisted === null ? 'Undecided' : yes(p.shortlisted), yes(p.is_simulated)])]
    case 'outreach': return [['Campaign', 'Username', 'Status', 'Message', 'Written by', 'Approved at (UTC)', 'Channel', 'Sent at (UTC)', 'Attempts', 'Next follow-up (UTC)', 'Error', 'Simulated'],
      db.drafts.filter((d) => d.selected && ids.has(d.link_id)).map(messageOut).map((m) => [m.campaign_name, m.username, m.status, m.body, m.engine, stamp(m.approved_at), m.provider ?? '', stamp(m.sent_at), m.attempts, stamp(m.next_follow_up_at), m.error ?? '', yes(m.is_simulated)])]
    case 'contacts': return [['Username', 'Type', 'Value', 'Origin', 'Source', 'Format check', 'Confirmed by a person', 'Flags', 'Recorded at (UTC)', 'Simulated'],
      db.contacts.filter((c) => !campaign || c.campaign_id === campaign).map((c) => { const i = db.influencers.find((x) => x.id === c.influencer_id)!; return [i.username, c.type, full && db.role !== 'viewer' ? c.value : c.masked, c.provenance.replaceAll('_', ' '), c.source, c.validation_status.replaceAll('_', ' '), yes(c.verified_at), c.flags.join('; '), stamp(c.created_at), yes(i.is_simulated)] })]
    case 'responses': return [['Campaign', 'Username', 'Received at (UTC)', 'Category', 'Summary', 'Reply', 'Needs review', 'Classified by', 'Source', 'Simulated'],
      db.answers.filter((a) => ids.has(a.link_id)).map(answerOut).map((a) => [a.campaign_name, a.username, stamp(a.received_at), a.category ?? 'Not processed', a.summary ?? '', a.body, yes(a.requires_human_review), a.engine ?? '', a.source, yes(a.is_simulated)])]
    default: return [['Campaign', 'In campaign', 'Analysed', 'Shortlisted', 'Approved', 'Sent', 'Replied', 'Response rate %', 'Positive replies', 'Phones shared', 'Emails shared', 'Opted out', 'Awaiting reply'],
      db.campaigns.filter((c) => !campaign || c.id === campaign).map((c) => { const f = funnel(c.id); return [c.name, f.in_campaigns, f.analysed, f.shortlisted, f.messages_approved, f.messages_sent, f.responses, f.response_rate ?? '', f.positive_responses, f.phones_collected, f.emails_collected, f.opted_out, f.pending_responses] })]
  }
}

// ---------------------------------------------------------------- routes

const campaignIn = (a: Ask) => Number(a.params.get('campaign_id')) || null
const runFor = (id: string) => found(db.runs.find((r) => r.id === id), 'Run')
const only = (run: Job, status: Job['status']) => { if (run.status !== status) refuse('This run is not waiting for that. Refresh the page to see where it stands.') }
const page = <T>(list: T[], a: Ask, most: number) => {
  const n = Math.max(1, Number(a.params.get('page')) || 1), size = Math.min(Number(a.params.get('page_size')) || 50, most)
  return { total: list.length, page: n, page_size: size, items: list.slice((n - 1) * size, n * size) }
}
const idle = (campaign: number) => { if (db.runs.some((r) => r.campaign_id === campaign && ['queued', 'running'].includes(r.status))) refuse('This campaign already has a run in progress. Wait for it to pause or finish.') }

const ROUTES: [string, RegExp, (a: Ask) => unknown][] = [
  ['POST', /^\/auth\/login$/, () => refuse('Choose a role to enter the demo.', 401)],
  ['GET', /^\/auth\/me$/, () => ({ user: PEOPLE.find((p) => p.role === db.role), ai_engine: 'rules-v1', ai_live: false })],
  ['GET', /^\/options$/, async () => (await start()).options],
  ['GET', /^\/samples\/briefs$/, async () => (await start()).briefs],
  ['GET', /^\/samples\/influencers\.csv$/, async () => new FileAnswer(new Blob([(await start()).influencers_csv]), 'sample_influencers.csv')],
  ['GET', /^\/integrations$/, async () => (await start()).integrations],
  ['GET', /^\/clients$/, () => db.clients],
  ['POST', /^\/clients$/, ({ json }) => {
    const name = String(json.name ?? '').trim()
    if (db.clients.some((c) => c.name.toLowerCase() === name.toLowerCase())) refuse('A client with this name already exists.')
    const client = { id: nextId(), name, industry: null, brand_voice: json.brand_voice ?? null }
    db.clients.push(client)
    audit('client.created', 'client', client.id)
    return client
  }],

  ['GET', /^\/campaigns$/, () => db.campaigns.map((c) => {
    const r = db.runs.find((x) => x.campaign_id === c.id)
    return { ...campaignOut(c), influencers: scoped(c.id).length, latest_run: r ? { id: r.id, status: r.status, workflow_type: r.workflow_type } : null }
  }).reverse()],
  ['POST', /^\/campaigns$/, ({ json }) => {
    const name = String(json.name ?? '').trim()
    if (db.campaigns.some((c) => c.client_id === json.client_id && c.name.toLowerCase() === name.toLowerCase())) refuse('This client already has a campaign with that name.')
    const c = { id: nextId(), name, brief: json.brief ?? '', client_id: json.client_id, requirements: {}, filters: tidy(json.filters), scoring_weights: json.scoring_weights ?? WEIGHTS, message_settings: json.message_settings ?? {}, created_at: now() }
    db.campaigns.push(c)
    audit('campaign.created', 'campaign', c.id)
    return campaignOut(c)
  }],
  ['POST', /^\/campaigns\/parse-brief$/, ({ json }) => agent<BriefResult>('brief', { name: json.name, text: json.brief, filters: tidy(json.filters) })],
  ['GET', /^\/campaigns\/(\d+)$/, ({ id }) => ({ ...campaignOut(found(planOf(Number(id)), 'Campaign')), funnel: funnel(Number(id)) })],
  ['PATCH', /^\/campaigns\/(\d+)$/, async ({ id, json }) => {
    const c = found(planOf(Number(id)), 'Campaign')
    if (json.brief !== undefined) c.brief = json.brief
    if (json.filters) c.filters = tidy(json.filters)
    if (json.message_settings) c.message_settings = json.message_settings
    if (json.scoring_weights) {
      c.scoring_weights = json.scoring_weights
      const people = scoped(c.id).filter((l) => Object.keys(l.scores).length)
      for (let i = 0; i < people.length; i += 100) {
        const part = people.slice(i, i + 100)
        const r = await agent<{ results: Partial<Link>[] }>('rescore', { items: part.map((l) => ({ scores: l.scores, flags: l.flags })), weights: json.scoring_weights })
        r.results.forEach((x, n) => Object.assign(part[n], x))
      }
      people.sort((a, b) => order({ ...a, confidence: 0 }, { ...b, confidence: 0 })).forEach((l, n) => { l.rank = n + 1 })
    }
    audit('campaign.updated', 'campaign', c.id)
    return campaignOut(c)
  }],
  ['POST', /^\/campaigns\/(\d+)\/discover$/, ({ id, json }) => {
    const c = found(planOf(Number(id)), 'Campaign')
    if (!c.brief.trim() && !c.filters.niche?.length) refuse('Add a campaign brief or choose a niche first.', 422)
    idle(c.id)
    return { execution_id: launch(c.id, 'discovery', { target: json.target ?? 200, shortlist_size: json.shortlist_size ?? 25 }).id }
  }],
  ['POST', /^\/uploads$/, async ({ form }) => {
    const file = form!.get('file') as File, r = await readFile(file), id = nextId()
    db.uploads.push({ id, filename: file.name, columns: r.columns, rows: r.rows })
    return { id, filename: file.name, columns: r.columns, total_rows: r.rows.length, preview: r.rows.slice(0, 10), mapping: r.mapping, fields: r.fields }
  }],
  ['POST', /^\/uploads\/(\d+)\/validate$/, async ({ id, json }) => {
    const file = found(db.uploads.find((u) => u.id === Number(id)), 'Upload')
    interface Valid { row: number; username: string; warnings: string[] }
    const r = await agent<{ total: number; valid: Valid[]; invalid: unknown[]; duplicates: unknown[] }>('validate', { columns: file.columns, rows: file.rows, mapping: json.mapping })
    const names = r.valid.map((v) => v.username)
    return {
      total: r.total, valid_count: names.length, invalid_count: r.invalid.length, duplicate_count: r.duplicates.length, already_in_database: db.influencers.filter((i) => names.includes(i.username)).length,
      valid_sample: names.slice(0, 50), invalid: r.invalid, duplicates: r.duplicates, warnings: r.valid.filter((v) => v.warnings.length),
    }
  }],
  ['POST', /^\/campaigns\/(\d+)\/process-upload$/, ({ id, json }) => {
    const file = found(db.uploads.find((u) => u.id === json.upload_id), 'Upload')
    idle(Number(id))
    return { execution_id: launch(Number(id), 'existing_database', { upload_id: file.id, mapping: json.mapping, filename: file.filename }).id }
  }],

  ['GET', /^\/executions$/, (a) => db.runs.filter((r) => !campaignIn(a) || r.campaign_id === campaignIn(a)).map(runOut)],
  ['GET', /^\/executions\/([\w-]+)$/, ({ id }) => {
    const r = runFor(id), counts: Record<string, number> = {}, mine = new Set(linksOf(r).map((l) => l.id))
    for (const d of db.drafts) if (d.selected && mine.has(d.link_id)) counts[d.status] = (counts[d.status] ?? 0) + 1
    return { ...runOut(r), funnel: funnel(r.campaign_id, r.id), requirements: planOf(r.campaign_id).requirements, message_counts: counts, failed_records: 0, engine: 'rules-v1', logs: r.logs, approvals: r.approvals }
  }],
  ['POST', /^\/executions\/([\w-]+)\/clarify$/, ({ id, json }) => {
    const r = runFor(id), answers = tidy(json)
    only(r, 'waiting_clarification')
    if (!Object.keys(answers).length) refuse('Answer at least one question.', 422)
    Object.assign(planOf(r.campaign_id).filters, answers)
    void advance(r)
  }],
  ['POST', /^\/executions\/([\w-]+)\/approve-shortlist$/, ({ id, json }) => {
    const r = runFor(id), wanted = new Set(json.approved_ids as number[]), people = linksOf(r, 'evaluated')
    only(r, 'waiting_shortlist_approval')
    if (!wanted.size) refuse('Select at least one influencer, or cancel the run.', 422)
    for (const l of people) Object.assign(l, { shortlisted: wanted.has(l.id), stage: wanted.has(l.id) ? 'shortlisted' : 'not_selected' })
    decide(r, 'shortlist', { approved: wanted.size, candidates: people.length })
    audit('shortlist.approved', 'execution', r.id)
    void advance(r)
  }],
  ['POST', /^\/executions\/([\w-]+)\/start-outreach$/, ({ id }) => {
    const r = runFor(id), mine = new Set(linksOf(r).map((l) => l.id)), n = db.drafts.filter((d) => d.status === 'approved' && mine.has(d.link_id)).length
    only(r, 'waiting_message_approval')
    if (!n) refuse('Approve at least one message first.', 422)
    decide(r, 'messages', { approved: n })
    audit('outreach.started', 'execution', r.id)
    void advance(r)
  }],
  ['POST', /^\/executions\/([\w-]+)\/close$/, ({ id }) => {
    const r = runFor(id)
    only(r, 'waiting_responses')
    r.next = 'report'
    void advance(r)
  }],
  ['POST', /^\/executions\/([\w-]+)\/resume$/, ({ id }) => {
    const r = runFor(id)
    if (!['failed', 'interrupted'].includes(r.status)) refuse('This run is not stopped.')
    audit('workflow.resumed', 'execution', r.id)
    void advance(r)
  }],
  ['POST', /^\/executions\/([\w-]+)\/cancel$/, ({ id }) => {
    Object.assign(runFor(id), { status: 'cancelled', finished_at: now() })
    audit('workflow.cancelled', 'execution', id)
  }],

  ['GET', /^\/influencers$/, (a) => {
    const p = a.params, text = (k: string) => p.get(k) ?? '', least = (k: string, v: number | null) => !text(k) || (v !== null && v >= Number(text(k)))
    const q = text('q').trim().replace(/^@/, '').toLowerCase()
    const list = scoped(campaignIn(a), text('execution_id') || undefined).map(personOut).filter((x) =>
      (!text('niche') || x.niche.includes(text('niche'))) && (['country', 'city', 'recommendation', 'source', 'stage'] as const).every((k) => !text(k) || x[k] === text(k))
      && least('min_followers', x.followers) && (!text('max_followers') || (x.followers !== null && x.followers <= Number(text('max_followers')))) && least('min_engagement', x.engagement_rate) && least('min_score', x.score)
      && (!text('shortlisted') || String(x.shortlisted === true) === text('shortlisted')) && (!q || x.username.includes(q) || (x.full_name ?? '').toLowerCase().includes(q)))
    const field = ({ followers: 'followers', engagement: 'engagement_rate', rank: 'rank', username: 'username', retrieved: 'data_retrieved_at' } as const)[text('sort')] ?? 'score'
    const way = text('order') === 'asc' ? 1 : -1
    list.sort((x, y) => {
      const m = x[field], n = y[field]
      return Number(m === null) - Number(n === null) || (m === null || n === null || m === n ? x.id - y.id : (m < n ? -1 : 1) * way)
    })
    return page(list, a, 500)
  }],
  ['GET', /^\/influencers\/(\d+)$/, ({ id }) => {
    const i = found(db.influencers.find((x) => x.id === Number(id)), 'Influencer'), links = db.links.filter((l) => l.influencer_id === i.id).reverse(), ids = new Set(links.map((l) => l.id))
    const drafts = db.drafts.filter((d) => ids.has(d.link_id)), answers = db.answers.filter((a) => ids.has(a.link_id)), v = i.values
    return {
      profile: {
        id: i.id, username: i.username, full_name: v.full_name ?? null, profile_url: i.profile_url, bio: v.bio ?? null, niche: v.niche ?? [], city: v.city ?? null, country: v.country ?? null, languages: v.languages ?? [],
        audience: v.audience ?? null, followers: v.followers ?? null, following: v.following ?? null, posts_count: v.posts_count ?? null, engagement_rate: v.engagement_rate ?? null, rate_min: v.rate_min ?? null,
        rate_currency: v.rate_currency ?? null, captions: v.captions ?? [], field_sources: i.sources, source: i.source, verification_status: i.verification_status, is_simulated: i.is_simulated,
        data_retrieved_at: i.data_retrieved_at, opted_out: isBlocked(i.username),
      },
      metrics: i.data_retrieved_at && v.followers !== undefined ? [{ at: i.data_retrieved_at, followers: v.followers, engagement_rate: v.engagement_rate ?? null, source: i.sources.followers }] : [],
      sources: Object.entries(i.providers).map(([provider, fields]) => ({ provider, reference: null, fields, retrieved_at: i.data_retrieved_at })),
      campaigns: links.map(personOut), messages: drafts.map(messageOut), responses: answers.map(answerOut), contacts: db.contacts.filter((c) => c.influencer_id === i.id).map(contactOut),
      timeline: [
        ...links.map((l) => ({ at: l.created_at, kind: 'added', text: `Added to ${planOf(l.campaign_id).name} by ${l.origin}` })),
        ...drafts.filter((d) => d.selected).flatMap((d) => d.events.map((e) => ({ at: e.at, kind: e.kind, text: e.detail }))), ...answers.map((a) => ({ at: a.received_at, kind: 'reply', text: a.body })),
      ].sort((a, b) => b.at.localeCompare(a.at)),
    }
  }],
  ['DELETE', /^\/influencers\/(\d+)$/, ({ id }) => {
    const i = found(db.influencers.find((x) => x.id === Number(id)), 'Influencer'), ids = new Set(db.links.filter((l) => l.influencer_id === i.id).map((l) => l.id))
    suppress(i.username, 'Erasure request', 'admin')
    db.drafts = db.drafts.filter((d) => !ids.has(d.link_id))
    db.answers = db.answers.filter((x) => !ids.has(x.link_id))
    db.contacts = db.contacts.filter((c) => c.influencer_id !== i.id)
    db.links = db.links.filter((l) => !ids.has(l.id))
    db.influencers = db.influencers.filter((x) => x !== i)
    audit('influencer.erased', 'influencer', id)
  }],

  ['GET', /^\/messages$/, (a) => {
    const q = (a.params.get('q') ?? '').trim().replace(/^@/, '').toLowerCase(), status = a.params.get('status'), ids = new Set(scoped(campaignIn(a)).map((l) => l.id)), counts: Record<string, number> = {}
    const all = db.drafts.filter((d) => d.selected && ids.has(d.link_id) && (!q || person(linkOf(d.link_id)).username.includes(q)))
    for (const d of all) counts[d.status] = (counts[d.status] ?? 0) + 1
    const list = all.filter((d) => !status || d.status === status).sort((x, y) => { const m = linkOf(x.link_id), n = linkOf(y.link_id); return n.campaign_id - m.campaign_id || (m.rank ?? 1e9) - (n.rank ?? 1e9) || x.id - y.id })
    const p = page(list, a, 200)
    return { ...p, counts, items: p.items.map(messageOut) }
  }],
  ['PATCH', /^\/messages\/(\d+)$/, async ({ id, json }) => {
    const d = draftFor(id), body = String(json.body ?? '').trim()
    if (!['pending_approval', 'approved', 'rejected', 'manual_required', 'failed'].includes(d.status)) refuse('This message was already sent, so it cannot be edited.')
    d.warnings = (await agent<{ problems: string[] }>('check', { text: body, settings: settingsFor(linkOf(d.link_id).campaign_id).settings })).problems
    if (body !== d.body) {
      Object.assign(d, { body, status: 'pending_approval', approved_body: null, approved_at: null, engine: d.engine.endsWith('+edited') ? d.engine : `${d.engine}+edited` })
      event(d, 'edited', 'Approval reset')
    }
    audit('message.edited', 'message', id)
    return messageOut(d)
  }],
  ['POST', /^\/messages\/bulk$/, ({ json }) => {
    const problems: { id: number; username: string; reason: string }[] = []
    let done = 0
    for (const id of json.ids as number[]) {
      const d = draftFor(String(id))
      try { if (json.action === 'approve') approve(d); else reject(d); done++ } catch (e) { problems.push({ id, username: person(linkOf(d.link_id)).username, reason: (e as Error).message }) }
    }
    audit(`message.bulk_${json.action}`, 'message')
    return { done, problems }
  }],
  ['POST', /^\/messages\/(\d+)\/approve$/, ({ id }) => { const d = draftFor(id); approve(d); audit('message.approved', 'message', id); return messageOut(d) }],
  ['POST', /^\/messages\/(\d+)\/reject$/, ({ id, json }) => { const d = draftFor(id); reject(d, json.reason ?? null); audit('message.rejected', 'message', id); return messageOut(d) }],
  ['POST', /^\/messages\/(\d+)\/send$/, async ({ id }) => {
    const d = draftFor(id)
    if (!['approved', 'failed', 'manual_required'].includes(d.status) || !d.selected) refuse(`A message with status '${d.status}' cannot be sent.`)
    if (d.approved_body !== d.body) refuse('The message needs approval first.')
    audit('message.send_requested', 'message', id)
    const result = await dispatch(d)
    return { ...messageOut(d), result }
  }],
  ['POST', /^\/messages\/(\d+)\/manual-sent$/, ({ id }) => {
    const d = draftFor(id)
    if (!['approved', 'manual_required', 'failed'].includes(d.status) || d.approved_body !== d.body) refuse('Approve the message before recording it as sent.')
    markSent(d, 'manual')
    audit('message.sent_manually', 'message', id)
    return messageOut(d)
  }],
  ['POST', /^\/messages\/(\d+)\/regenerate$/, async ({ id }) => {
    const l = linkOf(draftFor(id).link_id)
    if (db.drafts.some((d) => d.link_id === l.id && !['pending_approval', 'rejected'].includes(d.status))) refuse('One version is already approved or sent.')
    const r = await agent<{ results: { body: string; engine: string; warnings: string[] }[][] }>('messages', { items: [profile(person(l))], requirements: planOf(l.campaign_id).requirements, ...settingsFor(l.campaign_id) })
    db.drafts = db.drafts.filter((d) => d.link_id !== l.id)
    addDrafts(l.id, r.results[0])
    return messageOut(chosenDraft(l.id)!)
  }],

  ['GET', /^\/responses$/, (a) => {
    const ids = new Set(scoped(campaignIn(a)).map((l) => l.id)), category = a.params.get('category'), review = a.params.get('needs_review')
    return { items: db.answers.filter((x) => ids.has(x.link_id) && (!category || x.category === category) && (!review || String(x.requires_human_review) === review)).reverse().map(answerOut), breakdown: breakdown(campaignIn(a)) }
  }],
  ['POST', /^\/responses\/import$/, async ({ form }) => {
    const campaign = Number(form!.get('campaign_id')), r = await readFile(form!.get('file') as File), low = r.columns.map((c) => c.trim().toLowerCase())
    const name = low.findIndex((c) => ['username', 'instagram username', 'handle', 'instagram handle', 'from'].includes(c)), text = low.findIndex((c) => ['message', 'reply', 'response', 'text', 'body'].includes(c))
    if (name < 0 || text < 0) refuse("The file needs a 'username' column and a 'message' column.", 422)
    const result = await importRows(campaign, r.rows.map((x) => ({ username: x[name], message: x[text] })), 'file import')
    await processReplies(campaign)
    return result
  }],
  ['POST', /^\/campaigns\/(\d+)\/responses\/simulate$/, async ({ id }) => {
    const campaign = Number(id), mine = new Set(scoped(campaign).map((l) => person(l).username)), file = await readFile(new File([(await start()).replies_csv], 'replies.csv'))
    const r = await importRows(campaign, file.rows.map(([username, message]) => ({ username, message })).filter((x) => mine.has(x.username.replace('@', ''))), 'simulated replies')
    if (!r.imported && !r.duplicates) refuse('No contacted simulated influencer in this campaign has a sample reply.')
    await processReplies(campaign)
    return { ...r, skipped: [] }
  }],
  ['POST', /^\/responses\/manual$/, async ({ json }) => {
    const l = found(linkOf(json.campaign_influencer_id), 'Influencer')
    if (!db.drafts.some((d) => d.link_id === l.id && d.sent_at)) refuse('Record the outreach message as sent first.')
    if (!storeReply(l, String(json.message), 'entered by hand')) refuse('This reply is already recorded.')
    audit('response.entered', 'campaign_influencer', l.id)
    await processReplies(l.campaign_id)
    return { imported: 1 }
  }],
  ['PATCH', /^\/responses\/(\d+)$/, ({ id, json }) => {
    const a = found(db.answers.find((x) => x.id === Number(id)), 'Response')
    if (!a.processed) refuse('This reply is still being processed.')
    if (json.category && json.category !== a.category) { Object.assign(a, { category: json.category, engine: 'person' }); applyOutcome(a) }
    a.requires_human_review = false
    audit('response.reviewed', 'response', id)
    return answerOut(a)
  }],
  ['GET', /^\/contacts$/, (a) => db.contacts.filter((c) => !campaignIn(a) || c.campaign_id === campaignIn(a)).reverse().map(contactOut)],
  ['POST', /^\/contacts\/(\d+)\/reveal$/, ({ id }) => { audit('contact.revealed', 'contact', id); return { value: found(db.contacts.find((c) => c.id === Number(id)), 'Contact').value } }],
  ['POST', /^\/contacts\/(\d+)\/verify$/, ({ id }) => {
    const c = found(db.contacts.find((x) => x.id === Number(id)), 'Contact')
    if (c.validation_status !== 'valid_format') refuse('Only a contact with a valid format can be confirmed.')
    c.verified_at = now()
    audit('contact.verified', 'contact', id)
    return contactOut(c)
  }],

  ['GET', /^\/dashboard$/, (a) => {
    const campaign = campaignIn(a), people = scoped(campaign), ids = new Set(people.map((l) => l.id)), recommendations: Record<string, number> = {}
    for (const l of people) if (l.recommendation) recommendations[l.recommendation] = (recommendations[l.recommendation] ?? 0) + 1
    return {
      funnel: funnel(campaign), responses: breakdown(campaign), recommendations, follow_ups_due: 0, simulated_records: people.filter((l) => person(l).is_simulated).length,
      attention: db.runs.filter((r) => (!campaign || r.campaign_id === campaign) && ['waiting_clarification', 'waiting_shortlist_approval', 'waiting_message_approval', 'interrupted', 'failed'].includes(r.status))
        .map((r) => ({ id: r.id, campaign_id: r.campaign_id, campaign_name: planOf(r.campaign_id).name, status: r.status })),
      activity: db.drafts.filter((d) => ids.has(d.link_id)).flatMap((d) => { const i = person(linkOf(d.link_id)); return d.events.filter((e) => e.kind !== 'generated').map((e) => ({ ...e, username: i.username, influencer_id: i.id })) })
        .sort((x, y) => y.at.localeCompare(x.at)).slice(0, 12),
    }
  }],
  ['GET', /^\/reports$/, () => Object.entries(REPORTS).map(([id, title]) => ({ id, title }))],
  ['GET', /^\/reports\/(\w+)$/, async (a) => {
    if (!REPORTS[a.id]) refuse('Report not found.', 404)
    const campaign = campaignIn(a), format = a.params.get('format'), [columns, rows] = report(a.id, campaign, Boolean(format))
    if (!format) return { title: REPORTS[a.id], columns, rows: rows.slice(0, 200), total: rows.length }
    audit('report.exported', 'report', a.id)
    const { content } = await agent<{ content: string }>('export', { name: REPORTS[a.id], text: campaign ? planOf(campaign).name : 'All campaigns', columns, rows, format })
    return new FileAnswer(new Blob([Uint8Array.from(atob(content), (c) => c.charCodeAt(0))]), `${a.id}-report${campaign ? `-campaign-${campaign}` : ''}.${format}`)
  }],

  ['GET', /^\/suppressions$/, () => db.suppressed],
  ['POST', /^\/suppressions$/, async ({ json }) => {
    const [h] = (await agent<{ results: { handle: string | null; problem: string | null }[] }>('handles', { names: [json.username] })).results
    if (h.problem) refuse(h.problem, 422)
    suppress(h.handle!, json.reason, 'added by hand')
    audit('suppression.added', 'suppression', h.handle)
  }],
  ['DELETE', /^\/suppressions\/(\d+)$/, ({ id }) => { db.suppressed = db.suppressed.filter((s) => s.id !== Number(id)); audit('suppression.removed', 'suppression', id) }],
  ['GET', /^\/users$/, () => PEOPLE],
  ['POST', /^\/users$/, () => refuse('Accounts cannot be added in the public demo.')],
  ['PATCH', /^\/users\/(\d+)$/, () => refuse('Accounts cannot be changed in the public demo.')],
  ['POST', /^\/retention\/purge$/, ({ json }) => ({ dry_run: json.dry_run, counts: { contacts: 0, reply_texts: 0, uploads: 0 } })],
  ['GET', /^\/audit$/, () => db.audit.slice(0, 50)],
]

const WEIGHTS = { niche: 30, engagement: 25, location: 20, followers: 15, content: 10 }
const tidy = (o: Json | undefined): Json => Object.fromEntries(Object.entries(o ?? {}).filter(([, v]) => v !== null && v !== undefined && v !== '' && !(Array.isArray(v) && !v.length)))
const WRITES_FOR_ADMIN = /^\/(users|retention)|^\/influencers\/\d+$|^\/suppressions\/\d+$/

export async function handle(method: string, address: string, body: { json?: unknown; form?: FormData }): Promise<Response> {
  const [path, query] = address.replace(/^\/api/, '').split('?')
  try {
    if (method !== 'GET' && (db.role === 'viewer' || (db.role !== 'admin' && WRITES_FOR_ADMIN.test(path)))) refuse('Your role does not allow this.', 403)
    for (const [verb, pattern, run] of ROUTES) {
      const match = verb === method && pattern.exec(path)
      if (!match) continue
      const result = await run({ params: new URLSearchParams(query), json: (body.json ?? {}) as Json, form: body.form, id: match[1] })
      if (method !== 'GET') save()
      if (result instanceof FileAnswer) return new Response(result.content, { headers: { 'Content-Disposition': `attachment; filename="${result.name}"` } })
      return method === 'DELETE' ? new Response(null, { status: 204 }) : new Response(JSON.stringify(result ?? {}), { headers: { 'Content-Type': 'application/json' } })
    }
    return refuse('Not available in the public demo.', 404)
  } catch (e) {
    const status = e instanceof DemoError ? e.status : 500
    if (status === 500) console.error(e)
    return new Response(JSON.stringify({ detail: e instanceof DemoError ? e.message : 'Something went wrong in the demo. Reset it and try again.' }), { status, headers: { 'Content-Type': 'application/json' } })
  }
}

export const enter = (role: User['role']) => { db.role = role; save() }
export const role = () => db.role
export { reset }
