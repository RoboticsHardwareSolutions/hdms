import type { RouteRecordRaw } from 'vue-router'
import HomeView from '@/views/HomeView.vue'

export type AppRouteMeta = {
  /** No authentication required. */
  public?: boolean
  /** Any of these roles is required; otherwise the user is sent home. */
  roles?: string[]
}

// Routes of the registry UI (lazy-loaded except home). Metadata drives `createAuthGuard`.
export const routes: RouteRecordRaw[] = [
  { path: '/', name: 'home', component: HomeView },
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { public: true } },
  { path: '/items', name: 'items', component: () => import('@/views/ItemsView.vue') },
  { path: '/items/:sku', name: 'item', component: () => import('@/views/ItemCardView.vue'), props: true },
  { path: '/generate', name: 'generate', component: () => import('@/views/GenerateView.vue') },
  { path: '/components', name: 'components', component: () => import('@/views/ComponentsView.vue') },
  { path: '/components/:mpn', name: 'component', component: () => import('@/views/ComponentsView.vue'), props: true },
  { path: '/tokens', name: 'tokens', component: () => import('@/views/TokensView.vue') },
  { path: '/admin', name: 'admin', component: () => import('@/views/AdminView.vue'), meta: { roles: ['admin'] } },
  { path: '/tree-demo', name: 'tree-demo', component: () => import('@/views/TreeDemoView.vue') },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]
