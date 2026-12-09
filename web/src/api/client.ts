import createClient from 'openapi-fetch'
import type { components, paths } from './schema'
import { getAccessToken } from '@/auth/supabase'

export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8100'

export const api = createClient<paths>({ baseUrl: API_URL })

api.use({
  async onRequest({ request }) {
    const token = await getAccessToken()
    if (token) request.headers.set('Authorization', `Bearer ${token}`)
    return request
  },
})

export type Schemas = components['schemas']
export type Project = Schemas['ProjectOut']
export type DocumentSet = Schemas['DocumentSetOut']
export type DocumentSetDetail = Schemas['DocumentSetDetail']
export type TestSet = Schemas['TestSetOut']
export type TestSetDetail = Schemas['TestSetDetail']
export type TestCase = Schemas['TestCaseOut']
export type Setup = Schemas['SetupOut']
export type SetupConfig = Schemas['SetupConfig']
export type Run = Schemas['RunOut']
export type RunResult = Schemas['RunResultOut']
export type Gate = Schemas['GateOut']
export type Me = Schemas['Me']

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** Unwrap an openapi-fetch result, turning FastAPI's {detail} into a readable error. */
export function unwrap<T>(res: { data?: T; error?: unknown; response: Response }): T {
  if (res.error !== undefined || !res.response.ok) {
    throw new ApiError(res.response.status, describe(res.error))
  }
  return res.data as T
}

function describe(error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join('.')}: ${d.msg}`).join('; ')
  }
  return 'The request failed. Check that the API is running.'
}

/** Multipart upload (openapi-fetch's JSON body serializer doesn't cover files). */
export async function uploadFiles(path: string, files: File[], fields: Record<string, string> = {}) {
  const form = new FormData()
  for (const [k, v] of Object.entries(fields)) form.append(k, v)
  for (const f of files) form.append('files', f, (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name)
  const headers: Record<string, string> = {}
  const token = await getAccessToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const response = await fetch(`${API_URL}${path}`, { method: 'POST', body: form, headers })
  const body = await response.json().catch(() => undefined)
  if (!response.ok) throw new ApiError(response.status, describe(body))
  return body as Schemas['Accepted']
}
