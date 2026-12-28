import { useQueryClient } from '@tanstack/react-query'
import { Check, FileUp, RotateCcw, Search } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Button, cx } from '../components/ui'
import { useAction } from '../hooks/action'
import { isBusy, useRuns } from '../hooks/runs'
import { useCampaigns, useSession } from '../hooks/session'
import { api } from '../services/api'
import type { Campaign, Run } from '../services/types'
import { start } from './agents'
import { reset } from './server'

const STEPS = ['Brief or list', 'Find and score', 'Approve messages', 'Handle replies', 'Report']
const STAGE_STEP: Record<string, number> = {
  input_validation: 0, campaign_understanding: 0, influencer_discovery: 1, duplicate_detection: 1, profile_enrichment: 1, influencer_evaluation: 1, ranking: 1, message_generation: 2, outreach_execution: 2,
  response_classification: 3, contact_validation: 3, crm_update: 3, final_report: 4,
}
interface Hint { step: number; text: string; to?: string; label?: string }
function hint(run: Run): Hint {
  switch (run.status) {
    case 'waiting_clarification': return { step: 0, text: 'The agent will not guess. Tell it what the brief left out.', to: `/monitor/${run.id}`, label: 'Answer questions' }
    case 'waiting_shortlist_approval': return { step: 1, text: 'The best matches are ticked. Change the selection if you like, then click “Approve and write messages”.', to: '/discovery', label: 'Review the shortlist' }
    case 'waiting_message_approval': return { step: 2, text: 'Read a draft, edit or reject one, then click “Approve all” and “Send”.', to: '/outreach', label: 'Review messages' }
    case 'waiting_responses': return { step: 3, text: 'Click “Load sample replies” and watch them get sorted. Then click “Close run and report”.', to: '/responses', label: 'Go to replies' }
    case 'completed': return { step: 4, text: 'The run is finished. Download a report, or look at what each agent did.', to: '/reports', label: 'See reports' }
    case 'interrupted': case 'failed': return { step: STAGE_STEP[run.current_stage ?? ''] ?? 1, text: 'The run stopped partway. Resume it, and it continues from its last saved step.', to: `/monitor/${run.id}`, label: 'Open the run' }
    case 'cancelled': return { step: 0, text: 'This run was cancelled. Start another one.' }
    default: return { step: STAGE_STEP[run.current_stage ?? ''] ?? 0, text: 'The agents are working. This takes a few seconds.' }
  }
}

export default function DemoGuide() {
  const { canEdit, setCampaignId, campaignId } = useSession()
  const { campaigns, scope } = useCampaigns()
  const runs = useRuns(null).data ?? []
  const client = useQueryClient()
  const go = useNavigate()
  const { pathname } = useLocation()

  const create = async (name: string, brief: string) => {
    let title = name
    for (let n = 2; campaigns.some((c) => c.name === title); n++) title = `${name} ${n}`
    return api.post<Campaign>('/campaigns', { client_id: 1, name: title, brief })
  }
  const fromBrief = useAction(async () => {
    const sample = (await start()).briefs[0], c = await create(sample.title, sample.brief)
    await api.post(`/campaigns/${c.id}/discover`, { target: 200, shortlist_size: 25 })
    return c
  }, { after: (c) => { setCampaignId(c.id); go('/discovery') } })
  const fromList = useAction(async () => {
    const sample = (await start()).briefs[0], c = await create('Agency list', sample.brief)
    const file = await api.upload<{ id: number; mapping: Record<string, string | null> }>('/uploads', await api.file('/samples/influencers.csv', 'sample_influencers.csv'))
    await api.post(`/campaigns/${c.id}/process-upload`, { upload_id: file.id, mapping: file.mapping })
    return c
  }, { after: (c) => { setCampaignId(c.id); go('/outreach') } })
  const restart = useAction(async () => reset(), { done: 'Demo reset', after: () => { setCampaignId(null); client.clear(); go('/') } })

  const run = runs.find((r) => (scope ? r.campaign_id === scope : true))
  const now = run ? hint(run) : null
  const starting = fromBrief.isPending || fromList.isPending
  const open = () => { if (!campaignId && run) setCampaignId(run.campaign_id); go(now!.to!) }
  return (
    <section aria-label="Demo guide" className="border-b border-line bg-pine-50 px-4 py-3 lg:px-7">
      <div className="mx-auto flex max-w-[1304px] flex-wrap items-center gap-x-6 gap-y-3">
        <div className="min-w-60 flex-1">
          {now ? (
            <ol className="mb-1.5 flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
              {STEPS.map((s, i) => {
                const done = i < now.step || run!.status === 'completed'
                return <li key={s} aria-current={i === now.step ? 'step' : undefined} className={cx('flex items-center gap-1.5', i === now.step ? 'font-semibold text-pine-700' : done ? 'text-pine-600' : 'text-muted')}>
                  <span className={cx('grid size-4 place-items-center rounded-full text-[10px]', done ? 'bg-pine-600 text-white' : i === now.step ? 'bg-gold text-ink' : 'border border-muted/50')}>{done ? <Check className="size-2.5" strokeWidth={4} /> : i + 1}</span>{s}</li>
              })}
            </ol>
          ) : <p className="font-semibold">Live demo with 60 fictional influencers</p>}
          <p>{now ? now.text : canEdit ? 'Pick a way to start. Nothing is sent to anyone, and your progress stays in this browser.' : 'Viewers cannot start a run. Sign out and enter as a manager.'}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {now?.to && now.to !== pathname && !isBusy(run) && <Button kind="primary" onClick={open}>{now.label}</Button>}
          {canEdit && (!run || run.status === 'completed' || run.status === 'cancelled') && <>
            <Button kind={run ? undefined : 'primary'} disabled={starting} busy={fromBrief.isPending} onClick={() => fromBrief.mutate(undefined)}><Search />Start from a brief</Button>
            <Button disabled={starting} busy={fromList.isPending} onClick={() => fromList.mutate(undefined)}><FileUp />Start from a list</Button></>}
          {campaigns.length > 0 && canEdit && <Button kind="quiet" onClick={() => restart.mutate(undefined)}><RotateCcw />Reset</Button>}
          <a href="/" className="px-2 font-medium text-pine-600 hover:underline">Architecture</a>
        </div>
      </div>
    </section>
  )
}
