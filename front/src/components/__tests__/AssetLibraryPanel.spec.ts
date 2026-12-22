import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { checkProjectAssets, importAiAsset, listAiAssetHistory } from '@/api/asset'
import type { AssetCheckResult, AssetItem } from '@/api/asset'
import { confirmAction } from '@/utils/confirm'
import AssetLibraryPanel from '@/components/AssetLibraryPanel.vue'

vi.mock('@/api/asset', () => ({
  checkProjectAssets: vi.fn(), importAiAsset: vi.fn(), listAiAssetHistory: vi.fn(), replaceProjectAsset: vi.fn(),
}))
vi.mock('@/utils/request', () => ({ BASE_URL: '' }))
vi.mock('@/utils/confirm', () => ({ confirmAction: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: { success: vi.fn(), error: vi.fn() } }))

function asset(name: string, options: Partial<AssetItem> = {}): AssetItem {
  return { url: '/static/project/7/image/' + name, kind: 'background', kind_label: '背景',
    where: '山海之间', status: 'ok', usage_count: 1, ...options }
}
const report = (items: AssetItem[]): AssetCheckResult => ({
  project_id: 7, title: '风景', total: items.length, items,
  ok_count: items.filter(row => row.status === 'ok').length,
  missing_count: items.filter(row => row.status === 'missing').length,
  missing: items.filter(row => row.status === 'missing'),
  external_count: 0, healthy: items.every(row => row.status !== 'missing'),
  market_references: [], market_missing: [],
})
const missing = asset('lost.png', { status: 'missing', where: '江边', scene_id: 3, content_id: 21 })
const panel = (initialMissing = false) => mount(AssetLibraryPanel, {
  props: { projectId: 7, initialMissing },
  global: { stubs: {
    AssetRelinkDialog: true,
    'el-dialog': { props: ['modelValue'], template: '<section v-if="modelValue"><slot/></section>' },
    'el-input': {
      props: ['modelValue', 'size'], emits: ['update:modelValue'],
      template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
    },
  } },
})

describe('创作页素材库', () => {
  beforeEach(() => vi.resetAllMocks())

  it('大项目分批渲染，搜索覆盖所有页面并支持中文文件名', async () => {
    const rows = Array.from({ length: 72 }, (_, i) => asset(i + '.jpg'))
    vi.mocked(checkProjectAssets).mockResolvedValue(report([...rows, asset(encodeURIComponent('夜雨') + '.png')]))
    const view = panel()
    await flushPromises()
    expect(view.findAll('.al-item')).toHaveLength(36)
    expect(view.get('.al-pager').text()).toContain('1 / 3')
    await view.get('.al-pager button:last-child').trigger('click')
    expect(view.findAll('.al-url')[0].text()).toBe('36.jpg')
    await view.get('.al-search').setValue('夜雨')
    expect(view.findAll('.al-item')).toHaveLength(1)
    expect(view.get('.al-url').text()).toBe('夜雨.png')
    expect(view.find('.al-pager').exists()).toBe(false)
    await view.get('.al-search').setValue('')
    expect(view.get('.al-pager').text()).toContain('1 / 3')
  })

  it('从巡检进入仅显示失效行，可以定位，不能把缺图拖回剧本', async () => {
    vi.mocked(checkProjectAssets)
      .mockResolvedValueOnce(report([missing, asset('good.png')]))
      .mockResolvedValueOnce(report([asset('good.png')]))
    const view = panel(true)
    await flushPromises()
    expect(view.findAll('.al-item')).toHaveLength(1)
    expect(view.get('.al-item').attributes('draggable')).toBe('false')
    const setData = vi.fn()
    await view.get('.al-item').trigger('dragstart', { dataTransfer: { setData } })
    expect(setData).not.toHaveBeenCalled()
    await view.get('button[aria-label=定位]').trigger('click')
    expect(view.emitted('locate')).toEqual([[3, 21]])
    await view.get('.al-acts button').trigger('click')
    const dialog = view.getComponent({ name: 'AssetRelinkDialog' })
    expect(dialog.props('target')).toEqual(missing)
    dialog.vm.$emit('updated')
    await flushPromises()
    expect(view.get('.al-url').text()).toBe('good.png')
    expect(view.get('[aria-pressed=true]').text()).toContain('全部')
    await view.get('.al-item').trigger('dragstart', { dataTransfer: { setData } })
    expect(setData).toHaveBeenCalledWith('text/plain', asset('good.png').url)
  })

  it('换项目后保留新结果，未引用素材不显示补传、替换和 AI 导入', async () => {
    let finish!: (report: AssetCheckResult) => void
    vi.mocked(checkProjectAssets)
      .mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
      .mockResolvedValueOnce(report([asset('new.png', { kind: 'unreferenced', usage_count: 0 })]))
    const view = panel()
    await view.setProps({ projectId: 8 })
    await flushPromises()
    finish(report([missing]))
    await flushPromises()
    expect(view.get('.al-url').text()).toBe('new.png')
    expect(view.findAll('.al-acts button')).toHaveLength(1)
    expect(view.get('.al-acts button').attributes('aria-label')).toBe('复制地址')
  })

  it('AI 导入会确认共享引用，取消后既不写入也不重新加载', async () => {
    vi.mocked(checkProjectAssets).mockResolvedValue(report([asset('城堡.png', { usage_count: 2 })]))
    vi.mocked(listAiAssetHistory).mockResolvedValue([
      { url: '/static/ai/x.png', prompt: '青山', status: 'ok', generation_id: 2, created_at: null },
    ])
    vi.mocked(confirmAction).mockResolvedValue(false)
    const view = panel()
    await flushPromises()
    await view.findAll('.al-acts button').find(b => b.text() === 'AI 历史')!.trigger('click')
    await flushPromises()
    await view.get('.ai-card').trigger('click')
    await flushPromises()
    expect(confirmAction).toHaveBeenCalledWith(expect.stringContaining('2 个位置'), expect.anything())
    expect(importAiAsset).not.toHaveBeenCalled()
    expect(checkProjectAssets).toHaveBeenCalledTimes(1)
    expect(view.find('.ai-card').exists()).toBe(true)
  })

  it('失效文件受封面权限保护时仍能定位，不提供修复和导入入口', async () => {
    vi.mocked(checkProjectAssets).mockResolvedValue(report([{ ...missing, can_change: false }]))
    const view = panel(true)
    await flushPromises()
    expect(view.findAll('.al-acts button').map(b => b.attributes('aria-label'))).toEqual(['复制地址', '定位'])
    expect(view.find('.al-item img').exists()).toBe(false)
  })
})
