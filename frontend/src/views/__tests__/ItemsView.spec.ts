import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia } from 'pinia'
import { createRouter, createMemoryHistory } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { i18n, setLocale } from '@/i18n'
import ItemsView from '@/views/ItemsView.vue'

const { getMock } = vi.hoisted(() => ({ getMock: vi.fn() }))
vi.mock('@/api/client', () => ({
  api: { GET: getMock },
}))

// Registry list (REQ-UI-01): rows come from GET /items with filters; engineer actions are role-gated.
describe('ItemsView', () => {
  beforeEach(() => {
    setLocale('ru')
    getMock.mockReset()
    getMock.mockImplementation((path: string) => {
      if (path === '/api/v1/projects') {
        return Promise.resolve({ data: [{ project_code: 'GA', title: 'GA' }], error: undefined, response: new Response(null, { status: 200 }) })
      }
      if (path === '/api/v1/projects/{project_code}/groups') {
        return Promise.resolve({
          data: [{ project_code: 'GA', item_type: 'D', group_code: '32', title: 'Детали' }],
          error: undefined,
          response: new Response(null, { status: 200 }),
        })
      }
      if (path === '/api/v1/items') {
        return Promise.resolve({
          data: {
            meta: { total: 1, limit: 50, offset: 0 },
            items: [{ sku: 'GAD.32.00002', project: 'GA', type: 'D', group: '32', sequence_number: 2, name: 'Кронштейн', uom: 'шт', base_component: null, repo_url: null, designation: '3111.10010.000', created_at: '2026-12-17T00:00:00Z', deleted_at: null }],
          },
          error: undefined,
          response: new Response(null, { status: 200 }),
        })
      }
      if (path === '/api/v1/auth/me') {
        return Promise.resolve({
          data: { login: 'engineer1', full_name: 'Engineer One', roles: ['engineer', 'reader'], auth_source: 'ldap' },
          error: undefined,
          response: new Response(null, { status: 200 }),
        })
      }
      return Promise.resolve({ data: undefined, error: { code: 'NOT_FOUND', message: '', details: [] }, response: new Response(null, { status: 404 }) })
    })
  })

  it('renders rows from the API and passes filters to the query', async () => {
    const pinia = createPinia()
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: ItemsView }] })
    const wrapper = mount(ItemsView, { global: { plugins: [ElementPlus, i18n, pinia, router] } })
    await nextTick()
    await flushPromises()
    await nextTick()
    const text = wrapper.text()
    expect(text).toContain('GAD.32.00002')
    expect(text).toContain('Кронштейн')
    expect(text).toContain('3111.10010.000') // обозначение ЕСКД — в списке реестра
    const itemsCall = getMock.mock.calls.find((c) => c[0] === '/api/v1/items')
    expect(itemsCall?.[1]).toMatchObject({ params: { query: { limit: 50, offset: 0, include_deleted: false } } })
    wrapper.unmount()
  })
})
