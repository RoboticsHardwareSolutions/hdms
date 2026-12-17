import { describe, expect, it, vi } from 'vitest'

// The generated paths already carry /api/v1: the client must not prefix them again.
// openapi-fetch captures `globalThis.fetch` when `createClient` runs, so the stub is installed
// before the client module is (re-)imported.
describe('api client', () => {
  it('calls /api/v1/auth/login exactly once-prefixed, with credentials', async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response(JSON.stringify({ user: { login: 'a' } }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
    )
    vi.stubGlobal('fetch', fetchMock)
    vi.resetModules()
    const { api } = await import('@/api/client')
    await api.POST('/api/v1/auth/login', { body: { login: 'a', password: 'b' } })
    vi.unstubAllGlobals()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [[request]] = fetchMock.mock.calls as unknown as [[Request]]
    expect(new URL(request.url).pathname).toBe('/api/v1/auth/login')
    // On a nested route (/login) the request must not inherit the route path.
    expect(request.url).not.toContain('/login/')
    expect(request.credentials).toBe('include')
  })
})
