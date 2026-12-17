import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

// Typed API client (REQ-API: Bearer token; for the UI the token lives in an httpOnly cookie).
export const api = createClient<paths>({ baseUrl: '/api/v1', credentials: 'include' })

export type Principal = components['schemas']['PrincipalOut']
export type ErrorResponse = components['schemas']['ErrorResponse']
