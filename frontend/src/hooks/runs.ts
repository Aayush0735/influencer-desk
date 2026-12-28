import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api } from '../services/api'
import type { Run, RunDetail } from '../services/types'

export const isBusy = (r?: { status: string } | null) => r?.status === 'running' || r?.status === 'queued'

/** Runs of one campaign (or all), polled quickly while something is running and slowly otherwise. */
export function useRuns(campaignId: number | null) {
  const client = useQueryClient()
  const query = useQuery({
    queryKey: ['runs', campaignId], queryFn: () => api.get<Run[]>('/executions', { campaign_id: campaignId }),
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 1000 : 10_000),
  })
  // When a run changes state, everything on screen may have changed with it.
  const signature = query.data?.map((r) => `${r.id}${r.status}`).join()
  const previous = useRef(signature)
  useEffect(() => {
    if (signature !== undefined && previous.current !== undefined && previous.current !== signature) {
      client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'runs' && q.queryKey[0] !== 'me' })
    }
    previous.current = signature
  }, [signature, client])
  return query
}

export const useRun = (id: string | null) =>
  useQuery({
    queryKey: ['run', id], queryFn: () => api.get<RunDetail>(`/executions/${id}`), enabled: Boolean(id),
    refetchInterval: (q) => (isBusy(q.state.data) ? 1000 : 10_000),
  })
