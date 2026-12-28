import { useQuery } from '@tanstack/react-query'
import { Search, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Button, Card, Chips, Dialog, Field, Input, Loading, PageHeader, Problem, Select, Textarea } from '../components/ui'
import { useAction } from '../hooks/action'
import { useSession } from '../hooks/session'
import { api } from '../services/api'
import { COMPONENTS, engine } from '../services/format'
import type { Campaign, Client, Filters, MessageSettings, Options, Requirements, Weights } from '../services/types'

const WEIGHTS: Weights = { niche: 30, engagement: 25, location: 20, followers: 15, content: 10 }
const MESSAGE: MessageSettings = { brand_name: '', sender_name: '', tone: 'casual', language: 'English', length: 'medium', collaboration_type: 'collaboration', campaign_details: '', variations: 2 }
const num = (s: string) => (s === '' ? null : Number(s))

export default function CampaignForm() {
  const { id } = useParams()
  const clients = useQuery({ queryKey: ['clients'], queryFn: () => api.get<Client[]>('/clients') })
  const options = useQuery({ queryKey: ['options'], queryFn: () => api.get<Options>('/options'), staleTime: Infinity })
  const existing = useQuery({ queryKey: ['campaign', id], queryFn: () => api.get<Campaign>(`/campaigns/${id}`), enabled: Boolean(id) })
  const error = clients.error ?? options.error ?? existing.error
  if (error) return <Problem error={error} />
  if (!clients.data || !options.data || (id && !existing.data)) return <Loading />
  return <Form key={id ?? 'new'} clients={clients.data} options={options.data} campaign={existing.data} />
}

function Form({ clients, options, campaign }: { clients: Client[]; options: Options; campaign?: Campaign }) {
  const { canEdit, setCampaignId } = useSession()
  const go = useNavigate()
  const [name, setName] = useState(campaign?.name ?? '')
  const [clientId, setClientId] = useState(campaign?.client_id ?? clients[0]?.id ?? 0)
  const [brief, setBrief] = useState(campaign?.brief ?? '')
  const [filters, setFilters] = useState<Filters>(campaign?.filters ?? {})
  const [weights, setWeights] = useState<Weights>(campaign?.scoring_weights ?? WEIGHTS)
  const [message, setMessage] = useState<MessageSettings>({ ...MESSAGE, ...campaign?.message_settings })
  const [target, setTarget] = useState(200)
  const [size, setSize] = useState(25)
  const [newClient, setNewClient] = useState(false)
  const samples = useQuery({ queryKey: ['briefs'], queryFn: () => api.get<{ title: string; brief: string }[]>('/samples/briefs'), staleTime: Infinity, enabled: !campaign })
  const set = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }))
  const say = (patch: Partial<MessageSettings>) => setMessage((m) => ({ ...m, ...patch }))
  const total = Object.values(weights).reduce((a, b) => a + b, 0)

  const read = useAction(() => api.post<{ requirements: Requirements; engine: string; note: string | null }>('/campaigns/parse-brief', { name: name || 'Draft', brief, filters }))
  const save = useAction(async (search: boolean) => {
    const body = { brief, filters, scoring_weights: weights, message_settings: message }
    const saved = campaign ? await api.patch<Campaign>(`/campaigns/${campaign.id}`, body) : await api.post<Campaign>('/campaigns', { ...body, name, client_id: clientId })
    if (search) await api.post(`/campaigns/${saved.id}/discover`, { target, shortlist_size: size })
    return saved
  }, { done: (_, search) => (search ? 'Search started' : 'Campaign saved'), after: (saved, search) => { setCampaignId(saved.id); go(search ? '/discovery' : campaign ? '/campaigns' : '/upload') } })

  const found = read.data?.requirements
  const ready = canEdit && total === 100 && (campaign || (name.trim().length > 1 && clientId))
  const searchable = brief.trim() || filters.niche?.length
  return (
    <>
      <PageHeader title={campaign ? campaign.name : 'New campaign'} text={campaign ? `Settings for ${campaign.client_name}. New weights rescore existing influencers at once.` : 'Paste the client brief. Anything you choose in the filters overrides what the brief says.'} />
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="grid min-w-0 gap-5">
          <Card title="Brief">
            <div className="grid gap-4">
              {!campaign && <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Campaign name"><Input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="Summer fashion campaign" /></Field>
                <div><Field label="Client"><Select value={clientId} onChange={(e) => setClientId(Number(e.target.value))}>{!clients.length && <option value={0}>No clients yet</option>}{clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
                  <button type="button" onClick={() => setNewClient(true)} className="mt-1 text-[13px] font-medium text-pine-600 hover:underline">Add a client</button></div>
              </div>}
              <Field label="What does the client need?"><Textarea rows={5} value={brief} onChange={(e) => setBrief(e.target.value)} placeholder="Find fashion influencers in India with 20,000 to 100,000 followers…" /></Field>
              <div className="flex flex-wrap items-center gap-2">
                <Button disabled={!brief.trim() || !canEdit} busy={read.isPending} onClick={() => read.mutate(undefined)}><Sparkles />Read the brief</Button>
                {samples.data && <Select aria-label="Use a sample brief" className="w-auto" value="" onChange={(e) => { const s = samples.data[Number(e.target.value)]; if (s) { setBrief(s.brief); if (!name) setName(s.title.replace(/ \(.*/, '')) } }}>
                  <option value="">Use a sample brief</option>{samples.data.map((s, i) => <option key={s.title} value={i}>{s.title}</option>)}</Select>}
              </div>
              {found && <Understood r={found} by={read.data!.engine} />}
            </div>
          </Card>
          <Card title="Filters">
            <div className="grid gap-5">
              <Chips label="Niche" options={options.niches} value={filters.niche ?? []} onChange={(niche) => set({ niche })} />
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <Field label="Country"><Select value={filters.country ?? ''} onChange={(e) => set({ country: e.target.value || null, city: null })}><option value="">From the brief</option>{options.countries.map((c) => <option key={c}>{c}</option>)}</Select></Field>
                <Field label="City"><Select value={filters.city ?? ''} onChange={(e) => set({ city: e.target.value || null, country: options.city_country[e.target.value] ?? filters.country })}><option value="">Any</option>{options.cities.filter((c) => !filters.country || options.city_country[c] === filters.country).map((c) => <option key={c}>{c}</option>)}</Select></Field>
                <Field label="Audience country"><Select value={filters.audience_country ?? ''} onChange={(e) => set({ audience_country: e.target.value || null })}><option value="">Same as country</option>{options.countries.map((c) => <option key={c}>{c}</option>)}</Select></Field>
                <Field label="Minimum followers"><Input type="number" min={0} step={1000} value={filters.min_followers ?? ''} onChange={(e) => set({ min_followers: num(e.target.value) })} /></Field>
                <Field label="Maximum followers"><Input type="number" min={0} step={1000} value={filters.max_followers ?? ''} onChange={(e) => set({ max_followers: num(e.target.value) })} /></Field>
                <Field label="Minimum engagement (%)"><Input type="number" min={0} max={100} step={0.1} value={filters.minimum_engagement_rate ?? ''} onChange={(e) => set({ minimum_engagement_rate: num(e.target.value) })} /></Field>
                <Field label="Highest fee per creator"><Input type="number" min={0} value={filters.budget_max ?? ''} onChange={(e) => set({ budget_max: num(e.target.value), budget_currency: filters.budget_currency ?? 'INR' })} /></Field>
                <Field label="Currency"><Select value={filters.budget_currency ?? ''} onChange={(e) => set({ budget_currency: e.target.value || null })}><option value="">Not set</option>{['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD'].map((c) => <option key={c}>{c}</option>)}</Select></Field>
                <Field label="Objective"><Select value={filters.objective ?? ''} onChange={(e) => set({ objective: e.target.value || null })}><option value="">From the brief</option>{['Brand Awareness', 'Product Launch', 'Sales', 'Engagement', 'User-generated Content', 'App Installs'].map((o) => <option key={o}>{o}</option>)}</Select></Field>
              </div>
              <Chips label="Languages" options={options.languages} value={filters.language ?? []} onChange={(language) => set({ language })} />
            </div>
          </Card>
          <Card title="Outreach messages">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Brand name" hint="Leave empty to use the client name"><Input value={message.brand_name} onChange={(e) => say({ brand_name: e.target.value })} /></Field>
              <Field label="Signed by"><Input value={message.sender_name} placeholder="Asha, partnerships" onChange={(e) => say({ sender_name: e.target.value })} /></Field>
              <Field label="Collaboration type"><Input value={message.collaboration_type} onChange={(e) => say({ collaboration_type: e.target.value })} /></Field>
              <Field label="Tone"><Select value={message.tone} onChange={(e) => say({ tone: e.target.value as MessageSettings['tone'] })}><option value="casual">Casual</option><option value="formal">Formal</option></Select></Field>
              <Field label="Length"><Select value={message.length} onChange={(e) => say({ length: e.target.value as MessageSettings['length'] })}><option value="short">Short</option><option value="medium">Medium</option><option value="long">Long</option></Select></Field>
              <Field label="Language"><Select value={message.language} onChange={(e) => say({ language: e.target.value })}>{options.languages.map((l) => <option key={l}>{l}</option>)}</Select></Field>
              <Field label="Versions per influencer"><Select value={message.variations} onChange={(e) => say({ variations: Number(e.target.value) })}>{[1, 2, 3].map((n) => <option key={n}>{n}</option>)}</Select></Field>
              <Field label="Details to mention" className="sm:col-span-2" hint="Only facts and links written here may appear in a message"><Input value={message.campaign_details} maxLength={1000} onChange={(e) => say({ campaign_details: e.target.value })} /></Field>
            </div>
          </Card>
        </div>
        <div className="grid gap-5 xl:sticky xl:top-20">
          <Card title="Scoring weights">
            <div className="grid gap-3">
              {(Object.keys(WEIGHTS) as (keyof Weights)[]).map((k) => (
                <label key={k} className="flex items-center justify-between gap-3"><span>{COMPONENTS[k]}</span><Input type="number" min={0} max={100} className="w-20 text-right tabular-nums" value={weights[k]} onChange={(e) => setWeights({ ...weights, [k]: Number(e.target.value) })} /></label>
              ))}
              <p className={`flex justify-between border-t border-line pt-3 font-medium ${total === 100 ? '' : 'text-[#a5301c]'}`}><span>{total === 100 ? 'Total' : 'Total must be 100'}</span><span className="pr-3 tabular-nums">{total}</span></p>
            </div>
          </Card>
          <Card title="Search">
            <div className="mb-4 grid grid-cols-2 gap-3">
              <Field label="Profiles to check"><Input type="number" min={1} max={2000} value={target} onChange={(e) => setTarget(Number(e.target.value))} /></Field>
              <Field label="Shortlist size"><Input type="number" min={1} max={500} value={size} onChange={(e) => setSize(Number(e.target.value))} /></Field>
            </div>
            <div className="grid gap-2">
              <Button kind="primary" disabled={!ready || !searchable} busy={save.isPending && save.variables} onClick={() => save.mutate(true)}><Search />Save and find influencers</Button>
              <Button disabled={!ready} busy={save.isPending && !save.variables} onClick={() => save.mutate(false)}>{campaign ? 'Save changes' : 'Save, then upload a list'}</Button>
            </div>
          </Card>
        </div>
      </div>
      {newClient && <NewClient onClose={() => setNewClient(false)} onDone={setClientId} />}
    </>
  )
}

function Understood({ r, by }: { r: Requirements; by: string }) {
  const range = r.min_followers || r.max_followers ? `${r.min_followers?.toLocaleString('en') ?? 'Any'} to ${r.max_followers?.toLocaleString('en') ?? 'any'}` : null
  const rows: [string, string | null | undefined][] = [
    ['Niche', r.niche?.join(', ')], ['Location', [r.city, r.country].filter(Boolean).join(', ')], ['Followers', range], ['Minimum engagement', r.minimum_engagement_rate ? `${r.minimum_engagement_rate}%` : null],
    ['Audience', r.audience_country], ['Languages', r.language?.join(', ')], ['Budget', r.budget_max ? `Up to ${r.budget_max.toLocaleString('en')} ${r.budget_currency ?? ''}` : null], ['Objective', r.objective],
  ]
  return (
    <div className="rounded-md bg-pine-50 p-4" aria-live="polite">
      <p className="mb-2 font-medium">What the brief says <span className="font-normal text-muted">(read by {engine(by).toLowerCase()})</span></p>
      <dl className="grid grid-cols-[9rem_1fr] gap-y-1">{rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className={v ? '' : 'text-muted'}>{v || 'Not stated'}</dd></div>)}</dl>
      {r.notes?.map((n) => <p key={n} className="mt-2 text-muted">{n}</p>)}
      {r.questions?.map((q) => <p key={q} className="mt-2 font-medium text-[#7a5200]">{q}</p>)}
    </div>
  )
}

function NewClient({ onClose, onDone }: { onClose: () => void; onDone: (id: number) => void }) {
  const [name, setName] = useState('')
  const [voice, setVoice] = useState('')
  const save = useAction(() => api.post<{ id: number }>('/clients', { name, brand_voice: voice || null }), { done: 'Client added', after: (c) => { onDone(c.id); onClose() } })
  return (
    <Dialog title="Add a client" onClose={onClose} footer={<Button kind="primary" disabled={name.trim().length < 2} busy={save.isPending} onClick={() => save.mutate(undefined)}>Add client</Button>}>
      <div className="grid gap-4"><Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Brand voice" hint="Guides the tone of messages written by Claude"><Textarea rows={3} value={voice} onChange={(e) => setVoice(e.target.value)} /></Field></div>
    </Dialog>
  )
}
