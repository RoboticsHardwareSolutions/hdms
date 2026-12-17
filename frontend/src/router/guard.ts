import type { NavigationGuard, RouteLocationNormalized, RouteLocationRaw } from 'vue-router'

export type GuardAuth = {
  loaded: boolean
  principal: { roles: string[] } | null
  fetchMe: () => Promise<boolean>
}

export type GuardDecision = RouteLocationRaw | true

// Navigation guard: public routes pass; everything else needs a session (`/auth/me` → 401 means
// anonymous → /login with a `redirect` back); routes with `meta.roles` check the principal's roles.
export async function guardDecision(to: RouteLocationNormalized, auth: GuardAuth): Promise<GuardDecision> {
  const meta = to.meta as { public?: boolean; roles?: string[] }
  if (meta.public) return true
  if (!auth.loaded) {
    await auth.fetchMe()
  }
  if (!auth.principal) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (meta.roles && !meta.roles.some((role) => auth.principal?.roles.includes(role))) {
    return { name: 'home' }
  }
  return true
}

export function createAuthGuard(auth: GuardAuth): NavigationGuard {
  return (to) => guardDecision(to, auth)
}
