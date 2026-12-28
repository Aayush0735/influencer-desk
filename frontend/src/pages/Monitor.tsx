import { Link } from 'react-router-dom'
import { Badge, Bar, Card, Empty, Loading, PageHeader, Problem, Table } from '../components/ui'
import { isBusy, useRuns } from '../hooks/runs'
import { useCampaigns } from '../hooks/session'
import { dateTime, duration, RUN, stage } from '../services/format'

export default function Monitor() {
  const { scope } = useCampaigns()
  const { data, error, refetch } = useRuns(scope)
  return (
    <>
      <PageHeader title="Agent runs" text="Every workflow run, live. A run that waits for you is saved and can be continued at any time, even after a restart." />
      <Card flush>
        {error ? <Problem error={error} retry={refetch} /> : !data ? <Loading /> : !data.length ? <Empty title="No runs yet" text="Start an influencer search or process an uploaded list." /> : (
          <Table label="Workflow runs" head={['Run', 'Status', 'Current stage', 'Records', 'Retries', 'Time']}>
            {data.map((r) => (
              <tr key={r.id}>
                <td><Link to={`/monitor/${r.id}`} className="font-medium hover:underline">{r.campaign_name}</Link><p className="text-[13px] text-muted">{r.is_retry ? 'Retry of failed records' : r.workflow_type === 'discovery' ? 'Influencer discovery' : `Uploaded list${r.filename ? `: ${r.filename}` : ''}`}</p></td>
                <td><Badge tone={RUN[r.status].tone}>{RUN[r.status].label}</Badge>{r.error && <p className="mt-1 max-w-72 text-[13px] text-[#a5301c]">{r.error}</p>}</td>
                <td className="min-w-44">{isBusy(r) ? <><p>{stage(r.current_stage)}</p>{r.stage_total > 0 && <div className="mt-1.5"><Bar value={r.stage_processed} max={r.stage_total} label="Progress" /></div>}</> : stage(r.current_stage)}</td>
                <td className="tabular-nums">{r.total_records}</td><td className="tabular-nums">{r.retry_count}</td><td className="whitespace-nowrap tabular-nums">{duration(r.elapsed_seconds)}<p className="text-[13px] text-muted">{dateTime(r.started_at)}</p></td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  )
}
