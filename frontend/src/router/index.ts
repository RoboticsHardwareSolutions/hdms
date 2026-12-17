import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { createAuthGuard } from './guard'
import { routes } from './routes'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
})

// The store is created inside the guard: Pinia is installed before the first navigation.
router.beforeEach(
  createAuthGuard({
    get loaded() {
      return useAuthStore().loaded
    },
    get principal() {
      return useAuthStore().principal
    },
    fetchMe: () => useAuthStore().fetchMe(),
  }),
)

export default router
