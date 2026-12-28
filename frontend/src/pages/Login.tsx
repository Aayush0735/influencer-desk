import { useState, type FormEvent } from 'react'
import { Button, Field, Input } from '../components/ui'
import { api, token } from '../services/api'

export default function Login() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      token.set((await api.post<{ token: string }>('/auth/login', { email, password })).token)
      window.dispatchEvent(new Event('signed-in'))
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }
  return (
    <main className="grid min-h-screen place-items-center bg-pine-900 p-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-xl bg-surface p-7 shadow-2xl">
        <img src="/icon.svg" alt="" className="mb-5 size-10" />
        <h1 className="text-xl font-semibold">Sign in to Influencer Desk</h1>
        <p className="mt-1 mb-6 text-muted">Use the account your administrator set up for you.</p>
        <div className="grid gap-4">
          <Field label="Email"><Input type="email" autoComplete="username" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label="Password"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          {error && <p role="alert" className="text-[#a5301c]">{error}</p>}
          <Button type="submit" kind="primary" busy={busy}>Sign in</Button>
        </div>
      </form>
    </main>
  )
}
