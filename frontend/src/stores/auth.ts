import { ref } from 'vue'
import { defineStore } from 'pinia'
import { api, type Principal } from '@/api/client'

// Stub principal store (plan §2): the real LDAP login lands in MVP-1; `/auth/me` already speaks
// the final contract `{login, roles}`.
export const useAuthStore = defineStore('auth', () => {
  const principal = ref<Principal | null>(null)
  const loaded = ref(false)

  async function fetchMe(): Promise<void> {
    const { data, error } = await api.GET('/api/v1/auth/me')
    if (error) {
      principal.value = null
    } else {
      principal.value = data
    }
    loaded.value = true
  }

  function clear(): void {
    principal.value = null
  }

  return { principal, loaded, fetchMe, clear }
})
