import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it } from 'vitest'
import { i18n, setLocale } from '@/i18n'
import TreeDemoView from '@/views/TreeDemoView.vue'

function mountView() {
  return mount(TreeDemoView, { global: { plugins: [ElementPlus, i18n] } })
}

describe('TreeDemoView', () => {
  beforeEach(() => {
    setLocale('ru')
    localStorage.clear()
  })

  it('renders the mock 100% BOM tree from the acceptance scenario', async () => {
    const wrapper = mountView()
    await nextTick()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('GAP.A1.00001')
    expect(text).toContain('GAA.GF.00534')
    expect(text).toContain('17HS4401')
    expect(text).toContain('M1, M2')
    expect(text).toContain('WINTER_PACK and not CHIP_V2')
    expect(text).toContain('SUM')

    wrapper.unmount()
  })

  it('switches the UI language and updates <html lang>', async () => {
    const wrapper = mountView()
    await nextTick()
    await flushPromises()

    expect(wrapper.find('h1').text()).toBe('Демо дерева BOM')
    expect(document.documentElement.lang).toBe('ru')

    setLocale('en')
    await nextTick()
    await flushPromises()

    expect(wrapper.find('h1').text()).toBe('BOM tree demo')
    expect(wrapper.text()).toContain('Applicability rule')
    expect(document.documentElement.lang).toBe('en')
    expect(localStorage.getItem('hdms.lang')).toBe('en')

    wrapper.unmount()
  })
})
