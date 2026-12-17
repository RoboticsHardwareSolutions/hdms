import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

// Typed API client (REQ-API): the UI session lives in an httpOnly cookie set by POST /auth/login,
// scripts use `Authorization: Bearer <token>` — hence `credentials: 'include'` everywhere.
// The generated `paths` already start with /api/v1, so the base is the document itself (same origin,
// sub-path deployments included); a literal '/api/v1' here would double the prefix and 404 every call.
const baseUrl = typeof document !== 'undefined' ? document.baseURI : ''
export const api = createClient<paths>({ baseUrl, credentials: 'include' })

export type Principal = components['schemas']['PrincipalOut']
export type ErrorResponse = components['schemas']['ErrorResponse']
export type ItemOut = components['schemas']['ItemOut']
export type ItemIn = components['schemas']['ItemIn']
export type ItemPatch = components['schemas']['ItemPatch']
export type ItemSearchOut = components['schemas']['ItemSearchOut']
export type NextNumberOut = components['schemas']['NextNumberOut']
export type RevisionOut = components['schemas']['RevisionOut']
export type RevisionIn = components['schemas']['RevisionIn']
export type RevisionDetailOut = components['schemas']['RevisionDetailOut']
export type LineIn = components['schemas']['LineIn']
export type LineOut = components['schemas']['LineOut']
export type FileOut = components['schemas']['FileOut']
export type WhereUsedOut = components['schemas']['WhereUsedOut']
export type WhereUsedLineOut = components['schemas']['WhereUsedLineOut']
export type AuditOut = components['schemas']['AuditOut']
export type ComponentIn = components['schemas']['ComponentIn']
export type ComponentPatch = components['schemas']['ComponentPatch']
export type ComponentOut = components['schemas']['ComponentOut']
export type ComponentSearchOut = components['schemas']['ComponentSearchOut']
export type ProjectIn = components['schemas']['ProjectIn']
export type ProjectOut = components['schemas']['ProjectOut']
export type GroupIn = components['schemas']['GroupIn']
export type GroupOut = components['schemas']['GroupOut']
export type TokenOut = components['schemas']['TokenOut']
export type LdapRoleEntry = components['schemas']['LdapRoleEntry']
export type LdapRoleMappingOut = components['schemas']['LdapRoleMappingOut']
export type PageMeta = components['schemas']['PageMeta']

/** Anything a failed `openapi-fetch` call may return in `error`. */
export type ApiErrorBody = ErrorResponse | { detail?: unknown } | undefined
