import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Check, Clipboard, Pencil, RefreshCw, Send, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import RunBanner from '../components/RunBanner'
import { Badge, Button, Card, cx, Dialog, Empty, Field, Input, Loading, PageHeader, Pager, Problem, Simulated, Status, Textarea } from '../components/ui'
import { useAction, useNotify } from '../hooks/action'
import { useRun, useRuns } from '../hooks/runs'
import { useCampaigns, useSession } from '../hooks/session'
import { api } from '../services/api'
import { date, dateTime, engine, plural, words } from '../services/format'
import type { Message, Page } from '../services/types'

const ORDER = ['pending_approval', 'approved', 'manual_required', 'sent', 'delivered', 'replied', 'follow_up_required', 'failed', 'rejected', 'opted_out', 'sending']
type Messages = Page<Message> & { counts: Record<string, number> }

export default function Outreach() {
  const { canEdit } = useSession()
  const { scope } = useCampaigns()
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const waiting = useRuns(scope).data?.find((r) => scope && r.status === 'waiting_message_approval')
  const run = useRun(waiting?.id ?? null).data
  const list = useQuery({ queryKey: ['messages', scope, status, q, page], placeholderData: keepPreviousData, queryFn: () => api.get<Messages>('/messages', { campaign_id: scope, status, q, page, page_size: 25 }) })
  const bulk = useAction(async () => {
    const pending = await api.get<Messages>('/messages', { campaign_id: scope, status: 'pending_approval', page_size: 200 })
    return api.post<{ done: number; problems: { username: string; reason: string }[] }>('/messages/bulk', { ids: pending.items.map((m) => m.id), action: 'approve' })
  }, { done: (r) => `${plural(r.done, 'message')} approved${r.problems.length ? `. ${r.problems.length} need attention: ${r.problems[0].reason}` : ''}` })
  const [confirm, setConfirm] = useState(false)
  const send = useAction(() => api.post(`/executions/${waiting!.id}/start-outreach`), { done: 'Outreach started', after: () => setConfirm(false) })
  const counts = list.data?.counts ?? {}
  const pending = counts.pending_approval ?? 0
  const approved = run?.message_counts.approved ?? 0
  return (
    <>
      <PageHeader title="Outreach" text="Read, edit and approve each message. Only approved text can be sent, and editing it withdraws the approval."
        actions={<>
          {canEdit && scope && pending > 0 && <Button busy={bulk.isPending} onClick={() => bulk.mutate(undefined)}><Check />Approve {pending > 200 ? 'next 200' : `all ${pending}`}</Button>}
          {canEdit && waiting && <Button kind="primary" disabled={!approved} onClick={() => setConfirm(true)}><Send />Send {approved ? plural(approved, 'approved message') : 'approved'}</Button>}
        </>} />
      <RunBanner campaignId={scope} here="/outreach" />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Filter by status" className="flex flex-wrap gap-1.5">
          {[['', 'All'] as const, ...ORDER.filter((s) => counts[s]).map((s) => [s, words(s)] as const)].map(([value, label]) => (
            <button key={value} aria-pressed={status === value} onClick={() => { setStatus(value); setPage(1) }} className={cx('h-8 rounded-full border px-3 text-[13px]', status === value ? 'border-ink bg-ink text-white' : 'border-line bg-surface hover:border-muted/60')}>
              {label} <span className="tabular-nums opacity-70">{value ? counts[value] : Object.values(counts).reduce((a, b) => a + b, 0)}</span></button>
          ))}
        </div>
        <Input aria-label="Search by username" placeholder="Search by username" className="ml-auto w-52" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
      </div>
      {list.error ? <Problem error={list.error} retry={list.refetch} /> : !list.data ? <Loading /> : !list.data.items.length ? (
        <Card><Empty title={status || q ? 'No messages match' : 'No messages yet'} text={status || q ? 'Choose another status or clear the search.' : 'Messages are written after influencers are scored and shortlisted.'} /></Card>
      ) : (
        <div className="grid gap-3">
          {list.data.items.map((m) => <MessageCard key={m.id} m={m} canEdit={canEdit} showCampaign={!scope} />)}
          <Card flush><Pager page={page} size={25} total={list.data.total} onPage={setPage} /></Card>
        </div>
      )}
      {confirm && (
        <Dialog title={`Send ${plural(approved, 'approved message')}?`} onClose={() => setConfirm(false)} footer={<Button kind="primary" busy={send.isPending} onClick={() => send.mutate(undefined)}>Start outreach</Button>}>
          <p>Simulated influencers get a simulated send, so nobody is contacted. For real people, Instagram only lets a business reply after the creator has written first. Those messages move to <strong>Manual required</strong>, ready to copy and send from the brand's own account.</p>
          {(run?.message_counts.pending_approval ?? 0) > 0 && <p className="mt-3 text-[#7a5200]">{plural(run!.message_counts.pending_approval, 'message')} still pending. You can approve and send those one by one later.</p>}
        </Dialog>
      )}
    </>
  )
}

function MessageCard({ m, canEdit, showCampaign }: { m: Message; canEdit: boolean; showCampaign: boolean }) {
  const notify = useNotify()
  const [shown, setShown] = useState(m.id)
  const [draft, setDraft] = useState<string | null>(null)
  const [replying, setReplying] = useState(false)
  const v = m.variants.find((x) => x.id === shown) ?? m.variants[0]
  const call = (path: string, body: unknown = {}) => api.post<Message & { result?: string }>(`/messages/${v.id}/${path}`, body)
  const act = useAction(({ path, body }: { path: string; body?: unknown; text?: string }) => call(path, body), { done: (r, a) => (a.path === 'send' ? `@${m.username}: ${words(r.status).toLowerCase()}` : a.text) })
  const save = useAction(() => api.patch(`/messages/${v.id}`, { body: draft }), { done: 'Saved. The message needs approval.', after: () => setDraft(null) })
  const copy = async () => {
    try { await navigator.clipboard.writeText(v.body); notify('Message copied') } catch { notify('The browser blocked copying. Select the text and copy it.', true) }
  }
  const open = ['pending_approval', 'approved', 'rejected', 'manual_required', 'failed'].includes(v.status)
  const manual = ['approved', 'manual_required', 'failed'].includes(v.status)
  const bytes = new TextEncoder().encode(draft ?? v.body).length
  return (
    <article className="grid gap-x-6 gap-y-3 rounded-lg border border-line bg-surface p-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
      <div>
        <Link to={`/influencers/${m.influencer_id}`} className="font-semibold break-all hover:underline">@{m.username}</Link>
        {m.is_simulated && <div className="mt-1"><Simulated /></div>}
        <p className="mt-1 text-muted">{m.score === null ? 'No score' : `Score ${m.score}`}</p>
        {showCampaign && <p className="text-muted">{m.campaign_name}</p>}
        <dl className="mt-3 grid grid-cols-[6rem_1fr] items-center gap-y-1.5 border-t border-line pt-3 text-[13px]">
          <dt className="text-muted">Status</dt><dd><Status value={v.status} /></dd>
          <dt className="text-muted">Reply</dt><dd>{m.response_category ? <Status value={m.response_category} /> : m.sent_at ? <Badge>Waiting</Badge> : 'Not contacted'}</dd>
          <dt className="text-muted">Last activity</dt><dd>{dateTime(m.last_interaction_at)}</dd>
          {m.sent_at && <><dt className="text-muted">Sent</dt><dd>{dateTime(m.sent_at)}{m.provider && `, ${m.provider}`}</dd></>}
          {m.sent_at && m.status !== 'opted_out' && <><dt className="text-muted">Follow up</dt><dd>{canEdit ? <input type="date" aria-label="Follow-up date" className="w-32 rounded border border-line px-1.5 py-0.5" value={m.next_follow_up_at?.slice(0, 10) ?? ''} onChange={(e) => act.mutate({ path: 'follow-up', body: { at: e.target.value ? `${e.target.value}T09:00:00Z` : null }, text: 'Follow-up date saved' })} /> : date(m.next_follow_up_at) || 'None'}</dd></>}
          <dt className="text-muted">Written by</dt><dd>{engine(m.engine)}</dd>
        </dl>
      </div>
      <div className="min-w-0">
        {m.variants.length > 1 && <div role="group" aria-label="Versions" className="mb-2 flex gap-1">{m.variants.map((x) => <button key={x.id} aria-pressed={x.id === v.id} onClick={() => { setShown(x.id); setDraft(null) }} className={cx('h-7 rounded px-2 text-[13px]', x.id === v.id ? 'bg-pine-100 font-medium' : 'text-muted hover:bg-paper')}>Version {x.variant}</button>)}</div>}
        {draft === null ? <p className="max-w-[68ch] whitespace-pre-line">{v.body}</p> : <Textarea aria-label="Message text" rows={9} value={draft} onChange={(e) => setDraft(e.target.value)} />}
        {draft !== null && <p className={cx('mt-1 text-[13px]', bytes > 1000 ? 'text-[#a5301c]' : 'text-muted')}>{bytes} of 1,000 bytes, Instagram's limit</p>}
        {draft === null && v.warnings.map((w) => <p key={w} className="mt-1.5 text-[13px] text-[#7a5200]">{w}</p>)}
        {m.error && <p className="mt-1.5 text-[13px] text-[#a5301c]">{m.error}</p>}
        {canEdit && <div className="mt-3 flex flex-wrap gap-1.5">
          {draft !== null ? <><Button small kind="primary" busy={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button><Button small onClick={() => setDraft(null)}>Cancel</Button></> : <>
            {['pending_approval', 'rejected'].includes(v.status) && open && <Button small kind="primary" busy={act.isPending} onClick={() => act.mutate({ path: 'approve', text: 'Message approved' })}><Check />Approve</Button>}
            {['pending_approval', 'approved', 'manual_required'].includes(v.status) && <Button small onClick={() => act.mutate({ path: 'reject', text: 'Message rejected' })}><X />Reject</Button>}
            {['approved', 'failed'].includes(v.status) && <Button small busy={act.isPending} onClick={() => act.mutate({ path: 'send' })}><Send />{v.status === 'failed' ? 'Try again' : 'Send'}</Button>}
            {manual && <Button small onClick={() => act.mutate({ path: 'manual-sent', text: 'Recorded as sent' })}>I sent it myself</Button>}
            {open && <Button small kind="quiet" onClick={() => setDraft(v.body)}><Pencil />Edit</Button>}
            <Button small kind="quiet" onClick={copy}><Clipboard />Copy</Button>
            {m.variants.every((x) => ['pending_approval', 'rejected'].includes(x.status)) && <Button small kind="quiet" busy={act.isPending} onClick={() => act.mutate({ path: 'regenerate', text: 'New drafts written' })}><RefreshCw />Rewrite</Button>}
            {m.sent_at && <Button small onClick={() => setReplying(true)}>Record a reply</Button>}
          </>}
        </div>}
      </div>
      {replying && <ReplyDialog m={m} onClose={() => setReplying(false)} />}
    </article>
  )
}

function ReplyDialog({ m, onClose }: { m: Message; onClose: () => void }) {
  const [text, setText] = useState('')
  const save = useAction(() => api.post('/responses/manual', { campaign_influencer_id: m.campaign_influencer_id, message: text }), { done: 'Reply recorded and sent for analysis', after: onClose })
  return (
    <Dialog title={`Reply from @${m.username}`} onClose={onClose} footer={<Button kind="primary" disabled={!text.trim()} busy={save.isPending} onClick={() => save.mutate(undefined)}>Record reply</Button>}>
      <Field label="Paste what they wrote" hint="The reply is classified, and any phone number or email in it is extracted and checked"><Textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} /></Field>
    </Dialog>
  )
}
