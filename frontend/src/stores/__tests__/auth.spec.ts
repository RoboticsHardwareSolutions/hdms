import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { getMock, postMock } = vi.hoisted(() => ({ getMock: vi.fn(), postMock: vi.fn() }))
vi.mock('@/api/client', () => ({
  api: { GET: getMock, POST: postMock },
}))

import { useAuthStore } from '@/stores/auth'

// Session store (REQ-ROLE-02/03): login stores the principal from the cookie response, fetchMe
// restores it, role flags drive the UI.
describe('auth store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    getMock.mockReset()
    postMock.mockReset()
  })

  it('login stores the principal on success', async () => {
    postMock.mockResolvedValue({
      data: { user: { login: 'engineer1', full_name: 'Engineer One', roles: ['engineer', 'reader'], auth_source: 'ldap' }, expires_at: null },
      error: undefined,
      response: new Response(null, { status: 200 }),
    })
    const auth = useAuthStore()
    const result = await auth.login('engineer1', 'engineer1')
    expect(result.ok).toBe(true)
    expect(auth.principal?.login).toBe('engineer1')
    expect(auth.isEngineer).toBe(true)
    expect(auth.isApprover).toBe(false)
    expect(auth.isAdmin).toBe(false)
    expect(postMock).toHaveBeenCalledWith('/api/v1/auth/login', { body: { login: 'engineer1', password: 'engineer1' } })
  })

  it('login reports a failure with the backend error contract', async () => {
    postMock.mockResolvedValue({
      data: undefined,
      error: { code: 'FORBIDDEN', message: 'Неверный логин или пароль', details: [] },
      response: new Response(null, { status: 401 }),
    })
    const auth = useAuthStore()
    const result = await auth.login('x', 'y')
    expect(result).toMatchObject({ ok: false, failure: { status: 401, code: 'FORBIDDEN' } })
    expect(auth.principal).toBeNull()
  })

  it('fetchMe restores the session or reports anonymous on 401', async () => {
    getMock.mockResolvedValue({
      data: { login: 'admin', full_name: 'A', roles: ['admin'], auth_source: 'local' },
      error: undefined,
      response: new Response(null, { status: 200 }),
    })
    const auth = useAuthStore()
    expect(await auth.fetchMe()).toBe(true)
    expect(auth.isAdmin).toBe(true)
    getMock.mockResolvedValue({
      data: undefined,
      error: { code: 'FORBIDDEN', message: 'Требуется аутентификация', details: [] },
      response: new Response(null, { status: 401 }),
    })
    expect(await auth.fetchMe()).toBe(false)
    expect(auth.principal).toBeNull()
    expect(auth.loaded).toBe(true)
  })
})
