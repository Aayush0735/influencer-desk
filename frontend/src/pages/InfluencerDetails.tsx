import { useQuery } from '@tanstack/react-query'
import { ExternalLink, Trash2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Badge, Bar, Button, Card, Dialog, Empty, Loading, PageHeader, Problem, Simulated, Status, Table } from '../components/ui'
import { useAction } from '../hooks/action'
import { useSession } from '../hooks/session'
import { api } from '../services/api'
import { age, COMPONENTS, count, dateTime, engine, percent, source, UNAVAILABLE, words } from '../services/format'
import type { Contact, Message, Person } from '../services/types'
import { ContactRow } from './Responses'

interface Details {
  profile: { id: number; username: string; full_name: string | null; profile_url: string; bio: string | null; niche: string[]; city: string | null; country: string | null; languages: string[]
    audience: { top_country?: string; top_country_share?: number; age_18_34_share?: number } | null; followers: number | null; following: number | null; posts_count: number | null; engagement_rate: number | null
    rate_min: number | null; rate_currency: string | null; captions: string[]; field_sources: Record<string, string>; source: string; verification_status: string; is_simulated: boolean; data_retrieved_at: string | null; opted_out: boolean }
  metrics: { at: string; followers: number | null; engagement_rate: number | null; source: string }[]
  sources: { provider: string; reference: string | null; fields: string[]; retrieved_at: string }[]
  campaigns: Person[]; messages: Message[]; contacts: Contact[]
  timeline: { at: string; kind: string; text: string | null }[]
}

/** Where each known field came from. Shown per field only when a profile combines sources. */
const sourcesOf = (p: Details['profile']) => Object.values(p.field_sources)

export default function InfluencerDetails() {
  const { id } = useParams()
  const { canEdit, isAdmin } = useSession()
  const go = useNavigate()
  const [erasing, setErasing] = useState(false)
  const { data, error } = useQuery({ queryKey: ['influencer', id], queryFn: () => api.get<Details>(`/influencers/${id}`) })
  const erase = useAction(() => api.delete(`/influencers/${id}`), { done: 'Personal data erased', after: () => go('/discovery') })
  if (error) return <Problem error={error} />
  if (!data) return <Loading />
  const p = data.profile
  const mixed = new Set(sourcesOf(p)).size > 1
  const facts: [string, ReactNode, string?][] = [
    ['Followers', count(p.followers), 'followers'], ['Following', count(p.following), 'following'], ['Posts', count(p.posts_count), 'posts_count'], ['Engagement rate', percent(p.engagement_rate), 'engagement_rate'],
    ['Niche', p.niche.join(', ') || UNAVAILABLE, 'niche'], ['Location', [p.city, p.country].filter(Boolean).join(', ') || UNAVAILABLE, 'country'], ['Languages', p.languages.join(', ') || UNAVAILABLE, 'languages'],
    ['Audience', p.audience?.top_country ? `${p.audience.top_country_share}% in ${p.audience.top_country}` : UNAVAILABLE, 'audience'], ['Listed rate', p.rate_min ? `From ${p.rate_min.toLocaleString('en')} ${p.rate_currency}` : UNAVAILABLE, 'rate_min'],
  ]
  return (
    <>
      <PageHeader title={`@${p.username}`} text={<span className="flex flex-wrap items-center gap-2">{p.full_name ?? 'Name unavailable'}{p.is_simulated && <Simulated />}{p.opted_out && <Badge tone="bad">Opted out, do not contact</Badge>}</span>}
        actions={<><a href={p.profile_url} target="_blank" rel="noreferrer noopener" className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line bg-surface px-3.5 font-medium hover:bg-paper"><ExternalLink className="size-4" />Instagram profile</a>{isAdmin && <Button kind="danger" onClick={() => setErasing(true)}><Trash2 />Erase data</Button>}</>} />
      <div className="grid items-start gap-5 lg:grid-cols-[18rem_minmax(0,1fr)] xl:grid-cols-[22rem_minmax(0,1fr)]">
        <div className="grid min-w-0 gap-5">
          <Card title="Profile">
            <p className={p.bio ? 'mb-4' : 'mb-4 text-muted'}>{p.bio ?? 'Bio unavailable'}</p>
            <dl className="grid gap-2">{facts.map(([k, v, f]) => <div key={k} className="grid grid-cols-[7.5rem_1fr]"><dt className="text-muted">{k}</dt><dd className={v === UNAVAILABLE ? 'text-muted' : ''}>{v}{mixed && v !== UNAVAILABLE && f && p.field_sources[f] && <span className="block text-xs text-muted">{source(p.field_sources[f])}</span>}</dd></div>)}</dl>
            <p className="mt-4 border-t border-line pt-3 text-[13px] text-muted">{age(p.data_retrieved_at) === UNAVAILABLE ? 'No profile data was retrieved' : `Data is ${age(p.data_retrieved_at).toLowerCase()}`}. Source: {source(p.source).toLowerCase()}.</p>
          </Card>
          {p.captions.length > 0 && <Card title="Recent captions"><ul className="grid gap-2">{p.captions.map((c, i) => <li key={i} className="border-l-2 border-line pl-3">{c}</li>)}</ul></Card>}
          <Card title="Data sources" flush><ul>{data.sources.length ? data.sources.map((s) => <li key={s.provider} className="border-t border-line px-4 py-2.5 first:border-0"><p className="font-medium">{source(s.provider)}</p><p className="text-[13px] text-muted">{dateTime(s.retrieved_at)}: {s.fields.map((f) => words(f).toLowerCase()).join(', ')}</p></li>) : <li><Empty title="No source has data on this handle" /></li>}</ul></Card>
        </div>
        <div className="grid min-w-0 gap-5">
          {data.campaigns.map((c) => (
            <Card key={c.id} title={`Fit for ${c.campaign_name}`} actions={<Status value={c.recommendation} />}>
              <div className="grid gap-6 sm:grid-cols-[8rem_1fr] lg:grid-cols-1 xl:grid-cols-[9rem_1fr]">
                <div>{c.score === null ? <p className="text-xl font-semibold">No score</p> : <><p className="text-5xl font-semibold">{c.score}</p><p className="mt-1 text-muted">out of 100</p></>}{c.confidence !== null && <p className="mt-2 text-[13px] text-muted">{c.confidence === 100 ? 'All parts could be judged' : `${c.confidence} of 100 points could be judged. ${c.score === null ? 'A score needs at least 50.' : 'Missing data does not lower the score.'}`}</p>}</div>
                <ul className="grid gap-3">{Object.keys(COMPONENTS).filter((k) => c.scores[k]).map((k) => [k, c.scores[k]] as const).map(([k, s]) => (
                  <li key={k}><div className="flex justify-between gap-3"><span className="font-medium">{COMPONENTS[k] ?? k}</span><span className="text-muted tabular-nums">{s.points === null ? 'Not judged' : `${s.points} of ${s.max_points}`}</span></div>
                    {s.points !== null && <div className="my-1"><Bar value={s.points} max={s.max_points} label={COMPONENTS[k]} /></div>}<p className="text-[13px] text-muted">{s.explanation}</p></li>
                ))}</ul>
              </div>
              {c.reason && <p className="mt-4 border-t border-line pt-3">{c.reason}</p>}
              {c.flags.length > 0 && <ul className="mt-3 grid gap-1 text-[#7a5200]">{c.flags.map((f) => <li key={f}>{f}</li>)}</ul>}
              <p className="mt-3 text-[13px] text-muted">{words(c.stage)}. {c.analysis_engine && `Content judged by ${engine(c.analysis_engine).toLowerCase()}.`}{c.missing_fields.length > 0 && ` Unavailable: ${c.missing_fields.join(', ').toLowerCase()}.`}</p>
            </Card>
          ))}
          <Card title="Messages" flush>{data.messages.filter((m) => m.selected).length ? <ul>{data.messages.filter((m) => m.selected).map((m) => <li key={m.id} className="border-t border-line p-4 first:border-0"><div className="mb-2 flex flex-wrap items-center gap-2"><Status value={m.status} /><span className="text-muted">{m.campaign_name}{m.sent_at && `, sent ${dateTime(m.sent_at)}`}</span></div><p className="max-w-[68ch] whitespace-pre-line">{m.body}</p></li>)}</ul> : <Empty title="No messages yet" />}</Card>
          <Card title="Contact details" flush>{data.contacts.length ? <Table label="Contact details" head={['Influencer', 'Contact', 'How we got it', 'Format', 'Confirmed', '']}>{data.contacts.map((c) => <ContactRow key={c.id} c={c} canEdit={canEdit} />)}</Table> : <Empty title="No contact details" />}</Card>
          <Card title="History" flush><ol>{data.timeline.map((t, i) => <li key={i} className="grid grid-cols-[8rem_1fr] gap-3 border-t border-line px-4 py-2 first:border-0"><span className="text-muted tabular-nums">{dateTime(t.at)}</span><span><span className="font-medium">{words(t.kind)}</span>{t.text && <span className="text-muted">: {t.text}</span>}</span></li>)}</ol></Card>
        </div>
      </div>
      {erasing && <Dialog title={`Erase @${p.username}?`} onClose={() => setErasing(false)} footer={<Button kind="danger" busy={erase.isPending} onClick={() => erase.mutate(undefined)}>Erase permanently</Button>}>
        <p>This deletes the profile, scores, messages, replies and contact details in every campaign. It cannot be undone. The handle stays on the do-not-contact list.</p></Dialog>}
    </>
  )
}
