import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import RunBanner from '../components/RunBanner'
import { Button, Card, Empty, Input, Loading, PageHeader, Pager, Problem, Select, Simulated, Status, Table } from '../components/ui'
import { useAction } from '../hooks/action'
import { useRuns } from '../hooks/runs'
import { useCampaigns, useSession } from '../hooks/session'
import { api } from '../services/api'
import { age, count, percent, plural, source, words } from '../services/format'
import type { Options, Page, Person } from '../services/types'

const START = { q: '', niche: '', country: '', city: '', min_followers: '', max_followers: '', min_engagement: '', min_score: '', recommendation: '', source: '', stage: '' }
const VERDICTS = ['Highly Recommended', 'Recommended', 'Consider', 'Review Needed', 'Outside Requirements', 'Not Recommended', 'Insufficient Data']
const STAGES = ['evaluated', 'shortlisted', 'not_selected', 'message_ready', 'contacted', 'responded', 'failed']

export default function Discovery() {
  const { canEdit } = useSession()
  const { scope } = useCampaigns()
  const go = useNavigate()
  const [filters, setFilters] = useState(START)
  const [sort, setSort] = useState<{ by: string; order: 'asc' | 'desc' }>({ by: 'score', order: 'desc' })
  const [page, setPage] = useState(1)
  const options = useQuery({ queryKey: ['options'], queryFn: () => api.get<Options>('/options'), staleTime: Infinity })
  const waiting = useRuns(scope).data?.find((r) => scope && r.status === 'waiting_shortlist_approval')
  const people = useQuery({
    queryKey: ['people', scope, filters, sort, page], placeholderData: keepPreviousData,
    queryFn: () => api.get<Page<Person>>('/influencers', { campaign_id: scope, ...filters, sort: sort.by, order: sort.order, page, page_size: 50 }),
  })
  // The whole candidate list of the waiting run, so that a selection does not depend on the visible page or filters.
  const candidates = useQuery({ queryKey: ['people', 'run', waiting?.id], enabled: Boolean(waiting), queryFn: () => api.get<Page<Person>>('/influencers', { execution_id: waiting!.id, stage: 'evaluated', page_size: 500 }) })
  const [choice, setChoice] = useState<{ run: string; ids: Set<number> } | null>(null)
  const proposed = new Set(candidates.data?.items.filter((p) => p.suggested).map((p) => p.id))
  const picked = waiting && choice?.run === waiting.id ? choice.ids : proposed
  const toggle = (id: number) => { const ids = new Set(picked); if (!ids.delete(id)) ids.add(id); setChoice({ run: waiting!.id, ids }) }
  const approve = useAction(() => api.post(`/executions/${waiting!.id}/approve-shortlist`, { approved_ids: [...picked] }), { done: 'Shortlist approved. Messages are being written.', after: () => go('/outreach') })
  const change = (patch: Partial<typeof START>) => { setFilters((f) => ({ ...f, ...patch })); setPage(1) }
  const active = Object.values(filters).some(Boolean)

  const head = (label: string, by: string) => (
    <button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => { setSort((s) => ({ by, order: s.by === by && s.order === 'desc' ? 'asc' : 'desc' })); setPage(1) }}>
      {label}{sort.by === by && (sort.order === 'desc' ? <ArrowDown className="size-3.5" aria-label="highest first" /> : <ArrowUp className="size-3.5" aria-label="lowest first" />)}
    </button>
  )
  return (
    <>
      <PageHeader title="Influencers" text="Every profile found or uploaded, with its score, data source and age. A value that no source supplied is shown as unavailable." />
      <RunBanner campaignId={scope} here="/discovery" />
      <Card flush>
        <div className="flex flex-wrap gap-2 border-b border-line p-3">
          <Input aria-label="Search by name" placeholder="Search by name" className="w-44" value={filters.q} onChange={(e) => change({ q: e.target.value })} />
          <Select aria-label="Niche" className="w-auto" value={filters.niche} onChange={(e) => change({ niche: e.target.value })}><option value="">All niches</option>{options.data?.niches.map((n) => <option key={n}>{n}</option>)}</Select>
          <Select aria-label="Country" className="w-auto" value={filters.country} onChange={(e) => change({ country: e.target.value, city: '' })}><option value="">All countries</option>{options.data?.countries.map((n) => <option key={n}>{n}</option>)}</Select>
          <Select aria-label="City" className="w-auto" value={filters.city} onChange={(e) => change({ city: e.target.value })}><option value="">All cities</option>{options.data?.cities.filter((c) => !filters.country || options.data.city_country[c] === filters.country).map((n) => <option key={n}>{n}</option>)}</Select>
          <Input aria-label="Minimum followers" type="number" placeholder="Min followers" className="w-32" value={filters.min_followers} onChange={(e) => change({ min_followers: e.target.value })} />
          <Input aria-label="Maximum followers" type="number" placeholder="Max followers" className="w-32" value={filters.max_followers} onChange={(e) => change({ max_followers: e.target.value })} />
          <Input aria-label="Minimum engagement" type="number" step={0.1} placeholder="Min engagement %" className="w-40" value={filters.min_engagement} onChange={(e) => change({ min_engagement: e.target.value })} />
          <Input aria-label="Minimum score" type="number" placeholder="Min score" className="w-26" value={filters.min_score} onChange={(e) => change({ min_score: e.target.value })} />
          <Select aria-label="Recommendation" className="w-auto" value={filters.recommendation} onChange={(e) => change({ recommendation: e.target.value })}><option value="">All recommendations</option>{VERDICTS.map((n) => <option key={n}>{n}</option>)}</Select>
          <Select aria-label="Source" className="w-auto" value={filters.source} onChange={(e) => change({ source: e.target.value })}><option value="">All sources</option>{['csv', 'mock', 'meta', 'third_party'].map((n) => <option key={n} value={n}>{source(n)}</option>)}</Select>
          <Select aria-label="Stage" className="w-auto" value={filters.stage} onChange={(e) => change({ stage: e.target.value })}><option value="">All stages</option>{STAGES.map((n) => <option key={n} value={n}>{words(n)}</option>)}</Select>
          {active && <Button kind="quiet" onClick={() => change(START)}>Clear</Button>}
        </div>
        {people.error ? <Problem error={people.error} retry={people.refetch} /> : !people.data ? <Loading /> : !people.data.items.length ? (
          <Empty title={active ? 'Nobody matches these filters' : 'No influencers yet'} text={active ? 'Loosen or clear a filter.' : 'Start a search from a campaign brief, or upload a list of handles.'} />
        ) : (
          <Table label="Influencers" head={[...(waiting && canEdit ? ['Contact'] : []), head('Influencer', 'username'), head('Score', 'score'), 'Recommendation', 'Niche and location', head('Followers', 'followers'), head('Engagement', 'engagement'), 'Stage', head('Data', 'retrieved')]}>
            {people.data.items.map((p) => (
              <tr key={p.id} className={waiting && picked.has(p.id) ? 'bg-pine-50/60' : ''}>
                {waiting && canEdit && <td>{p.execution_id === waiting.id && p.stage === 'evaluated' && <input type="checkbox" className="mt-0.5 size-4 accent-pine-600" aria-label={`Contact ${p.username}`} checked={picked.has(p.id)} onChange={() => toggle(p.id)} />}</td>}
                <td><div className="flex items-center gap-1.5"><Link to={`/influencers/${p.influencer_id}`} className="font-medium hover:underline">@{p.username}</Link><a href={p.profile_url} target="_blank" rel="noreferrer noopener" aria-label={`Open ${p.username} on Instagram`} className="text-muted hover:text-ink"><ExternalLink className="size-3.5" /></a></div>
                  {p.is_simulated && <Simulated />}{!scope && <p className="text-[13px] text-muted">{p.campaign_name}</p>}</td>
                <td className="tabular-nums" title={p.reason ?? undefined}><span className="text-base font-semibold">{p.score ?? 'None'}</span>{p.confidence !== null && p.confidence < 100 && <p className="text-xs whitespace-nowrap text-muted">from {p.confidence}% of data</p>}</td>
                <td><Status value={p.recommendation} />{p.flags[0] && <p className="mt-1 max-w-60 text-[13px] text-muted">{p.flags[0]}</p>}{p.error && <p className="mt-1 max-w-60 text-[13px] text-[#a5301c]">{p.error}</p>}</td>
                <td className="min-w-34">{p.niche.join(', ') || <Missing />}<p className="text-[13px] text-muted">{[p.city, p.country].filter(Boolean).join(', ') || 'Location unavailable'}</p></td>
                <td className="tabular-nums">{p.followers === null ? <Missing /> : count(p.followers)}</td>
                <td className="tabular-nums">{p.engagement_rate === null ? <Missing /> : percent(p.engagement_rate)}</td>
                <td className="whitespace-nowrap">{words(p.stage)}</td>
                <td className="whitespace-nowrap">{source(p.source)}<p className="text-[13px] text-muted">{age(p.data_retrieved_at)}</p></td>
              </tr>
            ))}
          </Table>
        )}
        {people.data && <Pager page={page} size={50} total={people.data.total} onPage={setPage} />}
      </Card>
      {waiting && canEdit && (
        <div className="sticky bottom-4 z-10 mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg bg-pine-900 px-4 py-3 text-white shadow-lg">
          <p className="min-w-52 flex-1"><strong className="font-semibold">{plural(picked.size, 'influencer')} selected</strong> of {candidates.data?.total ?? 0} candidates. The best matches are selected for you.</p>
          <button className="text-white/80 underline-offset-2 hover:underline" onClick={() => setChoice({ run: waiting.id, ids: new Set() })}>Clear selection</button>
          <button className="text-white/80 underline-offset-2 hover:underline" onClick={() => setChoice(null)}>Use suggested</button>
          <button disabled={!picked.size || approve.isPending} onClick={() => approve.mutate(undefined)} className="h-9 rounded-md bg-gold px-3.5 font-semibold text-ink hover:brightness-105 disabled:opacity-50">Approve and write messages</button>
        </div>
      )}
    </>
  )
}
const Missing = () => <span className="text-muted">Unavailable</span>
