import { Activity, BarChart3, FileUp, LayoutDashboard, LogOut, Megaphone, Menu, MessageSquareReply, Search, Send, Settings, X } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useCampaigns, useSession } from '../hooks/session'
import { DEMO } from '../services/api'
import { words } from '../services/format'
import { cx, Select } from './ui'

const DemoGuide = lazy(() => import('../demo/DemoGuide'))
const NAV = [
  { group: 'Plan', items: [['/', 'Overview', LayoutDashboard], ['/campaigns', 'Campaigns', Megaphone]] },
  { group: 'Find', items: [['/discovery', 'Influencers', Search], ['/upload', 'Upload a list', FileUp]] },
  { group: 'Reach', items: [['/outreach', 'Outreach', Send], ['/responses', 'Replies and contacts', MessageSquareReply]] },
  { group: 'Track', items: [['/monitor', 'Agent runs', Activity], ['/reports', 'Reports', BarChart3], ['/settings', 'Settings', Settings]] },
] as const

export default function Layout() {
  const { user, ai_live, signOut, campaignId, setCampaignId } = useSession()
  const { campaigns, current } = useCampaigns()
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  return (
    <div className="min-h-screen lg:pl-56">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:m-2 focus:rounded focus:bg-surface focus:p-2">Skip to content</a>
      <aside className={cx('fixed inset-y-0 left-0 z-40 flex w-56 flex-col bg-pine-900 text-white transition-[translate,visibility] lg:visible lg:translate-x-0', open ? 'translate-x-0' : 'invisible -translate-x-full')}>
        <div className="flex h-14 items-center justify-between px-4">
          <Link to="/" className="flex items-center gap-2.5 font-semibold"><img src="/icon.svg" alt="" className="size-7 rounded ring-1 ring-white/20" />Influencer Desk</Link>
          <button aria-label="Close menu" className="lg:hidden" onClick={() => setOpen(false)}><X className="size-5" /></button>
        </div>
        <nav className="flex-1 overflow-y-auto px-2.5 py-2" onClick={() => setOpen(false)}>
          {NAV.map(({ group, items }) => (
            <div key={group} className="mb-4">
              <p className="px-2.5 pb-1 text-xs text-white/55">{group}</p>
              {items.map(([to, label, Icon]) => (
                <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => cx('flex h-9 items-center gap-2.5 rounded-md px-2.5', isActive ? 'bg-white/14 font-medium' : 'text-white/80 hover:bg-white/8 hover:text-white')}>
                  <Icon className="size-4" />{label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="border-t border-white/12 p-3.5">
          <p className="truncate font-medium">{user.full_name || user.email}</p>
          <div className="flex items-center justify-between text-white/65"><span>{words(user.role)}</span>
            <button onClick={signOut} className="flex items-center gap-1.5 hover:text-white"><LogOut className="size-3.5" />Sign out</button></div>
        </div>
      </aside>
      {open && <button aria-label="Close menu" className="fixed inset-0 z-30 bg-ink/40 lg:hidden" onClick={() => setOpen(false)} />}
      <div className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-surface px-4 lg:px-7">
        <button aria-label="Open menu" className="lg:hidden" onClick={() => setOpen(true)}><Menu className="size-5" /></button>
        <label className="flex min-w-0 items-center gap-2"><span className="hidden text-muted sm:inline">Campaign</span>
          <Select value={current ? String(campaignId) : ''} onChange={(e) => setCampaignId(Number(e.target.value) || null)} className="max-w-72 font-medium">
            <option value="">All campaigns</option>
            {campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        </label>
        <Link to="/settings" className="ml-auto flex items-center gap-1.5 text-[13px] whitespace-nowrap text-muted hover:text-ink">
          <span className={cx('size-2 rounded-full', ai_live ? 'bg-[#0aac23]' : 'bg-gold')} /><span className="hidden sm:inline">{ai_live ? 'Claude connected' : 'Offline rules engine'}</span><span className="sm:hidden">{ai_live ? 'Claude' : 'Offline'}</span>
        </Link>
      </div>
      {DEMO && <Suspense><DemoGuide /></Suspense>}
      <main id="main" key={pathname.split('/')[1]} className="mx-auto max-w-[1360px] px-4 py-6 lg:px-7"><Outlet /></main>
    </div>
  )
}
