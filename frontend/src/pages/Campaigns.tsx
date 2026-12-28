import { Link, useNavigate } from 'react-router-dom'
import { Badge, Button, Card, Empty, Loading, PageHeader, Table } from '../components/ui'
import { useRuns } from '../hooks/runs'
import { useCampaigns, useSession } from '../hooks/session'
import { count, date, RUN } from '../services/format'

export default function Campaigns() {
  const { canEdit, setCampaignId } = useSession()
  const { campaigns, loading } = useCampaigns()
  useRuns(null)
  const go = useNavigate()
  const open = (id: number) => { setCampaignId(id); go('/') }
  return (
    <>
      <PageHeader title="Campaigns" text="Each campaign belongs to one client. People only see the clients they work with." actions={canEdit && <Button kind="primary" onClick={() => go('/campaigns/new')}>New campaign</Button>} />
      <Card flush>
        {loading ? <Loading /> : !campaigns.length ? <Empty title="No campaigns yet" text="Create one from a client brief. You can start the influencer search right after." /> : (
          <Table label="Campaigns" head={['Campaign', 'Client', 'Looking for', 'Influencers', 'Latest run', 'Created', '']}>
            {campaigns.map((c) => (
              <tr key={c.id}>
                <td><button onClick={() => open(c.id)} className="text-left font-medium hover:underline">{c.name}</button></td>
                <td>{c.client_name}</td>
                <td className="text-muted">{[(c.requirements.niche ?? c.filters.niche ?? []).join(', '), c.requirements.city ?? c.requirements.country ?? c.filters.country].filter(Boolean).join(' in ') || 'Not set'}</td>
                <td className="tabular-nums">{count(c.influencers ?? 0)}</td>
                <td>{c.latest_run ? <Link to={`/monitor/${c.latest_run.id}`}><Badge tone={RUN[c.latest_run.status].tone}>{RUN[c.latest_run.status].label}</Badge></Link> : <span className="text-muted">Not started</span>}</td>
                <td className="whitespace-nowrap text-muted">{date(c.created_at)}</td>
                <td><Link to={`/campaigns/${c.id}`} className="font-medium text-pine-600 hover:underline">Settings</Link></td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  )
}
