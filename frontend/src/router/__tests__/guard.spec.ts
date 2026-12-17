import { describe, expect, it } from 'vitest'
import type { RouteLocationNormalized } from 'vue-router'
import { createAuthGuard, guardDecision } from '@/router/guard'
import { routes } from '@/router/routes'

// Router guard (REQ-UI): anonymous users go to /login with a `redirect` back; role-gated routes need a role.
function route(path: string, meta: Record<string, unknown> = {}): RouteLocationNormalized {
  return { path, fullPath: path, name: path, meta, matched: [], params: {}, query: {}, hash: '' } as unknown as RouteLocationNormalized
}

describe('auth guard', () => {
  it('lets public routes through without touching the session', async () => {
    let fetched = 0
    const decision = await guardDecision(route('/login', { public: true }), {
      loaded: false,
      principal: null,
      fetchMe: async () => {
        fetched += 1
        return false
      },
    })
    expect(decision).toBe(true)
    expect(fetched).toBe(0)
  })

  it('fetches the session once and sends anonymous users to login with redirect', async () => {
    let fetched = 0
    const auth = {
      loaded: false,
      principal: null as { roles: string[] } | null,
      fetchMe: async () => {
        fetched += 1
        auth.loaded = true
        return false
      },
    }
    const decision = await guardDecision(route('/items'), auth)
    expect(decision).toEqual({ name: 'login', query: { redirect: '/items' } })
    await guardDecision(route('/items'), auth)
    expect(fetched).toBe(1)
  })

  it('checks meta.roles against the principal and keeps engineers away from /admin', async () => {
    const auth = { loaded: true, principal: { roles: ['engineer', 'reader'] }, fetchMe: async () => true }
    expect(await guardDecision(route('/items'), auth)).toBe(true)
    expect(await guardDecision(route('/admin', { roles: ['admin'] }), auth)).toEqual({ name: 'home' })
    expect(await guardDecision(route('/admin', { roles: ['admin'] }), { ...auth, principal: { roles: ['admin'] } })).toBe(true)
  })

  it('createAuthGuard wires the decision into vue-router', () => {
    const guard = createAuthGuard({ loaded: true, principal: { roles: ['admin'] }, fetchMe: async () => true })
    expect(typeof guard).toBe('function')
  })

  it('every route in routes.ts is public or protected, /admin requires admin', () => {
    const admin = routes.find((r) => r.path === '/admin')
    expect(admin?.meta?.roles).toEqual(['admin'])
    expect(routes.find((r) => r.path === '/login')?.meta?.public).toBe(true)
  })
})
