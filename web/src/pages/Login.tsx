import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { authEnabled, CognitoError, confirmSignUp, resendCode, signIn, signUp } from '@/auth/cognito'
import { ErrorNote, TargetMark } from '@/components/bits'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/input'

type Mode = 'in' | 'up' | 'confirm'

const INTRO: Record<Mode, string> = {
  in: 'Sign in to your team.',
  up: 'Create an account. A team is made for you.',
  confirm: 'We emailed you a 6-digit code. Enter it to confirm your account.',
}

const SUBMIT: Record<Mode, string> = { in: 'Sign in', up: 'Create account', confirm: 'Confirm and sign in' }

export function Login() {
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/projects'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [mode, setMode] = useState<Mode>('in')
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (!authEnabled) return <Navigate to="/projects" replace />

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setNote(null)
    try {
      if (mode === 'up') {
        await signUp(email, password)
        setMode('confirm')
        return
      }
      if (mode === 'confirm') await confirmSignUp(email, code)
      await signIn(email, password)
      navigate(from, { replace: true })
    } catch (err) {
      if (err instanceof CognitoError && err.code === 'UserNotConfirmedException') setMode('confirm')
      setError(err instanceof Error ? err.message : 'Sign-in failed.')
    } finally {
      setBusy(false)
    }
  }

  async function resend() {
    setError(null)
    try {
      await resendCode(email)
      setNote('A new code is on its way.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send a new code.')
    }
  }

  return (
    <div className="grid min-h-screen place-items-center bg-ink px-5">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-lg bg-panel p-7">
        <div className="flex items-center gap-3">
          <TargetMark size={30} />
          <h1 className="text-xl">RAG Benchmark</h1>
        </div>
        <p className="text-sm text-steel">{INTRO[mode]}</p>
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" hint={mode === 'up' ? 'At least 8 characters, with a number and an upper- and lower-case letter.' : undefined}>
          <Input
            type="password"
            autoComplete={mode === 'in' ? 'current-password' : 'new-password'}
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        {mode === 'confirm' && (
          <Field label="Confirmation code">
            <Input inputMode="numeric" autoComplete="one-time-code" required className="num" value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
        )}
        <ErrorNote error={error} />
        {note && <p className="text-sm text-pass">{note}</p>}
        <Button className="w-full" disabled={busy}>{SUBMIT[mode]}</Button>
        {mode === 'confirm' ? (
          <button type="button" className="w-full cursor-pointer text-sm text-steel underline-offset-2 hover:underline" onClick={resend}>
            Send a new code
          </button>
        ) : (
          <button
            type="button"
            className="w-full cursor-pointer text-sm text-steel underline-offset-2 hover:underline"
            onClick={() => setMode(mode === 'in' ? 'up' : 'in')}
          >
            {mode === 'in' ? 'New here? Create an account' : 'Have an account? Sign in'}
          </button>
        )}
      </form>
    </div>
  )
}
