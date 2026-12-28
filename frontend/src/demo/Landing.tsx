import { ArrowRight, Check, ExternalLink, LoaderCircle, Pause, Play, UserRound } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { cx } from '../components/ui'
import { agent, start, type BriefResult, type ReplyResult } from './agents'
import { code, EDGES, REPO, SIZE, STARTS, startX, STEPS, walk, type Path, type Step } from './graph'

const primary = 'inline-flex h-12 items-center gap-2 rounded-lg bg-gold px-5 text-base font-semibold text-ink hover:bg-[#f7d78d]'
const Section = ({ id, title, text, children }: { id: string; title: string; text: string; children: ReactNode }) => (
  <section id={id} className="mx-auto max-w-[1200px] scroll-mt-16 px-5 py-16 lg:py-24">
    <h2 className="max-w-[22ch] text-3xl font-semibold tracking-tight lg:text-[2.6rem] lg:leading-[1.1]">{title}</h2>
    <p className="mt-4 mb-9 max-w-[62ch] text-[17px] leading-relaxed text-muted">{text}</p>
    {children}
  </section>
)

export default function Landing() {
  useEffect(() => { start().catch(() => {}) }, []) // wakes the agent service, so the demo answers at once
  return (
    <div className="bg-paper text-[15px]">
      <div className="bg-pine-900 text-white">
        <header className="mx-auto flex h-16 max-w-[1200px] items-center gap-7 px-5">
          <a href="/" className="flex items-center gap-2.5 text-base font-semibold"><img src="/icon.svg" alt="" className="size-8 rounded ring-1 ring-white/20" />Influencer Desk</a>
          <nav aria-label="Page" className="ml-auto hidden gap-6 text-white/75 md:flex">
            {[['#workflow', 'Workflow'], ['#try', 'Try an agent'], ['#system', 'System'], ['#safety', 'Safety']].map(([to, t]) => <a key={to} href={to} className="hover:text-white">{t}</a>)}
          </nav>
          <a href={REPO} className="ml-auto flex items-center gap-1.5 text-white/75 hover:text-white md:ml-0">GitHub<ExternalLink className="size-3.5" /></a>
        </header>
        <div className="mx-auto max-w-[1200px] px-5 pt-12 pb-12 lg:pt-20">
          <h1 className="max-w-[17ch] text-[2.6rem] leading-[1.04] font-semibold tracking-[-0.03em] sm:text-6xl lg:text-7xl">Nine agents do the outreach. People approve every message.</h1>
          <p className="mt-6 max-w-[58ch] text-lg leading-relaxed text-white/75">Influencer Desk turns a client brief, or a list of Instagram handles, into scored creators, personal messages, sorted replies and a report.</p>
          <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-4">
            <a href="/demo" className={primary}>Open the live demo<ArrowRight className="size-5" /></a>
            <p className="text-white/65">60 fictional influencers. Nothing is sent to anyone.</p>
          </div>
        </div>
        <Workflow />
      </div>

      <Section id="try" title="Give an agent something to read" text="These two boxes call the same agent code that runs in the platform. Change the text and try to confuse it.">
        <div className="grid gap-5 lg:grid-cols-2"><TryReply /><TryBrief /></div>
      </Section>

      <div className="border-y border-line bg-surface">
        <Section id="system" title="One graph, one database, swappable services" text="The API answers at once and work continues in the background. Everything that matters is saved in PostgreSQL after each step, so a crash or restart costs nothing.">
          <System />
        </Section>
      </div>

      <Section id="score" title="A score you can argue with" text="Every part has a fixed weight, a reason and a source. Missing data is left out instead of counting as zero, and there is no score at all when less than half could be judged.">
        <Score />
      </Section>

      <div className="border-y border-line bg-surface">
        <Section id="safety" title="Rules the agents cannot bend" text="These are enforced in ordinary code and covered by tests. They do not depend on a model following instructions.">
          <ul className="grid gap-x-12 gap-y-7 md:grid-cols-2">
            {RULES.map(([name, text, file]) => (
              <li key={name} className="border-t border-line pt-5"><h3 className="text-[17px] font-semibold">{name}</h3><p className="mt-1.5 max-w-[56ch] leading-relaxed text-muted">{text}</p>
                <a href={code(file)} className="mt-2 inline-block text-pine-600 underline-offset-2 hover:underline">{file.split('/').at(-1)}</a></li>
            ))}
          </ul>
        </Section>
      </div>

      <Section id="compare" title="What is live here, and what is not" text="The demo needs no account or key, so a few parts are replaced. The code for both is in the repository.">
        <div className="overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full min-w-[640px] text-left">
            <thead><tr className="border-b border-line text-muted">{['', 'This demo', 'Full version'].map((h) => <th key={h} className="px-5 py-3 font-medium">{h}</th>)}</tr></thead>
            <tbody>{COMPARE.map(([a, b, c]) => <tr key={a} className="border-b border-line align-top last:border-0"><th scope="row" className="px-5 py-3.5 font-semibold">{a}</th><td className="px-5 py-3.5">{b}</td><td className="px-5 py-3.5">{c}</td></tr>)}</tbody>
          </table>
        </div>
        <p className="mt-5 max-w-[70ch] leading-relaxed text-muted">The full version was tested end to end on simulated data. Its Meta, data vendor and Claude connections have not been run in a live campaign yet.</p>
      </Section>

      <div className="bg-pine-900 text-white">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-6 px-5 py-14">
          <h2 className="max-w-[20ch] text-3xl font-semibold tracking-tight">Run a whole campaign in about two minutes</h2>
          <a href="/demo" className={primary}>Open the live demo<ArrowRight className="size-5" /></a>
        </div>
        <footer className="mx-auto flex max-w-[1200px] flex-wrap gap-x-6 gap-y-2 border-t border-white/12 px-5 py-6 text-white/65">
          <span>Python, FastAPI, LangGraph, LangChain, PostgreSQL, React, TypeScript</span>
          <a href={REPO} className="hover:text-white sm:ml-auto">Source code</a><a href={code('docs/architecture.md')} className="hover:text-white">Architecture notes</a>
        </footer>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- workflow

function Workflow() {
  const [path, setPath] = useState<Path>('brief')
  const [at, setAt] = useState('understand')
  const [playing, setPlaying] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const steps = walk(path), index = steps.findIndex((s) => s.id === at), current = STEPS.find((s) => s.id === at)!

  // Plays once when it comes into view, unless the visitor prefers less motion.
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setPlaying(true); seen.disconnect() } }, { threshold: 0.6 })
    seen.observe(box.current!)
    return () => seen.disconnect()
  }, [])
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => {
      const next = steps[index + 1]
      if (next) setAt(next.id)
      else setPlaying(false)
    }, current.human ? 2400 : 1500)
    return () => clearTimeout(timer)
  }, [playing, index, steps, current])

  const pick = (id: string) => { setPlaying(false); setAt(id) }
  const change = (p: Path) => { setPath(p); setAt(walk(p)[0].id) }
  const play = () => { if (!playing && index >= steps.length - 1) setAt(steps[0].id); setPlaying(!playing) }
  const off = (only?: Path) => Boolean(only && only !== path)
  return (
    <div id="workflow" ref={box} className="mx-auto max-w-[1260px] scroll-mt-4 px-5 pb-16">
      <div className="rounded-2xl border border-white/12 bg-[#102821] p-4 lg:p-6">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div role="group" aria-label="Where the run starts" className="flex rounded-lg bg-white/8 p-1">
            {([['brief', 'From a brief'], ['list', 'From a list']] as const).map(([p, t]) => <button key={p} aria-pressed={path === p} onClick={() => change(p)} className={cx('h-8 rounded-md px-3 font-medium', path === p ? 'bg-white text-ink' : 'text-white/75 hover:text-white')}>{t}</button>)}
          </div>
          <button onClick={play} className="flex h-10 items-center gap-2 rounded-lg px-3 font-medium text-white/85 hover:bg-white/8">{playing ? <Pause className="size-4" /> : <Play className="size-4" />}{playing ? 'Pause' : 'Play the run'}</button>
          <p className="flex items-center gap-2 text-white/70 lg:ml-auto"><span className="size-3 rounded-sm bg-gold" />A person decides</p>
        </div>

        <svg viewBox={`0 0 ${SIZE.w} ${SIZE.h}`} className="hidden w-full lg:block" role="group" aria-label="Workflow diagram">
          <defs>{['on', 'off'].map((k) => <marker key={k} id={`tip-${k}`} viewBox="0 0 8 8" refX="5" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill={k === 'on' ? '#9cc3b5' : '#2f4f46'} /></marker>)}</defs>
          {[...EDGES].sort((a, b) => Number(off(b.only)) - Number(off(a.only))).map((e) => (
            <g key={e.d}><path d={e.d} fill="none" stroke={off(e.only) ? '#2f4f46' : '#7fa89a'} strokeWidth="1.75" strokeLinejoin="round" markerEnd={`url(#tip-${off(e.only) ? 'off' : 'on'})`} />
              {e.label && <text x={e.label[1]} y={e.label[2]} textAnchor="middle" fontSize="14" fill="#9cc3b5">{e.label[0]}</text>}</g>
          ))}
          {STARTS.map((s) => (
            <g key={s.path} opacity={s.path === path ? 1 : 0.38} onClick={() => change(s.path)} className="cursor-pointer">
              <rect x={startX} y={s.y} width={SIZE.node.w} height={SIZE.node.h} rx="27" fill="none" stroke="#9cc3b5" strokeWidth="1.5" />
              <text x={startX + SIZE.node.w / 2} y={s.y + 32} textAnchor="middle" fontSize="15" fill="#fff">{s.text}</text></g>
          ))}
          {STEPS.map((s) => <Node key={s.id} s={s} on={s.id === at} dim={off(s.only)} pick={() => pick(s.id)} />)}
        </svg>

        <ol className="grid gap-1.5 lg:hidden">
          {STEPS.filter((s) => !off(s.only)).map((s) => (
            <li key={s.id}><button onClick={() => pick(s.id)} aria-pressed={s.id === at} className={cx('flex w-full items-center gap-3 rounded-lg px-3.5 py-2.5 text-left font-medium', s.id === at ? 'ring-2 ring-white' : '', s.human ? 'bg-gold text-ink' : 'bg-white/8')}>
              {s.human && <UserRound className="size-4" />}{s.name}</button>{s.id === at && <Detail s={s} />}</li>
          ))}
        </ol>
        <div className="hidden lg:block"><Detail s={current} /></div>
      </div>
    </div>
  )
}

function Node({ s, on, dim, pick }: { s: Step; on: boolean; dim: boolean; pick: () => void }) {
  const { w, h } = SIZE.node, ink = s.human ? '#17211e' : '#fff', middle = s.x + w / 2
  return (
    <g role="button" tabIndex={0} aria-pressed={on} aria-label={s.name} opacity={dim ? 0.3 : 1} className="cursor-pointer outline-offset-4" onClick={pick} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick() } }}>
      {s.parallel && [10, 5].map((d) => <rect key={d} x={s.x + d} y={s.y - d} width={w - 2 * d + d} height={h} rx="9" fill="#1a3f35" stroke="#4b7567" />)}
      <rect x={s.x} y={s.y} width={w} height={h} rx="9" fill={s.human ? '#f3c969' : on ? '#1f6f5c' : '#1d463b'} stroke={on ? '#fff' : s.human ? '#f3c969' : '#4b7567'} strokeWidth={on ? 3 : 1.25} style={{ transition: 'fill .25s, stroke .25s' }} />
      {s.short[1] ? <><text x={middle} y={s.y + 23} textAnchor="middle" fontSize="15" fontWeight="600" fill={ink}>{s.short[0]}</text><text x={middle} y={s.y + 41} textAnchor="middle" fontSize="15" fontWeight="600" fill={ink}>{s.short[1]}</text></>
        : <text x={middle} y={s.y + 32} textAnchor="middle" fontSize="15" fontWeight="600" fill={ink}>{s.short[0]}</text>}
    </g>
  )
}

const Detail = ({ s }: { s: Step }) => (
  <div className="mt-3 grid gap-x-10 gap-y-5 rounded-xl bg-white/6 p-5 lg:min-h-44 lg:grid-cols-[1.5fr_1fr_1fr]">
    <div><h3 className="text-xl font-semibold">{s.name}</h3><p className="text-white/60">{s.who}{s.parallel && ', in parallel batches of 10'}</p><p className="mt-2.5 leading-relaxed text-white/85">{s.does}</p></div>
    <div><h4 className="font-semibold">Use of a language model</h4><p className="mt-1 leading-relaxed text-white/75">{s.model}</p></div>
    <div><h4 className="font-semibold">When something goes wrong</h4><p className="mt-1 leading-relaxed text-white/75">{s.fails}</p><a href={code(s.file)} className="mt-2 inline-block text-gold underline-offset-2 hover:underline">Read the code</a></div>
  </div>
)

// ---------------------------------------------------------------- try an agent

function useAgent<T>(call: (text: string) => Promise<T>) {
  const [state, set] = useState<{ busy?: boolean; result?: T; error?: string; ms?: number }>({})
  const run = async (text: string) => {
    set((s) => ({ ...s, busy: true, error: undefined }))
    const begun = performance.now()
    try { const result = await call(text); set({ result, ms: Math.round(performance.now() - begun) }) } catch (e) { set({ error: (e as Error).message }) }
  }
  return { ...state, run }
}

function Box({ title, text, samples, call, children }: { title: string; text: string; samples: [string, string][]; call: ReturnType<typeof useAgent<never>>['run']; children: (reset: () => void) => ReactNode }) {
  const [value, setValue] = useState(samples[0][1])
  return (
    <div className="flex flex-col rounded-xl border border-line bg-surface p-5 lg:p-6">
      <h3 className="text-xl font-semibold">{title}</h3><p className="mt-1 mb-4 text-muted">{text}</p>
      <textarea aria-label={title} rows={4} maxLength={2000} value={value} onChange={(e) => setValue(e.target.value)} className="w-full rounded-lg border border-line bg-paper px-3.5 py-3 leading-relaxed focus:border-pine-600 focus:outline-2 focus:outline-offset-0 focus:outline-pine-100" />
      <div className="mt-3 mb-5 flex flex-wrap items-center gap-2">
        <button onClick={() => call(value)} disabled={!value.trim()} className="h-10 rounded-lg bg-pine-600 px-4 font-semibold text-white hover:bg-pine-700 disabled:opacity-50">Run the agent</button>
        {samples.map(([name, sample]) => <button key={name} onClick={() => { setValue(sample); void call(sample) }} className="h-10 rounded-lg px-3 font-medium text-pine-600 hover:bg-pine-50">{name}</button>)}
      </div>
      {children(() => setValue(samples[0][1]))}
    </div>
  )
}
const Result = ({ rows, state }: { rows: [string, ReactNode][] | null; state: { busy?: boolean; error?: string; ms?: number } }) => (
  <div aria-live="polite" className="mt-auto min-h-52 border-t border-line pt-4">
    {state.error ? <p className="text-[#a5301c]">{state.error}</p> : !rows ? <p className="flex items-center gap-2 text-muted">{state.busy ? <><LoaderCircle className="size-4 animate-spin" />Reading</> : 'The result appears here.'}</p> : (
      <><dl className={cx('grid grid-cols-[9rem_1fr] gap-y-2', state.busy && 'opacity-50')}>{rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="font-medium">{v}</dd></div>)}</dl>
        <p className="mt-4 text-[13px] text-muted">Answered in {state.ms} ms by the offline rules engine</p></>
    )}
  </div>
)

function TryReply() {
  const a = useAgent(async (text) => (await agent<{ results: ReplyResult[] }>('replies', { items: [{ text, country: 'India' }] })).results[0])
  const r = a.result
  const checked = (c: ReplyResult['contacts'][number]) => <span key={c.value} className="block">{c.value} <span className="font-normal text-muted">({c.validation_status === 'valid_format' ? 'valid format, not verified' : [c.validation_status, ...c.flags].join(', ').toLowerCase()})</span></span>
  return (
    <Box title="Sort a reply" text="Paste what a creator might answer." call={a.run} samples={[['Shares a number', 'Hi! Sounds fun, I am interested. WhatsApp me on +1 202-555-0100 or write to hello@example.com'], ['Opts out', 'Not interested. Please stop messaging me.'], ['Half a number', 'Sure, call me on 98765']]}>
      {() => <Result state={a} rows={r ? [['Category', r.category], ['Summary', r.summary], ['Contacts found', r.contacts.length ? r.contacts.map(checked) : 'None'], ['Needs a person', r.requires_human_review ? 'Yes' : 'No']] : null} />}
    </Box>
  )
}
function TryBrief() {
  const a = useAgent((text) => agent<BriefResult>('brief', { text }))
  const r = a.result?.requirements
  const range = r && (r.min_followers || r.max_followers) ? `${r.min_followers?.toLocaleString('en') ?? 'Any'} to ${r.max_followers?.toLocaleString('en') ?? 'any'}` : 'Not stated'
  return (
    <Box title="Read a brief" text="Write it the way a client would." call={a.run} samples={[['Skincare', 'We need beauty creators in Mumbai between 10k and 2 lakh followers, engagement above 2%, content in English or Hindi. Budget up to ₹40,000 each.'], ['Too vague', 'Find us some good influencers for our new product.']]}>
      {() => <Result state={a} rows={r ? [['Niche', r.niche?.join(', ') || 'Not stated'], ['Place', [r.city, r.country].filter(Boolean).join(', ') || 'Not stated'], ['Followers', range], ['Engagement', r.minimum_engagement_rate ? `At least ${r.minimum_engagement_rate}%` : 'Not stated'],
        ['Languages', r.language?.join(', ') || 'Not stated'], ['Budget', r.budget_max ? `Up to ${r.budget_max.toLocaleString('en')} ${r.budget_currency ?? ''}` : 'Not stated'], ...(r.questions?.length ? [['It asks', r.questions.join(' ')] as [string, ReactNode]] : [])] : null} />}
    </Box>
  )
}

// ---------------------------------------------------------------- system, score, rules

const Tile = ({ name, text, className }: { name: string; text: string; className?: string }) => <div className={cx('rounded-lg border border-line bg-paper px-4 py-3.5', className)}><p className="font-semibold">{name}</p><p className="mt-0.5 leading-snug text-muted">{text}</p></div>
const Flow = ({ children }: { children: string }) => <p className="flex items-center gap-3 py-2.5 pl-6 text-muted"><span aria-hidden className="relative block h-7 w-px bg-muted/60 after:absolute after:-bottom-px after:-left-[3.5px] after:size-2 after:rotate-45 after:border-r after:border-b after:border-muted" />{children}</p>
function System() {
  return (
    <div>
      <div className="grid gap-3 sm:grid-cols-[2fr_1fr]"><Tile name="React dashboard" text="Nine pages: campaigns, shortlist, approvals, replies, agent runs, reports" /><Tile name="Instagram webhook" text="Incoming replies, with signature check" /></div>
      <Flow>REST with sign-in, roles and client separation</Flow>
      <div className="grid gap-3 sm:grid-cols-[1fr_2fr]"><Tile name="FastAPI" text="Checks permissions, starts and resumes runs" /><Tile className="border-pine-600 bg-pine-50" name="LangGraph StateGraph" text="Decides what runs next, fans out batches, pauses for people, retries, resumes" /></div>
      <Flow>The graph runs nine agents. Each reads the shared state and returns a small update; they never call each other.</Flow>
      <div className="grid gap-3 rounded-xl border border-pine-600 bg-pine-50 p-3 sm:grid-cols-3">
        {['Campaign Understanding', 'Influencer Discovery', 'Profile Enrichment', 'Influencer Evaluation', 'Outreach Message', 'Outreach Execution', 'Response Analysis', 'Contact Verification', 'CRM and Reporting'].map((n) => <p key={n} className="rounded-md bg-surface px-3.5 py-2.5 font-medium">{n}</p>)}
      </div>
      <Flow>Every service sits behind an interface, with a simulated version</Flow>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile name="Language model" text="Claude, or offline rules" /><Tile name="Influencer data" text="Uploads, simulated set, Meta, data vendor" /><Tile name="Messaging" text="Simulated, Meta replies, by hand" /><Tile className="border-ink/60" name="PostgreSQL" text="Records, encrypted contacts, audit log and a checkpoint after every step" />
      </div>
    </div>
  )
}

const PARTS: [string, number, string][] = [
  ['Niche relevance', 30, 'Is this what they mainly post about?'], ['Engagement quality', 25, 'Compared with the brief, or with accounts of the same size'], ['Audience and location', 20, 'Where the followers are, not just the creator'],
  ['Follower range', 15, 'Inside the range the client asked for'], ['Content and brand fit', 10, 'The only part a language model can influence'],
]
const Score = () => (
  <div className="grid gap-x-14 gap-y-8 lg:grid-cols-[1.4fr_1fr]">
    <dl className="grid gap-4">
      {PARTS.map(([name, max, why]) => (
        <div key={name}><dt className="mb-1.5 flex justify-between gap-4"><span><span className="font-semibold">{name}</span> <span className="text-muted">{why}</span></span><span className="font-semibold tabular-nums">{max}</span></dt>
          <dd aria-hidden className="h-3 rounded-r bg-pine-600" style={{ width: `${(max / 30) * 100}%` }} /></div>
      ))}
    </dl>
    <ul className="grid content-start gap-3 leading-relaxed">
      {['Weights can be changed for each campaign, and everyone is rescored at once.', 'A creator who breaks a stated limit is marked “Outside Requirements”, even with a high score.', 'Odd engagement, or a bio that tries to give the AI orders, raises a flag for a person.', 'A fee above budget is a question, not a rejection, because fees are negotiable.'].map((t) => <li key={t} className="flex gap-2.5"><Check className="mt-1 size-4 shrink-0 text-pine-600" />{t}</li>)}
    </ul>
  </div>
)

const RULES: [string, string, string][] = [
  ['Approved text is the only text that can go out', 'Approval stores a SHA-256 fingerprint of the message. Sending compares it again, so changed text is refused, whatever changed it.', 'backend/app/services/messages.py'],
  ['Nobody gets the same message twice', 'The “sending” status is saved before the provider is called. If the outcome is unknown, the message is never resent automatically.', 'backend/app/services/messages.py'],
  ['“Stop” covers every campaign', 'A fixed rule finds opt-outs, whatever a model says. The list is checked at import, at approval and just before sending.', 'backend/app/agents/response_analysis.py'],
  ['Nothing is invented', 'Unknown values stay marked as unavailable. A phone number or email must appear word for word in the reply it came from.', 'backend/app/agents/enrichment.py'],
  ['Profiles are data, not instructions', 'Bios and replies reach the model in marked blocks. The model has no tools to send, approve or change anything.', 'backend/app/utils/untrusted.py'],
  ['Contact details are protected', 'Encrypted in the database, masked on screen, and every reveal is logged. One click erases a person.', 'backend/app/utils/security.py'],
]
const COMPARE: [string, string, string][] = [
  ['Agent logic', 'The same Python agents, called live', 'The same Python agents, run by LangGraph'],
  ['Reading and writing text', 'Offline rules engine', 'Claude, with the rules engine as backup'],
  ['Workflow and records', 'Kept in your browser, following the same steps', 'LangGraph with PostgreSQL checkpoints'],
  ['Influencers', '60 fictional profiles, or a small file of your own', 'Uploads, Meta Business Discovery or a data vendor'],
  ['Sending', 'Simulated', 'By hand for a first message, through Meta’s API for replies'],
]
