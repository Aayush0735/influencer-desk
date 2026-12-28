import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, token } from '../services/api'
import type { Campaign, Session } from '../services/types'

interface Value extends Session { canEdit: boolean; isAdmin: boolean; signOut: () => void; campaignId: number | null; setCampaignId: (id: number | null) => void }
const Context = createContext<Value | null>(null)
const KEY = 'influencer-desk-campaign'

export function useSession() {
  const value = useContext(Context)
  if (!value) throw new Error('useSession must be used after sign-in')
  return value
}

export function SessionProvider({ children, login }: { children: ReactNode; login: ReactNode }) {
  const client = useQueryClient()
  const [signedIn, setSignedIn] = useState(() => Boolean(token.get()))
  const [campaignId, setCampaign] = useState<number | null>(() => Number(localStorage.getItem(KEY)) || null)
  const { data } = useQuery({ queryKey: ['me'], queryFn: () => api.get<Session>('/auth/me'), enabled: signedIn, staleTime: Infinity })

  useEffect(() => {
    const out = () => { setSignedIn(false); client.clear() }
    const into = () => setSignedIn(true)
    window.addEventListener('signed-out', out)
    window.addEventListener('signed-in', into)
    return () => { window.removeEventListener('signed-out', out); window.removeEventListener('signed-in', into) }
  }, [client])

  const value = useMemo(() => data && {
    ...data, canEdit: data.user.role !== 'viewer', isAdmin: data.user.role === 'admin', campaignId,
    setCampaignId: (id: number | null) => {
      setCampaign(id)
      if (id) localStorage.setItem(KEY, String(id))
      else localStorage.removeItem(KEY)
    },
    signOut: () => { token.clear(); window.dispatchEvent(new Event('signed-out')) },
  }, [data, campaignId])

  if (!signedIn) return login
  if (!value) return <div className="grid min-h-screen place-items-center text-muted">Loading…</div>
  return <Context value={value}>{children}</Context>
}

/** All campaigns, plus the one chosen in the top bar. A campaign that no longer exists counts as none. */
export function useCampaigns() {
  const { campaignId } = useSession()
  const query = useQuery({ queryKey: ['campaigns'], queryFn: () => api.get<Campaign[]>('/campaigns') })
  const current = query.data?.find((c) => c.id === campaignId) ?? null
  return { campaigns: query.data ?? [], current, scope: query.data && !current ? null : campaignId, loading: query.isPending }
}
