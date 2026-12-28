/**
 * The run, step by step. Same order, same pauses and same resume behaviour as the LangGraph graph in
 * backend/app/workflows/graph.py: each step saves its result before the next begins, and skips finished people if repeated.
 */
import type { AgentLog } from '../services/types'
import { agent, type BriefResult, type FoundContact, type ReplyResult } from './agents'
import { audit, db, nextId, now, save, type Draft, type Influencer, type Job, type Link } from './store'

const BATCH = 10
const PARALLEL = 4
const FOLLOW_UP_DAYS = 4
const CRM = 'CRM and Reporting Agent'
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

export const person = (l: Link) => db.influencers.find((i) => i.id === l.influencer_id)!
export const planOf = (id: number) => db.campaigns.find((c) => c.id === id)!
export const linksOf = (run: Job, ...stages: string[]) => db.links.filter((l) => l.execution_id === run.id && (!stages.length || stages.includes(l.stage)))
export const isBlocked = (username: string) => db.suppressed.some((s) => s.username === username)
export const chosenDraft = (link: number) => db.drafts.find((d) => d.link_id === link && d.selected)
export const profile = (i: Influencer) => ({ username: i.username, ...i.values })
const active = (run: Job) => run.status === 'running'

export function event(d: Draft, kind: string, detail: string | null = null) { d.events.push({ at: now(), kind, detail }) }

export function suppress(username: string, reason: string, source: string) {
  if (!isBlocked(username)) db.suppressed.unshift({ id: nextId(), username, reason, source, created_at: now() })
}

export function saveContact(found: FoundContact, influencer_id: number, campaign_id: number, source: string) {
  const same = db.contacts.filter((c) => c.type === found.contact_type && c.value.toLowerCase() === found.value.toLowerCase())
  if (same.some((c) => c.influencer_id === influencer_id && c.campaign_id === campaign_id)) return false
  const shared = same.some((c) => c.influencer_id !== influencer_id)
  db.contacts.push({
    id: nextId(), influencer_id, campaign_id, type: found.contact_type, value: found.value, masked: found.masked, provenance: found.provenance, source,
    validation_status: found.validation_status, flags: [...found.flags, ...(shared ? ['Also given by another influencer'] : [])], verified_at: null, created_at: now(),
  })
  return true
}

export function settingsFor(campaign_id: number) {
  const plan = planOf(campaign_id), client = db.clients.find((c) => c.id === plan.client_id)!
  const values = Object.fromEntries(Object.entries(plan.message_settings ?? {}).filter(([, v]) => v !== null && v !== ''))
  return { settings: { brand_name: client.name.replace('(demo)', '').trim(), ...values }, voice: client.brand_voice }
}

export function addDrafts(link: number, drafts: { body: string; engine: string; warnings: string[] }[]) {
  drafts.forEach((d, i) => {
    const draft: Draft = {
      id: nextId(), link_id: link, variant: i + 1, selected: i === 0, body: d.body, engine: d.engine, warnings: d.warnings, status: 'pending_approval', approved_body: null,
      approved_at: null, provider: null, sent_at: null, attempts: 0, error: null, next_follow_up_at: null, events: [],
    }
    event(draft, 'generated', d.engine)
    db.drafts.push(draft)
  })
}

export function markSent(d: Draft, provider: string) {
  Object.assign(d, { status: 'sent', provider, sent_at: now(), error: null, next_follow_up_at: new Date(Date.now() + FOLLOW_UP_DAYS * 864e5).toISOString() })
  db.links.find((l) => l.id === d.link_id)!.stage = 'contacted'
  event(d, provider === 'manual' ? 'sent_manually' : 'sent')
}

/** Agent 6. Sends one approved text at most once, after checking the text and the do-not-contact list again. */
export async function dispatch(d: Draft): Promise<string> {
  const who = person(db.links.find((l) => l.id === d.link_id)!)
  if (d.approved_body !== d.body) return (d.status = 'pending_approval')
  if (isBlocked(who.username)) { event(d, 'blocked', 'On the suppression list'); return (d.status = 'opted_out') }
  d.attempts += 1
  const [r] = (await agent<{ results: { status: string; error?: string; detail?: string; provider?: string }[] }>('send', { items: [{ username: who.username, body: d.body, attempt: d.attempts }] })).results
  if (r.status === 'sent') markSent(d, r.provider!)
  else if (r.status === 'failed') { Object.assign(d, { status: 'failed', error: r.error, provider: r.provider }); event(d, 'failed', r.error) }
  else { d.attempts -= 1; Object.assign(d, { status: 'manual_required', provider: 'manual' }); event(d, 'manual_required', r.detail) }
  return d.status
}

async function step(run: Job, name: string, stage: string, total: number, work: (log: AgentLog) => Promise<string | void> | string | void) {
  const log: AgentLog = {
    id: nextId(), agent: name, stage, status: 'running', records_processed: 0, records_succeeded: 0, records_failed: 0, retry_count: 0, engine: null, message: null, errors: [],
    started_at: now(), duration_ms: null,
  }
  run.logs.push(log)
  Object.assign(run, { stage, agent: name, stage_total: total, stage_processed: 0, updated_at: now() })
  const begun = performance.now()
  try {
    const text = await work(log)
    if (text) log.message = text
    log.status = log.records_failed ? 'partial' : 'succeeded'
  } catch (e) {
    log.status = 'failed'
    log.errors.push({ error: (e as Error).message })
    throw e
  } finally {
    log.duration_ms = Math.max(1, Math.round(performance.now() - begun))
    run.updated_at = now()
    save()
  }
  await wait(450) // long enough to follow on screen; not counted in the step's time
}

const progress = (run: Job, log: AgentLog, ok: number, retries = 0) => {
  log.records_processed += ok; log.records_succeeded += ok; log.retry_count += retries
  run.stage_processed += ok; run.retry_count += retries; run.updated_at = now()
}

async function batches<T>(items: T[], work: (part: T[]) => Promise<void>) {
  const parts = Array.from({ length: Math.ceil(items.length / BATCH) }, (_, i) => items.slice(i * BATCH, (i + 1) * BATCH))
  const worker = async () => { for (let part = parts.shift(); part; part = parts.shift()) await work(part) }
  await Promise.all(Array.from({ length: PARALLEL }, worker))
}

/** A run that was cancelled during the step stays cancelled. */
const pause = (run: Job, status: Job['status'], next: string) => { if (active(run)) Object.assign(run, { status, next, updated_at: now() }) }
const ask = (run: Job, type: string, detail: Record<string, number>) => {
  if (!run.approvals.some((a) => a.type === type)) run.approvals.push({ type, status: 'pending', detail, requested_at: now(), decided_at: null })
}
export const decide = (run: Job, type: string, detail: Record<string, number>) => {
  const a = run.approvals.find((x) => x.type === type)
  if (a) Object.assign(a, { status: 'approved', decided_at: now(), detail })
}

function influencer(username: string, source: string): Influencer {
  let i = db.influencers.find((x) => x.username === username)
  if (!i) {
    i = { id: nextId(), username, profile_url: `https://www.instagram.com/${username}/`, is_simulated: false, source, verification_status: 'unverified', data_retrieved_at: null, values: {}, sources: {}, providers: {}, uploaded: null }
    db.influencers.push(i)
  }
  return i
}

async function readBrief(run: Job) {
  const plan = planOf(run.campaign_id)
  const r = await agent<BriefResult>('brief', { name: plan.name, text: plan.brief, filters: plan.filters })
  plan.requirements = r.requirements
  return r
}

export const order = (a: Link, b: Link) =>
  Number(a.recommendation === 'Outside Requirements') - Number(b.recommendation === 'Outside Requirements') || Number(a.score === null) - Number(b.score === null)
  || (b.score ?? 0) - (a.score ?? 0) || (b.confidence ?? 0) - (a.confidence ?? 0) || a.id - b.id

const uploads = (names?: string[]) => Object.fromEntries(db.influencers.filter((i) => i.uploaded && (!names || names.includes(i.username))).map((i) => [i.username, i.uploaded]))

const STEPS: Record<string, (run: Job) => Promise<void>> = {
  async validate(run) {
    const file = db.uploads.find((u) => u.id === run.upload_id)!
    await step(run, 'Input Validation', 'input_validation', file.rows.length, async (log) => {
      const r = await agent<{ valid: { username: string; data: Record<string, unknown> }[]; invalid: unknown[]; duplicates: unknown[] }>('validate', { columns: file.columns, rows: file.rows, mapping: run.mapping })
      run.names = r.valid.map((v) => v.username)
      for (const v of r.valid) {
        const i = influencer(v.username, 'csv')
        if (Object.keys(v.data).length) i.uploaded = { ...i.uploaded, ...v.data }
      }
      if (!planOf(run.campaign_id).requirements.niche) await readBrief(run)
      log.records_failed = r.invalid.length
      progress(run, log, r.valid.length)
      return `${r.valid.length} valid, ${r.invalid.length} invalid, ${r.duplicates.length} duplicates`
    })
    db.uploads = db.uploads.filter((u) => u !== file)
    run.next = 'dedupe'
  },
  async understand(run) {
    await step(run, 'Campaign Understanding Agent', 'campaign_understanding', 1, async (log) => {
      const r = await readBrief(run)
      log.engine = r.engine
      progress(run, log, 1)
      return r.requirements.missing_required?.length ? `Missing: ${r.requirements.missing_required.join(', ')}` : 'Brief converted to search criteria'
    })
    if (planOf(run.campaign_id).requirements.missing_required?.length) pause(run, 'waiting_clarification', 'understand')
    else run.next = 'discover'
  },
  async discover(run) {
    await step(run, 'Influencer Discovery Agent', 'influencer_discovery', 0, async (log) => {
      const known = db.links.filter((l) => l.campaign_id === run.campaign_id).map((l) => person(l).username)
      const r = await agent<{ found: Record<string, string>; duplicates: number; retries: number; pages: number; notes: string[]; engine: string }>('discover', { requirements: planOf(run.campaign_id).requirements, target: Math.min(run.target, 500), names: known, uploads: uploads() })
      run.names = Object.keys(r.found)
      for (const [name, source] of Object.entries(r.found)) influencer(name, source)
      log.engine = r.engine
      progress(run, log, run.names.length, r.retries)
      return [`${run.names.length} profiles found on ${r.pages} pages`, `${r.duplicates} already known`, ...r.notes].join('; ')
    })
    run.next = 'dedupe'
  },
  async dedupe(run) {
    await step(run, 'Duplicate Detection', 'duplicate_detection', run.names.length, (log) => {
      const wanted = run.names.filter((n) => !isBlocked(n))
      const found = run.workflow_type === 'discovery'
      for (const name of wanted) {
        const i = influencer(name, 'csv')
        if (db.links.some((l) => l.campaign_id === run.campaign_id && l.influencer_id === i.id)) continue
        db.links.push({
          id: nextId(), campaign_id: run.campaign_id, influencer_id: i.id, execution_id: run.id, origin: found ? 'discovery' : 'upload', stage: found ? 'discovered' : 'imported', error: null, score: null,
          confidence: null, scores: {}, recommendation: null, reason: null, missing_fields: [], flags: [], engine: null, rank: null, suggested: false, shortlisted: null, created_at: now(),
        })
      }
      run.total = linksOf(run).length
      progress(run, log, run.names.length)
      return `${run.total} new to this campaign, ${wanted.length - run.total} already in it, ${run.names.length - wanted.length} opted out`
    })
    run.next = run.total ? 'enrich' : 'report'
  },
  async enrich(run) {
    const todo = linksOf(run, 'imported', 'discovered')
    interface Enriched {
      username: string; is_simulated: boolean; values: Influencer['values']; sources?: Record<string, string>; providers?: Record<string, string[]>; verification_status: string; retries: number
      contacts: FoundContact[]; note: string | null
    }
    await step(run, 'Profile Enrichment Agent', 'profile_enrichment', todo.length, (log) => batches(todo, async (part) => {
      const names = part.map((l) => person(l).username)
      const r = await agent<{ people: Enriched[] }>('enrich', { names, uploads: uploads(names) })
      r.people.forEach((p, n) => {
        const link = part[n], i = person(link)
        Object.assign(i, { is_simulated: i.is_simulated || p.is_simulated, verification_status: p.verification_status })
        if (p.note) link.error = p.note
        else {
          Object.assign(i, { values: { ...i.values, ...p.values }, sources: { ...i.sources, ...p.sources }, providers: p.providers, source: Object.keys(p.providers!)[0], data_retrieved_at: now() })
          for (const c of p.contacts) saveContact(c, i.id, run.campaign_id, c.provenance === 'agency_supplied' ? 'Agency upload' : c.source)
        }
        link.stage = 'enriched'
        progress(run, log, 1, p.retries)
      })
      await wait(200)
    }))
    run.next = 'evaluate'
  },
  async evaluate(run) {
    const todo = linksOf(run, 'enriched'), plan = planOf(run.campaign_id)
    interface Scored {
      overall_score: number | null; confidence: number; components: Link['scores']; recommendation: string; reason: string; missing_fields: string[]; flags: string[]; filter_failures: string[]; engine: string
    }
    await step(run, 'Influencer Evaluation Agent', 'influencer_evaluation', todo.length, (log) => batches(todo, async (part) => {
      const r = await agent<{ results: Scored[] }>('evaluate', { items: part.map((l) => profile(person(l))), requirements: plan.requirements, weights: plan.scoring_weights })
      r.results.forEach((e, n) => {
        Object.assign(part[n], {
          score: e.overall_score, confidence: e.confidence, scores: e.components, recommendation: e.recommendation, reason: e.reason, missing_fields: e.missing_fields,
          flags: [...e.flags, ...e.filter_failures.map((f) => `Outside the brief: ${f}`)], engine: e.engine, stage: 'evaluated',
        })
        log.engine = e.engine
        progress(run, log, 1)
      })
      await wait(200)
    }))
    run.next = 'rank'
  },
  async rank(run) {
    const people = linksOf(run, 'evaluated').sort(order), found = run.workflow_type === 'discovery'
    let good = 0
    await step(run, 'Ranking and Shortlist', 'ranking', people.length, (log) => {
      people.forEach((l, n) => {
        l.rank = n + 1
        if (found) {
          l.suggested = ['Highly Recommended', 'Recommended'].includes(l.recommendation ?? '') && good < run.shortlist_size
          good += Number(l.suggested)
        } else Object.assign(l, { suggested: true, shortlisted: true, stage: 'shortlisted' })
      })
      progress(run, log, people.length)
      return found ? `${good} of ${people.length} proposed for the shortlist` : `${people.length} ranked`
    })
    if (!people.length) run.next = 'report'
    else if (found) { ask(run, 'shortlist', { proposed: good, candidates: people.length }); pause(run, 'waiting_shortlist_approval', 'write') }
    else run.next = 'write'
  },
  async write(run) {
    const todo = linksOf(run, 'shortlisted'), plan = planOf(run.campaign_id)
    await step(run, 'Outreach Message Agent', 'message_generation', todo.length, (log) => batches(todo, async (part) => {
      const r = await agent<{ results: { body: string; engine: string; warnings: string[] }[][] }>('messages', { items: part.map((l) => profile(person(l))), requirements: plan.requirements, ...settingsFor(run.campaign_id) })
      r.results.forEach((drafts, n) => {
        if (!chosenDraft(part[n].id)) addDrafts(part[n].id, drafts)
        part[n].stage = 'message_ready'
        log.engine = drafts[0]?.engine ?? null
        progress(run, log, 1)
      })
      await wait(200)
    }))
    ask(run, 'messages', { messages: linksOf(run, 'message_ready').length })
    pause(run, 'waiting_message_approval', 'outreach')
  },
  async outreach(run) {
    const mine = new Set(linksOf(run).map((l) => l.id))
    const todo = db.drafts.filter((d) => mine.has(d.link_id) && d.selected && d.status === 'approved')
    await step(run, 'Outreach Execution Agent', 'outreach_execution', todo.length, async (log) => {
      const tally: Record<string, number> = {}
      for (const d of todo) {
        if (!active(run)) break
        const status = await dispatch(d)
        tally[status] = (tally[status] ?? 0) + 1
        if (status === 'failed') { log.records_processed++; log.records_failed++; run.stage_processed++; log.errors.push({ error: 'Sending failed; see the message' }) } else progress(run, log, 1)
      }
      return Object.entries(tally).map(([k, n]) => `${n} ${k.replaceAll('_', ' ')}`).join(', ') || 'Nothing was approved'
    })
    pause(run, 'waiting_responses', 'classify')
  },
  async classify(run) {
    const mine = new Set(linksOf(run).map((l) => l.id))
    const todo = db.answers.filter((a) => mine.has(a.link_id) && !a.processed)
    if (!todo.length) { pause(run, 'waiting_responses', 'classify'); return }
    await step(run, 'Response Analysis Agent', 'response_classification', todo.length, async (log) => {
      await analyse(todo)
      log.engine = todo[0].engine
      progress(run, log, todo.length)
      return `${todo.length} replies classified`
    })
    const shared = todo.filter((a) => a.contacts.length)
    await step(run, 'Contact Verification Agent', 'contact_validation', shared.length, (log) => {
      const n = shared.reduce((sum, a) => sum + storeContacts(a), 0)
      progress(run, log, shared.length)
      return `${n} contact details stored`
    })
    await step(run, CRM, 'crm_update', todo.length, (log) => {
      todo.forEach(applyOutcome)
      progress(run, log, todo.length)
      return `${todo.length} influencer records updated`
    })
    pause(run, 'waiting_responses', 'classify')
  },
  async report(run) {
    await step(run, CRM, 'final_report', 1, (log) => {
      progress(run, log, 1)
      const mine = linksOf(run), ids = new Set(mine.map((l) => l.id))
      const sent = db.drafts.filter((d) => ids.has(d.link_id) && d.sent_at).length
      return `${mine.filter((l) => l.score !== null).length} analysed, ${sent} contacted, ${new Set(db.answers.filter((a) => ids.has(a.link_id)).map((a) => a.link_id)).size} replied`
    })
    if (active(run)) Object.assign(run, { status: 'completed', finished_at: now(), next: 'end' })
  },
}

export async function analyse(answers: typeof db.answers) {
  const items = answers.map((a) => ({ text: a.body, country: person(db.links.find((l) => l.id === a.link_id)!).values.country ?? null }))
  const r = await agent<{ results: ReplyResult[] }>('replies', { items })
  r.results.forEach((x, n) => Object.assign(answers[n], x))
}
export function storeContacts(a: (typeof db.answers)[number]) {
  const l = db.links.find((x) => x.id === a.link_id)!
  return a.contacts.filter((c) => saveContact(c, l.influencer_id, l.campaign_id, `Reply via ${a.source}`)).length
}
export function applyOutcome(a: (typeof db.answers)[number]) {
  const l = db.links.find((x) => x.id === a.link_id)!, d = db.drafts.find((x) => x.link_id === l.id && x.sent_at), out = a.category === 'Opted Out'
  l.stage = 'responded'
  if (d) {
    d.status = out ? 'opted_out' : 'replied'
    if (out || a.category === 'Not Interested') d.next_follow_up_at = null
    event(d, out ? 'opted_out' : 'reply_received', a.category)
  }
  if (out) suppress(person(l).username, 'Asked not to be contacted', `reply:${a.id}`)
  a.processed = true
}

/** Runs until the next pause. Several calls for one run cannot overlap. */
const working = new Set<string>()
export async function advance(run: Job) {
  if (working.has(run.id)) return
  working.add(run.id)
  Object.assign(run, { status: 'running', error: null })
  save()
  try {
    while (active(run)) await STEPS[run.next](run)
  } catch (e) {
    if (active(run)) Object.assign(run, { status: 'failed', error: (e as Error).message })
  } finally {
    working.delete(run.id)
    run.updated_at = now()
    save()
  }
}

export function launch(campaign_id: number, type: Job['workflow_type'], options: Partial<Job>): Job {
  const run: Job = {
    id: crypto.randomUUID(), campaign_id, workflow_type: type, status: 'queued', next: type === 'discovery' ? 'understand' : 'validate', stage: null, agent: null, total: 0, stage_total: 0,
    stage_processed: 0, retry_count: 0, error: null, started_at: now(), finished_at: null, updated_at: now(), target: 200, shortlist_size: 25, filename: null, upload_id: null, mapping: {}, names: [], logs: [], approvals: [], ...options,
  }
  db.runs.unshift(run)
  audit('workflow.started', 'campaign', campaign_id)
  void advance(run)
  return run
}
