/**
 * The thin fetch wrapper every hook in `api/hooks.ts` goes through. Types come from
 * `api/schema.d.ts`, generated from the API's own OpenAPI schema (`make openapi`) — this file is
 * the hand-written glue around those generated types, not itself generated.
 */

// Vite dev proxy is deliberately not used: the API always runs on its own origin (127.0.0.1:8787)
// so the browser sends the session cookie only to requests that actually go there.
const BASE_URL = `${(import.meta.env.VITE_API_URL as string | undefined) ?? 'http://127.0.0.1:8787'}/api/v1`

/** The `/api/v1`-prefixed base URL, for building an absolute link the browser navigates directly
 * (a download), rather than a request this module's own `fetch` wrapper makes. */
export function apiBaseUrl(): string {
  return BASE_URL
}

export class ApiError extends Error {
  readonly code: string
  readonly requestId: string
  readonly details: Record<string, unknown>
  readonly status: number

  constructor(
    code: string,
    message: string,
    requestId: string,
    details: Record<string, unknown>,
    status: number,
  ) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.requestId = requestId
    this.details = details
    this.status = status
  }
}

/** True for the one error every mutation UI treats as "reload and try again", not a form error. */
export function isVersionConflict(error: unknown): boolean {
  return error instanceof ApiError && (error.code === 'VERSION_CONFLICT' || error.code === 'PROPOSAL_STALE')
}

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

async function parseErrorBody(response: Response): Promise<{ code: string; message: string; details: Record<string, unknown> }> {
  try {
    const body = (await response.json()) as { error?: { code: string; message: string; details?: Record<string, unknown> } }
    if (body.error) {
      return { code: body.error.code, message: body.error.message, details: body.error.details ?? {} }
    }
  } catch {
    // fall through to the generic message below
  }
  return { code: 'UNKNOWN', message: `Request failed (${String(response.status)}).`, details: {} }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    credentials: 'include',
    headers: { Accept: 'application/json', ...init.headers },
  })
  const requestId = response.headers.get('X-Request-ID') ?? 'req_unknown'
  if (!response.ok) {
    const { code, message, details } = await parseErrorBody(response)
    throw new ApiError(code, message, requestId, details, response.status)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

function withBody(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  }
}

export const api = {
  get: <T>(path: string, params: Record<string, string | number | boolean | undefined> = {}) =>
    request<T>(`${path}${query(params)}`),
  post: <T>(path: string, body?: unknown) => request<T>(path, withBody('POST', body)),
  patch: <T>(path: string, body?: unknown) => request<T>(path, withBody('PATCH', body)),
  delete: <T>(path: string, body?: unknown) => request<T>(path, withBody('DELETE', body)),
}
