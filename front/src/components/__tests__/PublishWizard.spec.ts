import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ElMessage } from 'element-plus'
import PublishWizard from '@/components/PublishWizard.vue'
import { checkProjectPublish, updateProjectPublish, type PublishCheck } from '@/api/publish'
import { createProjectRelease } from '@/api/release'
import { confirmAction } from '@/utils/confirm'

vi.mock('element-plus', () => ({ ElMessage: { warning: vi.fn(), error: vi.fn(), success: vi.fn() } }))
vi.mock('@/utils/confirm', () => ({ confirmAction: vi.fn() }))
vi.mock('@/api/publish', () => ({ checkProjectPublish: vi.fn(), updateProjectPublish: vi.fn() }))
vi.mock('@/api/release', () => ({
  listProjectReleases: vi.fn(async () => []),
  createProjectRelease: vi.fn(),
  rollbackProjectRelease: vi.fn(),
}))

const report = (extra: Partial<PublishCheck> = {}): PublishCheck => ({
  project_id: 7, title: '星城', is_public: false, ready: true, error_count: 0, warning_count: 0,
  stats: { scene_count: 2, node_count: 3, branch_count: 0, ending_count: 1, reachable_nodes: 3, coverage: 1, missing_assets: 0 },
  issues: [], share_path: '', ...extra,
})

const review = () => report({
  warning_count: 2,
  issues: [
    { code: 'STALE_VOICE', level: 'warning', message: '有 1 条配音待校对。' },
    { code: 'STALE_TRANSLATION', level: 'warning', message: '有 1 条译文待校对。', detail: {
      count: 1, items: [{ scene_id: 4, content_id: 28, scene_title: '海岸', order_num: 3, languages: ['en', 'ja'] }],
    } },
  ],
})

const openWizard = async (initial = report(), canPublish = () => true) => {
  vi.mocked(checkProjectPublish).mockResolvedValueOnce(initial)
  const wrapper = mount(PublishWizard, {
    props: { projectId: '7', modelValue: true, canPublish },
    global: { stubs: {
      'el-dialog': {
        name: 'ElDialog',
        template: '<div><slot /><slot name="footer" /></div>',
        mounted() { this.$emit('open') },
      },
    } },
  })
  await flushPromises()
  const click = async (label: string) => {
    await wrapper.findAll('button').find(button => button.text() === label)!.trigger('click')
    await flushPromises()
  }
  return { wrapper, click }
}

beforeEach(() => {
  vi.mocked(confirmAction).mockResolvedValue(true)
  vi.mocked(updateProjectPublish).mockResolvedValue({ is_public: true })
  vi.mocked(createProjectRelease).mockResolvedValue({ release_no: 2 } as any)
})

describe('改稿后的发布检查', () => {
  it.each(['发布作品', '发布新版本'])('%s 遇到失效变量时停止发布并可跳到问题台词', async label => {
    const { wrapper, click } = await openWizard()
    vi.mocked(checkProjectPublish).mockResolvedValueOnce(report({
      ready: false, error_count: 1, issues: [{
        level: 'error', code: 'UNKNOWN_VARIABLE', message: '找不到 trust',
        detail: { scene_id: 4, content_id: 28 },
      }],
    }))
    await click(label)
    expect(confirmAction).not.toHaveBeenCalled()
    expect(updateProjectPublish).not.toHaveBeenCalled()
    expect(createProjectRelease).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('找不到 trust')
    await click('定位台词')
    expect(wrapper.emitted('locate')).toEqual([[4, 28]])
  })

  it.each(['发布作品', '发布新版本'])('%s 重新体检，选择返回校对不会发布，可定位具体台词', async label => {
    const { wrapper, click } = await openWizard()
    vi.mocked(checkProjectPublish).mockResolvedValueOnce(review())
    vi.mocked(confirmAction).mockResolvedValueOnce(false)
    await click(label)
    expect(checkProjectPublish).toHaveBeenCalledTimes(2)
    expect(confirmAction).toHaveBeenCalledWith(expect.stringMatching(/配音待校对.*译文待校对/),
      expect.objectContaining({ cancelButtonText: '返回校对' }))
    expect(updateProjectPublish).not.toHaveBeenCalled()
    expect(createProjectRelease).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('English、日本語')
    await wrapper.get('.pw-review-items button').trigger('click')
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
    expect(wrapper.emitted('locate')).toEqual([[4, 28]])
  })

  it.each(['发布作品', '发布新版本'])('%s 的待校对提醒允许继续且不使用强制发布', async label => {
    const { wrapper, click } = await openWizard()
    await wrapper.get('.pw-release-input').setValue('第二章')
    vi.mocked(checkProjectPublish).mockResolvedValueOnce(review())
    await click(label)
    if (label === '发布作品') {
      expect(updateProjectPublish).toHaveBeenCalledWith(7, true, false, '第二章')
      expect(createProjectRelease).not.toHaveBeenCalled()
    } else {
      expect(createProjectRelease).toHaveBeenCalledWith(7, '第二章')
      expect(updateProjectPublish).not.toHaveBeenCalled()
    }
    expect(wrapper.emitted('published')).toEqual([[true]])
  })

  it.each(['发布作品', '发布新版本'])('%s 重新体检失败时不沿用旧结果', async label => {
    const { click } = await openWizard()
    vi.mocked(checkProjectPublish).mockRejectedValueOnce(new Error('检查超时'))
    await click(label)
    expect(ElMessage.error).toHaveBeenCalledWith(expect.stringContaining('检查超时'))
    expect(confirmAction).not.toHaveBeenCalled()
    expect(updateProjectPublish).not.toHaveBeenCalled()
    expect(createProjectRelease).not.toHaveBeenCalled()
  })

  it('结构错误和校对提醒同时出现时，必须经过强制发布确认', async () => {
    const { click } = await openWizard()
    vi.mocked(checkProjectPublish).mockResolvedValueOnce({ ...review(), ready: false, error_count: 1 })
    await click('发布作品')
    expect(confirmAction).toHaveBeenCalledWith(expect.stringMatching(/1 个错误.*译文待校对/),
      expect.objectContaining({ title: '强制发布' }))
    expect(updateProjectPublish).toHaveBeenCalledWith(7, true, true, '')
  })

  it('校对完毕的提醒不再显示', async () => {
    const { click } = await openWizard(review())
    vi.mocked(checkProjectPublish).mockResolvedValueOnce(report())
    await click('发布作品')
    expect(confirmAction).not.toHaveBeenCalled()
    expect(updateProjectPublish).toHaveBeenCalledWith(7, true, false, '')
  })

  it('确认过程中编辑器已有新改动，停止发布', async () => {
    let ready = true
    const { click } = await openWizard(report(), () => ready)
    vi.mocked(checkProjectPublish).mockResolvedValueOnce(review())
    vi.mocked(confirmAction).mockImplementationOnce(async () => { ready = false; return true })
    await click('发布新版本')
    expect(ElMessage.warning).toHaveBeenCalledWith(expect.stringContaining('编辑内容已变化'))
    expect(createProjectRelease).not.toHaveBeenCalled()
  })

  it('关闭后重新打开向导，先前发起的检查不能覆盖新结果或自动发布', async () => {
    const { wrapper, click } = await openWizard()
    let resolve!: (value: PublishCheck) => void
    vi.mocked(checkProjectPublish).mockReturnValueOnce(new Promise(done => { resolve = done }))
    await click('发布作品')
    await wrapper.setProps({ modelValue: false })
    vi.mocked(checkProjectPublish).mockResolvedValueOnce(review())
    await wrapper.setProps({ modelValue: true })
    wrapper.getComponent({ name: 'ElDialog' }).vm.$emit('open')
    await flushPromises()
    resolve(report())
    await flushPromises()
    expect(wrapper.text()).toContain('配音待校对')
    expect(updateProjectPublish).not.toHaveBeenCalled()
  })
})
