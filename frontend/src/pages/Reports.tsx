import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useState } from 'react'
import { Button, Card, cx, Empty, Loading, PageHeader, Problem, Table } from '../components/ui'
import { useAction } from '../hooks/action'
import { useCampaigns, useSession } from '../hooks/session'
import { api } from '../services/api'
import { plural } from '../services/format'

const ABOUT: Record<string, string> = {
  influencers: 'Everyone in the campaign with scores, reasons and missing data', discovery: 'Who was found, where, and who made the shortlist', outreach: 'Each message with its approval, channel and result',
  contacts: 'Phone numbers and emails with their origin and format check', responses: 'Every reply with its category and summary', conversion: 'From list to reply, per campaign',
}
export default function Reports() {
  const { scope, current } = useCampaigns()
  const { user } = useSession()
  const [kind, setKind] = useState('conversion')
  const kinds = useQuery({ queryKey: ['report-kinds'], queryFn: () => api.get<{ id: string; title: string }[]>('/reports'), staleTime: Infinity })
  const report = useQuery({ queryKey: ['report', kind, scope], queryFn: () => api.get<{ title: string; columns: string[]; rows: (string | number)[][]; total: number }>(`/reports/${kind}`, { campaign_id: scope }) })
  const save = useAction((format: 'csv' | 'xlsx') => api.download(`/reports/${kind}`, { campaign_id: scope, format }), { done: (name) => `Downloaded ${name}` })
  return (
    <>
      <PageHeader title="Reports" text={`Built from live records for ${current ? current.name : 'all your campaigns'}. Change the campaign in the top bar.`}
        actions={<><Button busy={save.isPending && save.variables === 'csv'} onClick={() => save.mutate('csv')}><Download />CSV</Button><Button kind="primary" busy={save.isPending && save.variables === 'xlsx'} onClick={() => save.mutate('xlsx')}><Download />Excel</Button></>} />
      <div className="grid items-start gap-5 xl:grid-cols-[15rem_minmax(0,1fr)]">
        <nav aria-label="Report type" className="grid content-start gap-1 sm:grid-cols-3 xl:grid-cols-1">{kinds.data?.map((k) => (
          <button key={k.id} aria-current={kind === k.id} onClick={() => setKind(k.id)} className={cx('rounded-md px-3 py-2 text-left', kind === k.id ? 'bg-pine-100' : 'hover:bg-ink/5')}><span className="block font-medium">{k.title}</span><span className="block text-[13px] text-muted">{ABOUT[k.id]}</span></button>
        ))}</nav>
        <Card title={report.data ? `${report.data.title}, ${plural(report.data.total, 'row')}` : 'Report'} flush>
          {report.error ? <Problem error={report.error} retry={report.refetch} /> : !report.data ? <Loading /> : !report.data.rows.length ? <Empty title="Nothing to report yet" /> : <>
            <Table label={report.data.title} head={report.data.columns}>{report.data.rows.slice(0, 50).map((row, i) => <tr key={i}>{row.map((v, j) => <td key={j} className={typeof v === 'number' ? 'tabular-nums' : ''}><div className="line-clamp-2 max-w-72 min-w-max text-wrap" title={String(v)}>{v}</div></td>)}</tr>)}</Table>
            {report.data.total > 50 && <p className="border-t border-line px-4 py-2.5 text-muted">Showing the first 50 rows. Download the file for all {report.data.total.toLocaleString('en')}.</p>}
          </>}
        </Card>
      </div>
      {kind === 'contacts' && <p className="mt-4 text-muted">{user.role === 'viewer' ? 'Contact values stay masked for view-only accounts.' : 'Contact values are masked on screen and complete in the download. Each download is written to the audit log.'}</p>}
    </>
  )
}
