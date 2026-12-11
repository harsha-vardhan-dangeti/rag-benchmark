import { useEffect, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { authEnabled, isSignedIn, onAuthChange } from './cognito'

/** Protects app routes. In dev mode (no Cognito configured) everyone is let through. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation()
  const [signedIn, setSignedIn] = useState(() => !authEnabled || isSignedIn())

  useEffect(() => (authEnabled ? onAuthChange(setSignedIn) : undefined), [])

  if (!signedIn) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return <>{children}</>
}
