/**
 * Sign-in with an Amazon Cognito user pool, calling Cognito's public API directly (no SDK).
 *
 * The app client has no secret and allows USER_PASSWORD_AUTH and REFRESH_TOKEN_AUTH, so these calls need no
 * AWS credentials. The API is sent the ID token (it carries the email), refreshed a minute before it expires.
 * With no VITE_COGNITO_CLIENT_ID set (local dev), sign-in is off and the API signs everyone in as the dev user.
 */

const region = import.meta.env.VITE_COGNITO_REGION as string | undefined
const clientId = import.meta.env.VITE_COGNITO_CLIENT_ID as string | undefined

export const authEnabled = Boolean(region && clientId)

const STORAGE_KEY = 'ragbench.session'

type Session = { idToken: string; accessToken: string; refreshToken: string; expiresAt: number }

const listeners = new Set<(signedIn: boolean) => void>()

function load(): Session | null {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Session | null
  } catch {
    return null
  }
}

function save(session: Session | null) {
  if (session) localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
  else localStorage.removeItem(STORAGE_KEY)
  listeners.forEach((l) => l(session !== null))
}

/** Calls one Cognito Identity Provider action and turns its errors into readable messages. */
async function cognito<T>(action: string, body: Record<string, unknown>): Promise<T> {
  const res = await fetch(`https://cognito-idp.${region}.amazonaws.com/`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-amz-json-1.1',
      'X-Amz-Target': `AWSCognitoIdentityProviderService.${action}`,
    },
    body: JSON.stringify({ ClientId: clientId, ...body }),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new CognitoError(String(data.__type ?? '').split('#').pop() ?? '', data.message ?? 'Sign-in failed.')
  return data as T
}

export class CognitoError extends Error {
  code: string
  constructor(code: string, message: string) {
    super(code === 'UserNotConfirmedException' ? 'Confirm your email first: enter the code we sent you.' : message)
    this.code = code
  }
}

type AuthResult = { AuthenticationResult?: { IdToken: string; AccessToken: string; RefreshToken?: string; ExpiresIn: number } }

function store(result: AuthResult, refreshToken?: string) {
  const r = result.AuthenticationResult
  if (!r) throw new CognitoError('Challenge', 'This account needs a step the app does not support yet. Contact your admin.')
  save({
    idToken: r.IdToken,
    accessToken: r.AccessToken,
    refreshToken: r.RefreshToken ?? refreshToken ?? '',
    expiresAt: Date.now() + r.ExpiresIn * 1000,
  })
}

export async function signIn(email: string, password: string) {
  store(await cognito<AuthResult>('InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    AuthParameters: { USERNAME: email, PASSWORD: password },
  }))
}

/** Creates the account; Cognito emails a code that confirmSignUp checks. */
export async function signUp(email: string, password: string) {
  await cognito('SignUp', { Username: email, Password: password, UserAttributes: [{ Name: 'email', Value: email }] })
}

export async function confirmSignUp(email: string, code: string) {
  await cognito('ConfirmSignUp', { Username: email, ConfirmationCode: code.trim() })
}

export async function resendCode(email: string) {
  await cognito('ResendConfirmationCode', { Username: email })
}

export async function signOut() {
  const session = load()
  save(null)
  // Also revoke the refresh token, so a copied session stops working. Best effort: we are signed out locally anyway.
  if (session?.refreshToken) await cognito('RevokeToken', { Token: session.refreshToken }).catch(() => undefined)
}

let refreshing: Promise<void> | null = null

/** The ID token to send to the API, refreshed when it is about to expire. Null when signed out or in dev mode. */
export async function getIdToken(): Promise<string | null> {
  if (!authEnabled) return null
  const session = load()
  if (!session) return null
  if (session.expiresAt - Date.now() > 60_000) return session.idToken
  refreshing ??= cognito<AuthResult>('InitiateAuth', {
    AuthFlow: 'REFRESH_TOKEN_AUTH',
    AuthParameters: { REFRESH_TOKEN: session.refreshToken },
  })
    .then((r) => store(r, session.refreshToken))
    .catch(() => save(null))
    .finally(() => { refreshing = null })
  await refreshing
  return load()?.idToken ?? null
}

export function isSignedIn() {
  return load() !== null
}

/** Calls back with true or false whenever the user signs in or out. Returns the unsubscribe function. */
export function onAuthChange(listener: (signedIn: boolean) => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
