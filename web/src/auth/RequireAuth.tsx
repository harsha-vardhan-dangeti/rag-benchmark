import { useEffect, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { supabase } from './supabase'

/** Protects app routes. In dev mode (no Supabase configured) everyone is let through. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation()
  const [state, setState] = useState<'loading' | 'in' | 'out'>(supabase ? 'loading' : 'in')

  useEffect(() => {
    if (!supabase) return
    supabase.auth.getSession().then(({ data }) => setState(data.session ? 'in' : 'out'))
    const { data } = supabase.auth.onAuthStateChange((_event, session) => setState(session ? 'in' : 'out'))
    return () => data.subscription.unsubscribe()
  }, [])

  if (state === 'loading') return null
  if (state === 'out') return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return <>{children}</>
}
