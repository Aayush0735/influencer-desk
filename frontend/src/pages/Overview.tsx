import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import RunBanner from '../components/RunBanner'
import { Badge, BarList, Card, Empty, Loading, PageHeader, Problem } from '../components/ui'
import { useRuns } from '../hooks/runs'
import { useCampaigns, useSession } from '../hooks/session'
import { api } from '../services/api'
import { count, dateTime, plural, RUN, words } from '../services/format'
import type { Dashboard } from '../services/types'

function Figure({ label, value, note }: { label: string; value: string; note?: string }) {
  return <div className="bg-surface px-4 py-3.5"><p className="text-muted">{label}</p><p className="mt-0.5 text-2xl font-semibold">{value}</p>{note && <p className="text-[13px] text-muted">{note}</p>}</div>
}

export default function Overview() {
  const { canEdit } = useSession()
  const { scope, current, campaigns, loading } = useCampaigns()
  useRuns(scope)
  const { data, error, refetch } = useQuery({ queryKey: ['dashboard', scope], queryFn: () => api.get<Dashboard>('/dashboard', { campaign_id: scope }), refetchInterval: 15_000 })
  if (error) return <Problem error={error} retry={refetch} />
  if (!data || loading) return <Loading />
  const f = data.funnel
  const steps = [
    { label: scope ? 'In the campaign' : 'In campaigns', value: f.in_campaigns }, { label: 'Analysed', value: f.analysed, note: 'Had enough data for a score' }, { label: 'Shortlisted', value: f.shortlisted },
    { label: 'Message approved', value: f.messages_approved }, { label: 'Contacted', value: f.messages_sent }, { label: 'Replied', value: f.responses }, { label: 'Positive reply', value: f.positive_responses },
  ]
  const replies = Object.entries(data.responses).map(([label, value]) => ({ label, value })).filter((r) => r.value).sort((a, b) => b.value - a.value)
  const scores = Object.entries(data.recommendations).map(([label, value]) => ({ label, value })).sort((a, b) => b.value - a.value)
  const button = 'inline-flex h-9 items-center rounded-md px-3.5 font-medium'
  return (
    <>
      <PageHeader title={current ? current.name : 'Overview'} text={current ? `Campaign for ${current.client_name}` : `Totals across ${plural(campaigns.length, 'campaign')}`}
        actions={canEdit && <><Link to="/upload" className={`${button} border border-line bg-surface hover:bg-paper`}>Upload a list</Link><Link to="/campaigns/new" className={`${button} bg-pine-600 text-white hover:bg-pine-700`}>New campaign</Link></>} />
      <RunBanner campaignId={scope} />
      {data.simulated_records > 0 && <p className="mb-5 rounded-lg border border-dashed border-muted/40 px-4 py-2.5 text-muted">These figures include {plural(data.simulated_records, 'simulated record')} from the demo dataset.</p>}
      <div className="mb-5 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-5">
        <Figure label={scope ? 'Influencers in campaign' : 'Influencers in database'} value={count(f.total_influencers)} />
        <Figure label="Discovered" value={count(f.discovered)} note={`${count(f.uploaded)} uploaded`} />
        <Figure label="Analysed" value={count(f.analysed)} />
        <Figure label="Shortlisted" value={count(f.shortlisted)} />
        <Figure label="Messages approved" value={count(f.messages_approved)} />
        <Figure label="Messages sent" value={count(f.messages_sent)} note={f.manual_required ? `${f.manual_required} to send by hand` : undefined} />
        <Figure label="Replies received" value={count(f.responses)} note={`${count(f.pending_responses)} still waiting`} />
        <Figure label="Reply rate" value={f.response_rate === null ? 'None yet' : `${f.response_rate}%`} note="Replied out of contacted" />
        <Figure label="Phone numbers shared" value={count(f.phones_collected)} note="Valid format, given by creators" />
        <Figure label="Emails shared" value={count(f.emails_collected)} note="Valid format, given by creators" />
      </div>
      {f.in_campaigns === 0 ? (
        <Card><Empty title="No influencers yet" text="Describe a campaign to find influencers, or upload a list of Instagram handles you already have." /></Card>
      ) : (
        <div className="grid gap-5 xl:grid-cols-2">
          <Card title="From list to reply"><BarList title="Outreach funnel" rows={steps} share={f.in_campaigns} /></Card>
          <Card title="What people replied">{replies.length ? <BarList title="Replies by category" rows={replies} share={f.messages_sent} /> : <Empty title="No outreach yet" text="Replies appear here once messages have been sent." />}</Card>
          <Card title="Recommendations">{scores.length ? <BarList title="Influencers by recommendation" rows={scores} share={f.in_campaigns} /> : <Empty title="Nobody scored yet" />}</Card>
          <Card title="Recent activity" flush>
            {data.activity.length ? <ul>{data.activity.map((a, i) => (
              <li key={i} className="flex gap-3 border-t border-line px-4 py-2 first:border-0"><span className="w-24 shrink-0 text-muted tabular-nums">{dateTime(a.at)}</span>
                <span className="min-w-0"><Link to={`/influencers/${a.influencer_id}`} className="font-medium hover:underline">@{a.username}</Link> <span className="text-muted">{words(a.kind).toLowerCase()}{a.detail ? `: ${a.detail}` : ''}</span></span></li>
            ))}</ul> : <Empty title="No activity yet" />}
          </Card>
        </div>
      )}
      {!scope && data.attention.length > 0 && (
        <Card title="Waiting for you" className="mt-5" flush><ul>{data.attention.map((a) => (
          <li key={a.id} className="flex items-center gap-3 border-t border-line px-4 py-2.5 first:border-0"><Badge tone={RUN[a.status].tone}>{RUN[a.status].label}</Badge><Link to={`/monitor/${a.id}`} className="font-medium hover:underline">{a.campaign_name}</Link></li>
        ))}</ul></Card>
      )}
    </>
  )
}
