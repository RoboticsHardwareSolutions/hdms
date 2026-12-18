import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { i18n, setLocale } from '@/i18n'
import ItemFormDialog from '@/components/item/ItemFormDialog.vue'

const { getMock, postMock } = vi.hoisted(() => ({ getMock: vi.fn(), postMock: vi.fn() }))
vi.mock('@/api/client', () => ({ api: { GET: getMock, POST: postMock } }))

// Review #9: the create dialog used to show a hardcoded …00000; the preview must come from
// GET /items/next-number for the selected (project, type, group).
describe('ItemFormDialog next-number preview', () => {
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
      if (path === '/api/v1/items/next-number') {
        return Promise.resolve({
          data: { project: 'GA', type: 'D', group: '32', sequence_number: 7, sku: 'GAD.32.00007' },
          error: undefined,
          response: new Response(null, { status: 200 }),
        })
      }
      return Promise.resolve({ data: undefined, error: undefined, response: new Response(null, { status: 404 }) })
    })
  })

  it('shows the real next number returned by the API', async () => {
    const pinia = createPinia()
    const wrapper = mount(ItemFormDialog, {
      props: { modelValue: true, initial: { project: 'GA', type: 'D', group: '32' } },
      global: { plugins: [ElementPlus, i18n, pinia] },
    })
    await nextTick()
    await flushPromises()
    await nextTick()
    await flushPromises()
    expect(wrapper.text()).toContain('GAD.32.00007')
    expect(wrapper.text()).not.toContain('GAD.32.00000')
    wrapper.unmount()
  })

  // «Обозначение ЕСКД» (REQ-IMP-08, п. 1а): уходит в теле создания обрезанным, пустое — null.
  it.each([
    ['  3111.10010.000 ', '3111.10010.000'],
    ['   ', null],
  ])('sends designation %j as %j', async (typed, sent) => {
    postMock.mockReset()
    postMock.mockResolvedValue({
      data: { sku: 'GAD.32.00007' },
      error: undefined,
      response: new Response(null, { status: 201 }),
    })
    const pinia = createPinia()
    const wrapper = mount(ItemFormDialog, {
      props: { modelValue: true, initial: { project: 'GA', type: 'D', group: '32' } },
      global: { plugins: [ElementPlus, i18n, pinia] },
    })
    await nextTick()
    await flushPromises()
    await wrapper.find('input[maxlength="255"]').setValue('Кронштейн')
    await wrapper.find('input[placeholder="3111.10010.000"]').setValue(typed)
    await wrapper.find('.el-button--primary').trigger('click')
    await flushPromises()
    expect(postMock).toHaveBeenCalledTimes(1)
    expect(postMock).toHaveBeenCalledWith(
      '/api/v1/items',
      expect.objectContaining({ body: expect.objectContaining({ designation: sent }) }),
    )
    wrapper.unmount()
  })
})
