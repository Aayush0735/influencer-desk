import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Badge, Button, Card, Chips, Dialog, Empty, Field, Input, Loading, PageHeader, Select, Table } from '../components/ui'
import { useAction } from '../hooks/action'
import { useSession } from '../hooks/session'
import { api } from '../services/api'
import { dateTime, words } from '../services/format'
import type { Client, Role, User } from '../services/types'

interface Provider { name: string; label: string; configured: boolean; enabled: boolean; simulated: boolean; note: string; search?: boolean }
interface Integrations { ai: { engine: string; live: boolean; note: string }; data: Provider[]; outreach: Provider[]; retention_days: number; follow_up_days: number }

export default function Settings() {
  const { isAdmin } = useSession()
  const { data } = useQuery({ queryKey: ['integrations'], queryFn: () => api.get<Integrations>('/integrations') })
  if (!data) return <Loading />
  const state = (p: Provider) => !p.enabled ? <Badge>Off</Badge> : !p.configured ? <Badge tone="warn">Needs credentials</Badge> : p.simulated ? <Badge tone="info">Simulated</Badge> : <Badge tone="good">On</Badge>
  return (
    <>
      <PageHeader title="Settings" text="Integrations are switched on in the server's .env file, so credentials never pass through the browser." />
      <div className="grid gap-5">
        <Card title="Integrations" flush>
          <Table label="Integrations" head={['Service', 'Used for', 'State', 'Notes']}>
            <tr><td className="font-medium">{data.ai.live ? data.ai.engine : 'Offline rules engine'}</td><td>Reading and writing text</td><td>{data.ai.live ? <Badge tone="good">Claude connected</Badge> : <Badge tone="info">Offline</Badge>}</td><td>{data.ai.note}</td></tr>
            {data.data.map((p) => <tr key={p.name}><td className="font-medium">{p.label}</td><td>Profile data{p.search ? ' and search' : ''}</td><td>{state(p)}</td><td>{p.note}</td></tr>)}
            {data.outreach.map((p) => <tr key={p.name}><td className="font-medium">{p.label}</td><td>Outreach</td><td>{state(p)}</td><td>{p.note}</td></tr>)}
          </Table>
        </Card>
        <Suppressions />
        {isAdmin && <><Users /><Retention days={data.retention_days} /><Audit /></>}
      </div>
    </>
  )
}

function Suppressions() {
  const { canEdit, isAdmin } = useSession()
  const [username, setUsername] = useState('')
  const [reason, setReason] = useState('')
  const { data } = useQuery({ queryKey: ['suppressions'], queryFn: () => api.get<{ id: number; username: string; reason: string; source: string; created_at: string }[]>('/suppressions') })
  const add = useAction(() => api.post('/suppressions', { username, reason }), { done: 'Added to the do-not-contact list', after: () => { setUsername(''); setReason('') } })
  const remove = useAction((id: number) => api.delete(`/suppressions/${id}`), { done: 'Removed from the list' })
  return (
    <Card title="Do not contact" flush>
      {canEdit && <form className="flex flex-wrap items-end gap-3 border-b border-line p-4" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined) }}>
        <Field label="Username" className="w-56"><Input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="@handle" /></Field><Field label="Reason" className="w-72"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <Button type="submit" disabled={!username.trim() || reason.trim().length < 2} busy={add.isPending}>Add</Button></form>}
      {!data ? <Loading /> : !data.length ? <Empty title="Nobody is on this list" text="People who ask you to stop are added automatically and are never contacted again, in any campaign." /> : (
        <Table label="Do not contact" head={['Username', 'Reason', 'Source', 'Added', '']}>{data.map((s) => <tr key={s.id}><td className="font-medium">@{s.username}</td><td>{s.reason}</td><td className="text-muted">{s.source.startsWith('reply') ? 'Their reply' : words(s.source)}</td><td className="text-muted">{dateTime(s.created_at)}</td><td>{isAdmin && <Button small onClick={() => remove.mutate(s.id)}>Remove</Button>}</td></tr>)}</Table>
      )}
    </Card>
  )
}

function Users() {
  const { user: me } = useSession()
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.get<User[]>('/users') })
  const clients = useQuery({ queryKey: ['clients'], queryFn: () => api.get<Client[]>('/clients') })
  const [open, setOpen] = useState<User | 'new' | null>(null)
  const toggle = useAction((u: User) => api.patch(`/users/${u.id}`, { is_active: !u.is_active }), { done: 'User updated' })
  if (!users.data || !clients.data) return <Loading />
  const names = (u: User) => u.role === 'admin' ? 'All clients' : clients.data.filter((c) => u.client_ids?.includes(c.id)).map((c) => c.name).join(', ') || 'None'
  return (
    <Card title="People" flush actions={<Button small onClick={() => setOpen('new')}>Add a person</Button>}>
      <Table label="People" head={['Name', 'Role', 'Clients they can see', 'State', '']}>{users.data.map((u) => <tr key={u.id}><td><span className="font-medium">{u.full_name}</span><p className="text-[13px] text-muted">{u.email}</p></td><td>{words(u.role)}</td><td>{names(u)}</td><td>{u.is_active ? <Badge tone="good">Active</Badge> : <Badge>Disabled</Badge>}</td>
        <td><div className="flex gap-1.5"><Button small onClick={() => setOpen(u)}>Edit</Button>{u.id !== me.id && <Button small onClick={() => toggle.mutate(u)}>{u.is_active ? 'Disable' : 'Enable'}</Button>}</div></td></tr>)}</Table>
      {open && <Person user={open === 'new' ? null : open} clients={clients.data} onClose={() => setOpen(null)} />}
    </Card>
  )
}

function Person({ user, clients, onClose }: { user: User | null; clients: Client[]; onClose: () => void }) {
  const [f, setF] = useState({ email: '', full_name: '', password: '', role: user?.role ?? 'manager' as Role, client_ids: user?.client_ids ?? [] })
  const save = useAction(() => user ? api.patch(`/users/${user.id}`, { role: f.role, client_ids: f.client_ids }) : api.post('/users', f), { done: 'Saved', after: onClose })
  return (
    <Dialog title={user ? user.full_name : 'Add a person'} onClose={onClose} footer={<Button kind="primary" busy={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>}>
      <div className="grid gap-4">
        {!user && <><Field label="Name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field><Field label="Email"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Temporary password" hint="At least 12 characters"><Input type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field></>}
        <Field label="Role" hint="Managers run campaigns. Viewers can only read. Administrators also manage people and data."><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}><option value="admin">Admin</option><option value="manager">Manager</option><option value="viewer">Viewer</option></Select></Field>
        {f.role !== 'admin' && <Chips label="Clients they can see" options={clients.map((c) => c.name)} value={clients.filter((c) => f.client_ids.includes(c.id)).map((c) => c.name)} onChange={(names) => setF({ ...f, client_ids: clients.filter((c) => names.includes(c.name)).map((c) => c.id) })} />}
      </div>
    </Dialog>
  )
}

function Retention({ days }: { days: number }) {
  type Result = { dry_run: boolean; counts: { contacts: number; reply_texts: number; uploads: number } }
  const run = useAction((dry_run: boolean) => api.post<Result>('/retention/purge', { dry_run }), { done: (r) => (r.dry_run ? undefined : 'Old personal data deleted') })
  const c = run.data?.dry_run ? run.data.counts : null
  const any = c && c.contacts + c.reply_texts + c.uploads > 0
  return (
    <Card title="Data retention">
      <p className="mb-3 max-w-[68ch]">Contact details and reply texts older than {days} days can be deleted. Categories and totals stay, so reports still add up.</p>
      {c && <p className="mb-3">{any ? `Would delete ${c.contacts} contact details, ${c.reply_texts} reply texts and ${c.uploads} leftover uploads.` : 'Nothing is old enough to delete.'}</p>}
      <div className="flex gap-2"><Button busy={run.isPending} onClick={() => run.mutate(true)}>Check what is old</Button>{any && <Button kind="danger" busy={run.isPending} onClick={() => run.mutate(false)}>Delete permanently</Button>}</div>
    </Card>
  )
}

function Audit() {
  const { data } = useQuery({ queryKey: ['audit'], queryFn: () => api.get<{ id: number; at: string; user: string | null; action: string; entity: string | null; entity_id: string | null }[]>('/audit', { limit: 50 }) })
  return <Card title="Audit log" flush>{!data ? <Loading /> : <div className="max-h-96 overflow-y-auto"><Table label="Audit log" head={['When', 'Who', 'Action', 'Record']}>{data.map((a) => <tr key={a.id}><td className="whitespace-nowrap text-muted">{dateTime(a.at)}</td><td>{a.user ?? 'System'}</td><td>{words(a.action.replaceAll('.', ' '))}</td><td className="text-muted">{[a.entity, a.entity_id].filter(Boolean).join(' ')}</td></tr>)}</Table></div>}</Card>
}
