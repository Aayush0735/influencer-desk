import { Eye, ShieldCheck, UserRoundCog } from 'lucide-react'
import { token } from '../services/api'
import type { Role } from '../services/types'
import { enter } from './server'

const ROLES: [Role, string, string, typeof Eye][] = [
  ['manager', 'Manager', 'Runs campaigns and approves messages', UserRoundCog],
  ['admin', 'Administrator', 'Also erases data and reads the audit log', ShieldCheck],
  ['viewer', 'Viewer', 'Can look, but not change anything', Eye],
]

export default function DemoLogin() {
  const go = (role: Role) => { enter(role); token.set('demo'); window.dispatchEvent(new Event('signed-in')) }
  return (
    <main className="grid min-h-screen place-items-center bg-pine-900 p-4">
      <div className="w-full max-w-sm rounded-xl bg-surface p-7 shadow-2xl">
        <img src="/icon.svg" alt="" className="mb-5 size-10" />
        <h1 className="text-xl font-semibold">Choose a role</h1>
        <p className="mt-1 mb-5 text-muted">The full version has real accounts. Here, pick what you want to see.</p>
        <div className="grid gap-2">
          {ROLES.map(([role, name, text, Icon]) => (
            <button key={role} onClick={() => go(role)} className="flex items-center gap-3 rounded-lg border border-line px-4 py-3 text-left hover:border-pine-600 hover:bg-pine-50">
              <Icon className="size-5 shrink-0 text-pine-600" /><span><span className="block font-medium">{name}</span><span className="text-muted">{text}</span></span>
            </button>
          ))}
        </div>
        <a href="/" className="mt-5 inline-block font-medium text-pine-600 hover:underline">Back to the architecture</a>
      </div>
    </main>
  )
}
