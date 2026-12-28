import { ArrowRight, RotateCcw } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAction } from '../hooks/action'
import { isBusy, useRuns } from '../hooks/runs'
import { useSession } from '../hooks/session'
import { api } from '../services/api'
import { RUN, stage } from '../services/format'
import type { Run } from '../services/types'
import { Badge, Bar, Button } from './ui'

const NEXT: Partial<Record<Run['status'], { text: string; to: string; label: string }>> = {
  waiting_clarification: { text: 'The brief is missing details. Answer the questions to start the search.', to: 'run', label: 'Answer questions' },
  waiting_shortlist_approval: { text: 'Influencers are ranked. Choose who to contact.', to: '/discovery', label: 'Review shortlist' },
  waiting_message_approval: { text: 'Drafts are ready. Nothing is sent until you approve it.', to: '/outreach', label: 'Review messages' },
  waiting_responses: { text: 'Outreach is under way. Import replies as they come in.', to: '/responses', label: 'Go to replies' },
}

/** Shows where the campaign's latest run stands and what the user should do next. */
export default function RunBanner({ campaignId, here }: { campaignId: number | null; here?: string }) {
  const { canEdit } = useSession()
  const { data } = useRuns(campaignId)
  const resume = useAction((id: string) => api.post(`/executions/${id}/resume`), { done: 'Run resumed from its last checkpoint' })
  const run = campaignId ? data?.find((r) => !['completed', 'cancelled'].includes(r.status)) : undefined
  if (!run) return null
  const next = NEXT[run.status]
  const target = next?.to === 'run' ? `/monitor/${run.id}` : next?.to
  const stopped = run.status === 'failed' || run.status === 'interrupted'
  return (
    <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-line bg-surface px-4 py-3">
      <Badge tone={RUN[run.status].tone}>{RUN[run.status].label}</Badge>
      {isBusy(run) ? (
        <div className="min-w-56 flex-1">
          <div className="mb-1.5 flex justify-between gap-3"><span>{stage(run.current_stage)}</span>{run.stage_total > 0 && <span className="text-muted tabular-nums">{run.stage_processed} of {run.stage_total}</span>}</div>
          <Bar value={run.stage_processed} max={run.stage_total} label={stage(run.current_stage)} />
        </div>
      ) : <p className="min-w-56 flex-1">{stopped ? 'The run stopped. Finished work is saved, and resuming continues from the last checkpoint.' : next?.text}</p>}
      <Link to={`/monitor/${run.id}`} className="text-muted underline-offset-2 hover:underline">Run details</Link>
      {stopped && canEdit && <Button small kind="primary" busy={resume.isPending} onClick={() => resume.mutate(run.id)}><RotateCcw />Resume</Button>}
      {target && target !== here && <Link to={target} className="inline-flex h-8 items-center gap-1.5 rounded-md bg-pine-600 px-2.5 text-[13px] font-medium text-white hover:bg-pine-700">{next!.label}<ArrowRight className="size-4" /></Link>}
    </div>
  )
}
