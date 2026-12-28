import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CircleAlert, X } from 'lucide-react'
import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'

interface Note { id: number; text: string; bad: boolean }
const Notify = createContext<(text: string, bad?: boolean) => void>(() => {})
export const useNotify = () => useContext(Notify)

export function NotifyProvider({ children }: { children: ReactNode }) {
  const [notes, setNotes] = useState<Note[]>([])
  const drop = useCallback((id: number) => setNotes((n) => n.filter((x) => x.id !== id)), [])
  const add = useCallback((text: string, bad = false) => {
    const id = Date.now() + Math.random()
    setNotes((n) => [...n.slice(-2), { id, text, bad }])
    setTimeout(() => drop(id), bad ? 9000 : 4500)
  }, [drop])
  return (
    <Notify value={add}>
      {children}
      <div className="fixed top-1.5 right-4 z-50 grid w-88 max-w-[calc(100vw-2rem)] gap-2" role="status" aria-live="polite">
        {notes.map((n) => (
          <div key={n.id} className="flex items-start gap-2.5 rounded-lg bg-ink px-3.5 py-3 text-white shadow-lg">
            {n.bad ? <CircleAlert className="mt-0.5 size-4 shrink-0 text-[#ff9d8a]" /> : <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[#7fd6b4]" />}
            <p className="min-w-0 flex-1 wrap-break-word">{n.text}</p>
            <button onClick={() => drop(n.id)} aria-label="Dismiss" className="opacity-70 hover:opacity-100"><X className="size-4" /></button>
          </div>
        ))}
      </div>
    </Notify>
  )
}

/** A change on the server: reports the outcome and refreshes what is on screen. */
export function useAction<A, R>(fn: (args: A) => Promise<R>, options: { done?: string | ((r: R, a: A) => string | undefined); after?: (r: R, a: A) => void } = {}) {
  const client = useQueryClient()
  const notify = useNotify()
  return useMutation({
    mutationFn: fn,
    onSuccess: (result, args) => {
      const text = typeof options.done === 'function' ? options.done(result, args) : options.done
      if (text) notify(text)
      client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'me' })
      options.after?.(result, args)
    },
    onError: (error: Error) => notify(error.message, true),
  })
}
