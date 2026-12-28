import { useQuery } from '@tanstack/react-query'
import { BadgeCheck, Eye, FileUp, FlaskConical } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import RunBanner from '../components/RunBanner'
import { Badge, Button, Card, cx, Empty, Loading, PageHeader, Problem, Select, Simulated, Status, Table } from '../components/ui'
import { useAction } from '../hooks/action'
import { useRuns } from '../hooks/runs'
import { useCampaigns, useSession } from '../hooks/session'
import { api } from '../services/api'
import { dateTime, engine, plural, words } from '../services/format'
import type { Contact, Reply } from '../services/types'

const CATEGORIES = ['Interested', 'Shared Phone Number', 'Shared Email', 'Requesting More Information', 'Negotiating Pricing', 'Follow-up Required', 'Not Interested', 'Opted Out']
const PROVENANCE: Record<string, string> = { provided: 'Written to us by the creator', publicly_listed: 'Listed on their profile', agency_supplied: 'In your uploaded list' }
interface Imported { imported: number; duplicates: number; skipped: { row: number; username: string; reason: string }[] }

export default function Responses() {
  const { canEdit } = useSession()
  const { scope } = useCampaigns()
  const [category, setCategory] = useState('')
  const [review, setReview] = useState(false)
  const [skipped, setSkipped] = useState<Imported['skipped']>([])
  const waiting = useRuns(scope).data?.find((r) => scope && r.status === 'waiting_responses')
  const replies = useQuery({ queryKey: ['responses', scope, category, review], queryFn: () => api.get<{ items: Reply[]; breakdown: Record<string, number> }>('/responses', { campaign_id: scope, category, needs_review: review || null }) })
  const contacts = useQuery({ queryKey: ['contacts', scope], queryFn: () => api.get<Contact[]>('/contacts', { campaign_id: scope }) })
  const text = (r: Imported) => `${plural(r.imported, 'reply', 'replies')} imported${r.duplicates ? `, ${r.duplicates} already recorded` : ''}${r.skipped.length ? `, ${r.skipped.length} skipped` : ''}`
  const load = useAction((f: File) => api.upload<Imported>('/responses/import', f, { campaign_id: String(scope) }), { done: text, after: (r) => setSkipped(r.skipped) })
  const simulate = useAction(() => api.post<Imported>(`/campaigns/${scope}/responses/simulate`), { done: text })
  const close = useAction(() => api.post(`/executions/${waiting!.id}/close`), { done: 'Run closed. The final report is ready.' })
  const change = useAction(({ id, category }: { id: number; category?: string }) => api.patch(`/responses/${id}`, category ? { category } : { reviewed: true }), { done: 'Reply updated' })
  const b = replies.data?.breakdown
  return (
    <>
      <PageHeader title="Replies and contacts" text="Replies are sorted by what the person said. Contact details are kept only when someone wrote them to you or lists them publicly."
        actions={canEdit && scope && <>
          <label className={cx('inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-md border border-line bg-surface px-3.5 font-medium focus-within:outline-2 focus-within:outline-pine-600 hover:bg-paper', load.isPending && 'opacity-50')}><FileUp className="size-4" />Import replies
            <input type="file" accept=".csv,.xlsx" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) load.mutate(f); e.target.value = '' }} /></label>
          <Button busy={simulate.isPending} onClick={() => simulate.mutate(undefined)}><FlaskConical />Load sample replies</Button>
          {waiting && <Button kind="primary" busy={close.isPending} onClick={() => close.mutate(undefined)}>Close run and report</Button>}
        </>} />
      <RunBanner campaignId={scope} here="/responses" />
      {!scope && canEdit && <p className="mb-4 text-muted">Choose a campaign in the top bar to import replies.</p>}
      {skipped.length > 0 && <Card title={`${plural(skipped.length, 'row')} not imported`} className="mb-5" actions={<Button small onClick={() => setSkipped([])}>Dismiss</Button>} flush>
        <div className="max-h-52 overflow-y-auto"><Table label="Rows not imported" head={['Row', 'Username', 'Reason']}>{skipped.map((s) => <tr key={s.row}><td>{s.row}</td><td>{s.username}</td><td>{s.reason}</td></tr>)}</Table></div></Card>}
      {b && <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Filter by category">
        {['', ...CATEGORIES].map((c) => <button key={c} aria-pressed={category === c} onClick={() => setCategory(c)} className={cx('h-8 rounded-full border px-3 text-[13px]', category === c ? 'border-ink bg-ink text-white' : 'border-line bg-surface hover:border-muted/60')}>{c || 'All replies'}{c && <span className="ml-1.5 tabular-nums opacity-70">{b[c]}</span>}</button>)}
        <span className="flex h-8 items-center px-2 text-[13px] text-muted">{b['No Response']} contacted without a reply</span>
        <label className="ml-auto flex h-8 items-center gap-2 text-[13px]"><input type="checkbox" className="size-4 accent-pine-600" checked={review} onChange={(e) => setReview(e.target.checked)} />Needs review only</label>
      </div>}
      <Card title="Replies" flush className="mb-5">
        {replies.error ? <Problem error={replies.error} retry={replies.refetch} /> : !replies.data ? <Loading /> : !replies.data.items.length ? <Empty title="No replies here" text={category || review ? 'Try another filter.' : 'Replies appear once people answer your outreach.'} /> : (
          <Table label="Replies" head={['Influencer', 'What they wrote', 'Category', 'Received']}>
            {replies.data.items.map((r) => (
              <tr key={r.id}>
                <td><Link to={`/influencers/${r.influencer_id}`} className="font-medium hover:underline">@{r.username}</Link>{r.is_simulated && <div><Simulated /></div>}</td>
                <td className="max-w-lg min-w-60"><p className="whitespace-pre-line">{r.body ?? <span className="text-muted">Removed by the retention policy</span>}</p>{r.summary && <p className="mt-1 text-[13px] text-muted">{r.summary}</p>}</td>
                <td><Status value={r.category ?? 'Processing'} />{r.engine && <p className="mt-1 text-[13px] text-muted">{engine(r.engine)}</p>}
                  {canEdit && r.processed && <div className="mt-1.5 flex flex-col items-start gap-1.5">
                    <Select aria-label={`Change category for ${r.username}`} className="h-8 w-44 text-[13px]" value="" onChange={(e) => change.mutate({ id: r.id, category: e.target.value })}><option value="">Change category</option>{CATEGORIES.filter((c) => c !== r.category).map((c) => <option key={c}>{c}</option>)}</Select>
                    {r.requires_human_review && <Button small onClick={() => change.mutate({ id: r.id })}>Mark as reviewed</Button>}</div>}</td>
                <td className="text-muted">{dateTime(r.received_at)}<p className="text-[13px]">{words(r.source)}</p></td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Card title="Contact details" flush>
        {!contacts.data ? <Loading /> : !contacts.data.length ? <Empty title="No contact details yet" text="A valid format does not prove that a number or mailbox works. Confirm a contact after you reach the person." /> : (
          <Table label="Contact details" head={['Influencer', 'Contact', 'How we got it', 'Format', 'Confirmed', '']}>{contacts.data.map((c) => <ContactRow key={c.id} c={c} canEdit={canEdit} />)}</Table>
        )}
      </Card>
    </>
  )
}

export function ContactRow({ c, canEdit }: { c: Contact; canEdit: boolean }) {
  const [value, setValue] = useState<string | null>(null)
  const reveal = useAction(() => api.post<{ value: string }>(`/contacts/${c.id}/reveal`), { after: (r) => setValue(r.value) })
  const verify = useAction(() => api.post(`/contacts/${c.id}/verify`), { done: 'Contact confirmed' })
  return (
    <tr>
      <td><Link to={`/influencers/${c.influencer_id}`} className="font-medium hover:underline">@{c.username}</Link></td>
      <td><span className="tabular-nums">{value ?? c.masked}</span><p className="text-[13px] text-muted">{words(c.type)}</p></td>
      <td>{PROVENANCE[c.provenance] ?? words(c.provenance)}<p className="text-[13px] text-muted">{c.source}</p></td>
      <td><Status value={c.validation_status} />{c.flags.map((f) => <p key={f} className="mt-1 text-[13px] text-[#7a5200]">{f}</p>)}</td>
      <td>{c.verified_at ? <Badge tone="good">Confirmed</Badge> : <span className="text-muted">Not yet</span>}</td>
      <td>{canEdit && <div className="flex gap-1.5">{value === null && <Button small busy={reveal.isPending} onClick={() => reveal.mutate(undefined)}><Eye />Show</Button>}{!c.verified_at && c.validation_status === 'valid_format' && <Button small busy={verify.isPending} onClick={() => verify.mutate(undefined)}><BadgeCheck />Confirm</Button>}</div>}</td>
    </tr>
  )
}
