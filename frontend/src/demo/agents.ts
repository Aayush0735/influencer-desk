/** Calls the real agent code, which runs as a stateless service. See backend/app/demo.py. */
import type { Options, Requirements } from '../services/types'

export class DemoError extends Error {
  constructor(message: string, readonly status = 409) { super(message) }
}

const ADDRESS = '/api/index'

async function read<T>(call: () => Promise<Response>): Promise<T> {
  for (let attempt = 1; ; attempt++) {
    let response: Response | null = null
    try { response = await call() } catch { /* offline, or the service is still starting */ }
    if (response?.ok) return (await response.json()) as T
    if (response && response.status < 500) {
      const detail = ((await response.json().catch(() => null)) as { detail?: unknown } | null)?.detail
      throw new DemoError(typeof detail === 'string' ? detail : 'The request is not valid.', response.status)
    }
    if (attempt === 4) throw new DemoError('The agent service cannot be reached. Check your connection and try again.', 503)
    await new Promise((r) => setTimeout(r, 400 * 2 ** attempt))
  }
}

export const agent = <T>(action: string, body: Record<string, unknown> = {}) =>
  read<T>(() => fetch(ADDRESS, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ do: action, ...body }) }))

export interface Start {
  options: Options; briefs: { title: string; brief: string }[]; influencers_csv: string; replies_csv: string; integrations: unknown
}
let loaded: Promise<Start> | null = null
/** Fixed lists and sample files. Fetched once, which also wakes the service up before the first click. */
export function start(): Promise<Start> {
  loaded ??= read<Start>(() => fetch(ADDRESS)).catch((e: unknown) => { loaded = null; throw e })
  return loaded
}

export interface BriefResult { requirements: Requirements; engine: string; note: string | null }
export interface FoundContact { contact_type: 'phone' | 'email'; value: string; masked: string; validation_status: string; flags: string[]; provenance: string; source: string }
export interface ReplyResult { category: string; summary: string; engine: string; requires_human_review: boolean; contacts: FoundContact[] }
