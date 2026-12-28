import { useQuery } from '@tanstack/react-query'
import { Ban, RefreshCw, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Badge, Bar, Button, Card, Chips, Empty, Field, Input, Loading, PageHeader, Problem, Select, Status, Table } from '../components/ui'
import { useAction } from '../hooks/action'
import { isBusy, useRun } from '../hooks/runs'
import { useSession } from '../hooks/session'
import { api } from '../services/api'
import { dateTime, duration, engine, plural, RUN, stage, words } from '../services/format'
import type { Filters, Options, RunDetail } from '../services/types'

export default function RunDetails() {
  const { id } = useParams()
  const { canEdit, setCampaignId } = useSession()
  const go = useNavigate()
  const { data: r, error } = useRun(id ?? null)
  const act = useAction((path: string) => api.post<{ execution_id?: string }>(`/executions/${id}/${path}`), {
    done: (_, path) => ({ resume: 'Run resumed', cancel: 'Run cancelled', 'retry-failed': 'Retry started' })[path], after: (x) => { if (x.execution_id) go(`/monitor/${x.execution_id}`) } })
  if (error) return <Problem error={error} />
  if (!r) return <Loading />
  const finished = ['completed', 'cancelled'].includes(r.status)
  const next = ({ waiting_shortlist_approval: ['/discovery', 'Review shortlist'], waiting_message_approval: ['/outreach', 'Review messages'], waiting_responses: ['/responses', 'Go to replies'] } as Record<string, [string, string]>)[r.status]
  return (
    <>
      <PageHeader title={r.campaign_name} text={r.workflow_type === 'discovery' ? 'Influencer discovery run' : r.is_retry ? 'Retry of failed records' : 'Uploaded list run'}
        actions={canEdit && <>
          {next && <Button kind="primary" onClick={() => { setCampaignId(r.campaign_id); go(next[0]) }}>{next[1]}</Button>}
          {['failed', 'interrupted'].includes(r.status) && <Button kind="primary" busy={act.isPending} onClick={() => act.mutate('resume')}><RotateCcw />Resume</Button>}
          {r.failed_records > 0 && !isBusy(r) && <Button busy={act.isPending} onClick={() => act.mutate('retry-failed')}><RefreshCw />Retry {plural(r.failed_records, 'failed record')}</Button>}
          {!finished && <Button kind="danger" busy={act.isPending} onClick={() => act.mutate('cancel')}><Ban />Cancel run</Button>}
        </>} />
      <Card className="mb-5">
        <div className="flex flex-wrap items-start gap-x-10 gap-y-4">
          <div><p className="mb-1 text-muted">Status</p><Badge tone={RUN[r.status].tone}>{RUN[r.status].label}</Badge></div>
          <div className="min-w-56"><p className="text-muted">Current stage</p><p className="font-medium">{stage(r.current_stage)}</p>{r.current_agent && <p className="text-[13px] text-muted">{r.current_agent}</p>}</div>
          {([['Records', r.total_records], ['Analysed', r.funnel.analysed], ['Contacted', r.funnel.messages_sent], ['Replied', r.funnel.responses], ['Failed', r.failed_records], ['Retries', r.retry_count]] as const).map(([k, v]) => <div key={k}><p className="text-muted">{k}</p><p className="text-lg leading-snug font-semibold">{v}</p></div>)}
          <div><p className="text-muted">Time</p><p className="text-lg leading-snug font-semibold">{duration(r.elapsed_seconds)}</p></div>
        </div>
        {isBusy(r) && r.stage_total > 0 && <div className="mt-4"><p className="mb-1.5 text-muted tabular-nums">{r.stage_processed} of {r.stage_total}</p><Bar value={r.stage_processed} max={r.stage_total} label="Stage progress" /></div>}
        {r.error && <p className="mt-4 text-[#a5301c]">{r.error}</p>}
      </Card>
      {r.status === 'waiting_clarification' && canEdit && <Clarify run={r} />}
      <Card title="Agent history" flush>
        {!r.logs.length ? <Empty title="No steps yet" /> : (
          <Table label="Agent history" head={['Step', 'Agent', 'Result', 'Done', 'Failed', 'Retries', 'Time', 'Notes']}>
            {r.logs.map((l) => (
              <tr key={l.id}>
                <td className="font-medium">{stage(l.stage)}<p className="text-[13px] font-normal text-muted">{dateTime(l.started_at)}</p></td>
                <td>{l.agent}{l.engine && <p className="text-[13px] text-muted">{engine(l.engine)}</p>}</td><td><Status value={l.status} /></td>
                <td className="tabular-nums">{l.records_succeeded}</td><td className="tabular-nums">{l.records_failed}</td><td className="tabular-nums">{l.retry_count}</td>
                <td className="whitespace-nowrap tabular-nums">{l.duration_ms === null ? '' : l.duration_ms < 1000 ? `${l.duration_ms} ms` : `${(l.duration_ms / 1000).toFixed(1)} s`}</td>
                <td className="max-w-96">{l.message}{l.errors.length > 0 && <details className="mt-1"><summary className="text-[#a5301c]">{plural(l.errors.length, 'error')}</summary><ul className="mt-1 grid gap-1 text-[13px]">{l.errors.map((e, i) => <li key={i}>{e.username ? `@${e.username}: ` : ''}{e.error}</li>)}</ul></details>}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {r.approvals.length > 0 && <Card title="Approvals" className="mt-5" flush><Table label="Approvals" head={['Approval', 'Status', 'Asked', 'Decided']}>{r.approvals.map((a) => <tr key={a.type}><td className="font-medium">{words(a.type)}</td><td><Status value={a.status === 'pending' ? 'pending_approval' : a.status} /></td><td>{dateTime(a.requested_at)}</td><td>{dateTime(a.decided_at) || 'Waiting'}</td></tr>)}</Table></Card>}
      <p className="mt-4"><Link to="/monitor" className="font-medium text-pine-600 hover:underline">All runs</Link></p>
    </>
  )
}

function Clarify({ run }: { run: RunDetail }) {
  const [answers, setAnswers] = useState<Filters>({})
  const options = useQuery({ queryKey: ['options'], queryFn: () => api.get<Options>('/options'), staleTime: Infinity }).data
  const send = useAction(() => api.post(`/executions/${run.id}/clarify`, answers), { done: 'Thanks. The search continues.' })
  const missing = run.requirements.missing_required ?? []
  const done = missing.every((m) => { const v = answers[m as keyof Filters]; return Array.isArray(v) ? v.length : v })
  if (!options) return null
  return (
    <Card title="The brief needs a few answers" className="mb-5">
      <div className="grid gap-5">
        {missing.includes('niche') && <Chips label="Which type of creator should we look for?" options={options.niches} value={answers.niche ?? []} onChange={(niche) => setAnswers({ ...answers, niche })} />}
        <div className="grid items-end gap-4 sm:grid-cols-3">
          {missing.includes('country') && <Field label="Which country should they be based in?"><Select value={answers.country ?? ''} onChange={(e) => setAnswers({ ...answers, country: e.target.value || null })}><option value="">Choose a country</option>{options.countries.map((c) => <option key={c}>{c}</option>)}</Select></Field>}
          <Field label="Minimum followers (optional)"><Input type="number" min={0} onChange={(e) => setAnswers({ ...answers, min_followers: e.target.value ? Number(e.target.value) : null })} /></Field>
          <Field label="Maximum followers (optional)"><Input type="number" min={0} onChange={(e) => setAnswers({ ...answers, max_followers: e.target.value ? Number(e.target.value) : null })} /></Field>
        </div>
        <div><Button kind="primary" disabled={!done} busy={send.isPending} onClick={() => send.mutate(undefined)}>Continue the search</Button></div>
      </div>
    </Card>
  )
}
