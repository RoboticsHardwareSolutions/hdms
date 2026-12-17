import type { ApiErrorBody } from './client'

// Error contract REQ-API-01: `{code, message, details[]}` from the backend; FastAPI's own
// `{detail: [...]}` and network failures are folded into the same shape for el-alert lists.

export interface ApiFailure {
  status: number
  code: string
  message: string
  details: string[]
}

const NETWORK: ApiFailure = { status: 0, code: 'NETWORK', message: '', details: [] }

/** Builds a failure from an `openapi-fetch` result (`error` + `response`). */
export function failureOf(error: ApiErrorBody, response?: Response | number | null): ApiFailure {
  const status = typeof response === 'number' ? response : (response?.status ?? 0)
  if (status === 0) {
    return { ...NETWORK }
  }
  if (error && 'code' in error && typeof error.code === 'string') {
    const details = Array.isArray(error.details) ? error.details.map(String) : []
    return { status, code: error.code, message: String(error.message ?? ''), details }
  }
  if (error && 'detail' in error) {
    const detail = (error as { detail: unknown }).detail
    if (Array.isArray(detail)) {
      const details = detail.map((d) => {
        if (d && typeof d === 'object' && 'msg' in d) {
          const loc = Array.isArray((d as { loc?: unknown }).loc)
            ? ((d as { loc: unknown[] }).loc as unknown[]).map(String).join('.')
          : ''
          return loc ? `${loc}: ${String((d as { msg: unknown }).msg)}` : String((d as { msg: unknown }).msg)
        }
        return String(d)
      })
      return { status, code: 'VALIDATION_ERROR', message: details[0] ?? '', details }
    }
    return { status, code: 'ERROR', message: String(detail ?? ''), details: [] }
  }
  return { status, code: 'ERROR', message: '', details: [] }
}

/** Failure with a localized fallback message when the body carries nothing readable. */
export function describe(failure: ApiFailure, fallback: string, withStatus: (s: number, m: string) => string): string {
  if (!failure.message) {
    return failure.status === 0 ? fallback : withStatus(failure.status, fallback)
  }
  return failure.message
}
