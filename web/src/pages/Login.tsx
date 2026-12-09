import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { supabase } from '@/auth/supabase'
import { ErrorNote, TargetMark } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/input'

export function Login() {
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/projects'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [mode, setMode] = useState<'in' | 'up'>('in')
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (!supabase) return <Navigate to="/projects" replace />

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const res =
      mode === 'in'
        ? await supabase!.auth.signInWithPassword({ email, password })
        : await supabase!.auth.signUp({ email, password })
    setBusy(false)
    if (res.error) return setError(res.error.message)
    if (mode === 'up' && !res.data.session) return setNote('Check your email to confirm the account, then sign in.')
    navigate(from, { replace: true })
  }

  return (
    <div className="grid min-h-screen place-items-center bg-ink px-5">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-lg bg-panel p-7">
        <div className="flex items-center gap-3">
          <TargetMark size={30} />
          <h1 className="text-xl">RAG Benchmark</h1>
        </div>
        <p className="text-sm text-steel">{mode === 'in' ? 'Sign in to your team.' : 'Create an account. A team is made for you.'}</p>
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <Input
            type="password"
            autoComplete={mode === 'in' ? 'current-password' : 'new-password'}
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <ErrorNote error={error} />
        {note && <p className="text-sm text-pass">{note}</p>}
        <Button className="w-full" disabled={busy}>
          {mode === 'in' ? 'Sign in' : 'Create account'}
        </Button>
        <button
          type="button"
          className="w-full cursor-pointer text-sm text-steel underline-offset-2 hover:underline"
          onClick={() => setMode(mode === 'in' ? 'up' : 'in')}
        >
          {mode === 'in' ? 'New here? Create an account' : 'Have an account? Sign in'}
        </button>
      </form>
    </div>
  )
}
