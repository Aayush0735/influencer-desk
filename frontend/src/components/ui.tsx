import { AlertTriangle, CheckCircle2, CircleDashed, FlaskConical, Info, LoaderCircle, X, XCircle } from 'lucide-react'
import { useEffect, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { tone as toneOf, words } from '../services/format'

const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(' ')

type Kind = 'primary' | 'secondary' | 'quiet' | 'danger'
const KINDS: Record<Kind, string> = {
  primary: 'bg-pine-600 text-white hover:bg-pine-700', secondary: 'border border-line bg-surface hover:border-muted/50 hover:bg-paper',
  quiet: 'text-muted hover:bg-ink/5 hover:text-ink', danger: 'border border-[#e6c4bd] bg-surface text-[#a5301c] hover:bg-[#fdf1ee]',
}
export function Button({ kind = 'secondary', small, busy, children, className, disabled, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: Kind; small?: boolean; busy?: boolean }) {
  return (
    <button type="button" disabled={disabled || busy} {...rest}
      className={cx('inline-flex items-center justify-center gap-1.5 rounded-md font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0',
        small ? 'h-8 px-2.5 text-[13px]' : 'h-9 px-3.5', KINDS[kind], className)}>
      {busy && <LoaderCircle className="animate-spin" />}{children}
    </button>
  )
}

const FIELD = 'rounded-md border border-line bg-surface px-2.5 placeholder:text-muted/70 hover:border-muted/50 focus:border-pine-600 focus:outline-2 focus:outline-offset-0 focus:outline-pine-100 disabled:bg-paper'
/** Full width and standard height unless the caller sets its own. */
const size = (className?: string, height = 'h-9') => cx(!/(^|\s)w-/.test(className ?? '') && 'w-full', !/(^|\s)h-/.test(className ?? '') && height)
export const Input = ({ className, ...p }: InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(FIELD, size(className), className)} />
export const Textarea = ({ className, ...p }: TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={cx(FIELD, 'py-2 leading-relaxed', size(className, ''), className)} />
export const Select = ({ className, ...p }: SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(FIELD, 'pr-7', size(className), className)} />
export function Field({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={cx('block', className)}>
      <span className="mb-1 block font-medium">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[13px] text-muted">{hint}</span>}
    </label>
  )
}
export function Chips({ label, options, value, onChange }: { label: string; options: string[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <fieldset>
      <legend className="mb-1.5 font-medium">{label}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => {
          const on = value.includes(o)
          return (
            <button key={o} type="button" aria-pressed={on} onClick={() => onChange(on ? value.filter((v) => v !== o) : [...value, o])}
              className={cx('h-8 rounded-full border px-3 text-[13px]', on ? 'border-pine-600 bg-pine-600 text-white' : 'border-line bg-surface hover:border-muted/60')}>{o}</button>
          )
        })}
      </div>
    </fieldset>
  )
}

const TONES = {
  good: ['bg-[#e4f3ec] text-[#14604a]', CheckCircle2], warn: ['bg-[#fdf2d6] text-[#7a5200]', AlertTriangle], bad: ['bg-[#fce9e4] text-[#a5301c]', XCircle],
  info: ['bg-[#e4eefb] text-[#1d5196]', Info], plain: ['bg-ink/6 text-muted', CircleDashed],
} as const
export function Badge({ children, tone = 'plain', icon = true }: { children: ReactNode; tone?: keyof typeof TONES; icon?: boolean }) {
  const [style, Icon] = TONES[tone]
  return <span className={cx('inline-flex h-6 items-center gap-1 rounded-full px-2 text-xs font-medium whitespace-nowrap', style)}>{icon && <Icon className="size-3.5" />}{children}</span>
}
export const Status = ({ value }: { value: string | null | undefined }) => (value ? <Badge tone={toneOf(value)}>{words(value)}</Badge> : <span className="text-muted">None</span>)
export const Simulated = () => (
  <span title="Fictional demo record. Nobody is contacted." className="inline-flex h-5 items-center gap-1 rounded border border-dashed border-muted/50 px-1.5 text-[11px] font-medium text-muted">
    <FlaskConical className="size-3" />Simulated
  </span>
)

export function PageHeader({ title, text, actions }: { title: string; text?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0"><h1 className="text-[22px] leading-tight font-semibold">{title}</h1>{text && <p className="mt-1 max-w-[68ch] text-muted">{text}</p>}</div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  )
}
export function Card({ title, actions, children, className, flush }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={cx('min-w-0 rounded-lg border border-line bg-surface', className)}>
      {title && <div className="flex min-h-12 flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2"><h2 className="font-semibold">{title}</h2>{actions}</div>}
      <div className={flush ? '' : 'p-4'}>{children}</div>
    </section>
  )
}
export function Table({ head, children, label }: { head: ReactNode[]; children: ReactNode; label: string }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={label}>
      <table className="w-full text-left [&_td]:border-t [&_td]:border-line [&_td]:px-3 [&_td]:py-2.5 [&_td]:align-top [&_td:first-child]:pl-4 [&_th]:px-3 [&_th]:py-2 [&_th]:text-[13px] [&_th]:font-medium [&_th]:whitespace-nowrap [&_th]:text-muted [&_th:first-child]:pl-4">
        <thead><tr>{head.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
export function Empty({ title, text, children }: { title: string; text?: ReactNode; children?: ReactNode }) {
  return <div className="px-6 py-12 text-center"><p className="font-semibold">{title}</p>{text && <p className="mx-auto mt-1 max-w-[52ch] text-muted">{text}</p>}{children && <div className="mt-4 flex flex-wrap justify-center gap-2">{children}</div>}</div>
}
export const Loading = () => <div className="flex items-center justify-center gap-2 py-14 text-muted"><LoaderCircle className="size-4 animate-spin" />Loading</div>
export function Problem({ error, retry }: { error: Error; retry?: () => void }) {
  return <Empty title="This could not be loaded" text={error.message}>{retry && <Button onClick={retry}>Try again</Button>}</Empty>
}
export function Bar({ value, max, label }: { value: number; max: number; label?: string }) {
  const share = max ? Math.min(100, (value / max) * 100) : 0
  return <div role="progressbar" aria-label={label} aria-valuenow={Math.round(share)} aria-valuemin={0} aria-valuemax={100} className="h-1.5 overflow-hidden rounded-full bg-pine-100"><div className="h-full rounded-full bg-pine-600 transition-[width]" style={{ width: `${share}%` }} /></div>
}
/** Horizontal bars for one measure across named groups. The value is printed beside every bar. */
export function BarList({ rows, title, share }: { rows: { label: string; value: number; note?: string }[]; title: string; share?: number }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul aria-label={title} className="grid gap-1">
      {rows.map((r) => (
        <li key={r.label} title={`${r.label}: ${r.value}${share ? ` (${Math.round((r.value / share) * 100)}%)` : ''}${r.note ? `. ${r.note}` : ''}`}
          className="grid grid-cols-[minmax(7.5rem,11rem)_1fr_3rem] items-center gap-3 rounded px-1 py-1 hover:bg-paper">
          <span className="truncate">{r.label}</span>
          <span className="h-4 border-l border-line"><span className="block h-full rounded-r bg-pine-600" style={{ width: `${(r.value / max) * 100}%` }} /></span>
          <span className="text-right font-medium tabular-nums">{r.value.toLocaleString('en')}</span>
        </li>
      ))}
    </ul>
  )
}
export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  if (total <= size) return null
  const last = Math.ceil(total / size)
  return (
    <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-muted">
      <span>{((page - 1) * size + 1).toLocaleString('en')} to {Math.min(page * size, total).toLocaleString('en')} of {total.toLocaleString('en')}</span>
      <span className="flex gap-2"><Button small disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button><Button small disabled={page >= last} onClick={() => onPage(page + 1)}>Next</Button></span>
    </div>
  )
}
export function Dialog({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title} className="m-auto w-[min(40rem,calc(100vw-2rem))] rounded-xl p-0 text-ink shadow-2xl backdrop:bg-ink/40">
      <div className="flex items-center justify-between border-b border-line px-5 py-3"><h2 className="text-base font-semibold">{title}</h2>
        <button aria-label="Close" onClick={() => ref.current?.close()} className="rounded p-1 text-muted hover:bg-paper"><X className="size-4" /></button></div>
      <div className="max-h-[70vh] overflow-y-auto p-5">{children}</div>
      {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
    </dialog>
  )
}
export { cx }
