import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api, type Principal } from '@/api/client'
import { failureOf, type ApiFailure } from '@/api/errors'

export type LoginResult = { ok: true } | { ok: false; failure: ApiFailure }

// Session store (REQ-ROLE-02/03): the token lives in an httpOnly cookie set by POST /auth/login,
// so the browser never sees it; `fetchMe` restores the principal on reload and the router guard
// uses it to send anonymous users to /login.
export const useAuthStore = defineStore('auth', () => {
  const principal = ref<Principal | null>(null)
  const loaded = ref(false)

  async function fetchMe(): Promise<boolean> {
    const { data, error, response } = await api.GET('/api/v1/auth/me')
    principal.value = data ?? null
    loaded.value = true
    if (error) {
      failureOf(error, response) // 401 is the normal "not signed in" case; nothing else to do
    }
    return data !== undefined
  }

  async function login(login: string, password: string): Promise<LoginResult> {
    const { data, error, response } = await api.POST('/api/v1/auth/login', {
      body: { login, password },
    })
    if (data) {
      principal.value = data.user
      loaded.value = true
      return { ok: true }
    }
    return { ok: false, failure: failureOf(error, response) }
  }

  async function logout(): Promise<void> {
    await api.POST('/api/v1/auth/logout')
    principal.value = null
  }

  function clear(): void {
    principal.value = null
  }

  function hasRole(...roles: string[]): boolean {
    const own = principal.value?.roles ?? []
    return roles.some((role) => own.includes(role))
  }

  // Role-based visibility (§3): admins may do everything engineers and approvers do.
  const isAuthenticated = computed(() => principal.value !== null)
  const isEngineer = computed(() => hasRole('engineer', 'admin'))
  const isApprover = computed(() => hasRole('approver', 'admin'))
  const isAdmin = computed(() => hasRole('admin'))

  return {
    principal,
    loaded,
    isAuthenticated,
    isEngineer,
    isApprover,
    isAdmin,
    hasRole,
    fetchMe,
    login,
    logout,
    clear,
  }
})
