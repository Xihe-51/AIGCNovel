import { describe, it, expect, vi, beforeEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { checkDuplicateAssets, relinkProjectAsset } from '@/api/asset'
import type { AssetItem, DuplicateReport } from '@/api/asset'
import AssetRelinkDialog from '@/components/AssetRelinkDialog.vue'

vi.mock('@/api/asset', () => ({ checkDuplicateAssets: vi.fn(), relinkProjectAsset: vi.fn() }))
vi.mock('@/utils/request', () => ({ BASE_URL: '' }))
vi.mock('element-plus', () => ({ ElMessage: { success: vi.fn() } }))

function file(name: string, options: Partial<AssetItem> = {}): AssetItem {
  const key = '/static/project/7/image/' + name
  return { key, url: key, kind: 'background', kind_label: '背景', where: name, status: 'ok',
    usage_count: 1, ...options }
}
const image = file('灯塔.png', { usage_count: 2 })
const copy = file('远方.png')
const missing = file('台阶.png', { status: 'missing', reason: '文件为空', where: '庭院背景' })
const duplicates = {
  total_files: 4, duplicate_count: 1, duplicate_bytes: 2048, skipped_files: 1,
  groups: [{ asset_kind: 'image', size: 2048, files: [image, copy] }],
} as DuplicateReport

function dialog(target: AssetItem | null) {
  return mount(AssetRelinkDialog, {
    props: {
      target, projectId: 7, items: [
        missing, image, { ...image, url: image.url + '?v=1', where: '海边背景' }, copy,
        file('旁白.wav'), file('封面.jpg', { status: 'external' }),
        file('市场.jpg', { kind: 'market' }), file('不可用.jpg', { status: 'missing' }),
        file('借用.png', { key: '/static/project/8/borrowed.png' }),
      ],
    },
    global: { stubs: {
      'el-dialog': { template: '<section><slot/><slot name="footer"/></section>' },
      'el-button': { template: '<button class="footer"><slot/></button>' },
    } },
  })
}

describe('素材引用核对', () => {
  beforeEach(() => vi.resetAllMocks())

  it('只显示本项目的同类可用文件，合并同一地址的不同缓存参数，确认前不写入', async () => {
    const view = dialog(missing)
    expect(checkDuplicateAssets).not.toHaveBeenCalled()
    expect(view.findAll('.ar-file')).toHaveLength(2)
    await view.get('input').setValue('灯塔')
    expect(view.findAll('.ar-file')).toHaveLength(1)
    await view.get('.ar-file button').trigger('click')
    expect(view.get('.ar-where').text()).toContain('庭院背景')
    expect(relinkProjectAsset).not.toHaveBeenCalled()
    vi.mocked(relinkProjectAsset).mockResolvedValue({ url: image.url, updated_count: 1 })
    await view.findAll('.footer')[1].trigger('click')
    await flushPromises()
    expect(relinkProjectAsset).toHaveBeenCalledWith(7, missing, image.url, 'missing')
    expect(view.emitted('updated')).toHaveLength(1)
  })

  it('允许改选引用目标，核对共享范围，冲突时保留弹窗和错误说明', async () => {
    vi.mocked(checkDuplicateAssets).mockResolvedValue(duplicates)
    const view = dialog(null)
    await flushPromises()
    expect(view.text()).toContain('部分结果')
    expect(view.text()).toContain('多出 1 份')
    await view.findAll('input[type=radio]')[1].setValue()
    await view.get('.ar-file button').trigger('click')
    expect(view.findAll('.ar-where')).toHaveLength(2)
    expect(view.text()).toContain('保留')
    vi.mocked(relinkProjectAsset).mockRejectedValue({ response: { data: { message: '内容已变化' } } })
    await view.findAll('.footer')[1].trigger('click')
    await flushPromises()
    expect(relinkProjectAsset).toHaveBeenCalledWith(7, image, copy.url, 'duplicate')
    expect(view.get('[role=alert]').text()).toContain('内容已变化')
    expect(view.emitted('updated')).toBeUndefined()
    await view.findAll('.footer')[0].trigger('click')
    expect(view.findAll('.ar-file')).toHaveLength(2)
  })

  it('查重失败时允许重试，并区分未发现重复和读取失败', async () => {
    vi.mocked(checkDuplicateAssets).mockRejectedValueOnce(new Error('网络中断'))
      .mockResolvedValueOnce({ ...duplicates, groups: [], skipped_files: 0 })
    const view = dialog(null)
    await flushPromises()
    expect(view.text()).toContain('网络中断')
    expect(view.text()).not.toContain('未发现重复')
    await view.findAll('.footer')[1].trigger('click')
    await flushPromises()
    expect(view.text()).toContain('未发现重复')
    expect(view.find('[role=alert]').exists()).toBe(false)
  })
})
