import { beforeEach, describe, expect, it, vi } from 'vitest'
import { confirmAction } from '@/utils/confirm'
import { usePublishPreparation } from '../usePublishPreparation'

vi.mock('@/utils/currentUser', () => ({ readCurrentUserId: () => '3' }))
vi.mock('@/utils/confirm', () => ({ confirmAction: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: { error: vi.fn(), warning: vi.fn() } }))

function editor(pending: boolean) {
  return {
    pending, busy: false,
    savePending: vi.fn(async function (this: { pending: boolean }) {
      this.pending = false
      return true
    }),
  }
}

beforeEach(() => {
  localStorage.clear()
  vi.mocked(confirmAction).mockReset().mockResolvedValue(true)
})

describe('发布前保存', () => {
  it('无需保存时直接进入检查', async () => {
    const scene = editor(false)
    const { prepare } = usePublishPreparation(() => [scene], () => [], 7)
    expect(await prepare()).toBe(true)
    expect(confirmAction).not.toHaveBeenCalled()
    expect(scene.savePending).not.toHaveBeenCalled()
  })
  it('发布仅提醒当前作品和账号，多个窗口的台词与场景设置按场景去重', async () => {
    const scenes = () => [{ scene_id: 3, title: '雨' }, { scene_id: 5, title: '桥' }]
    const { prepare } = usePublishPreparation(() => [], scenes, 7)
    localStorage.setItem('scene-draft:3', '旧版无归属')
    localStorage.setItem('aigc:scene-draft:4:7:3:script:w1', '其他账号')
    localStorage.setItem('aigc:scene-draft:3:8:5:script:w1', '其他项目')
    expect(await prepare()).toBe(true)
    expect(confirmAction).not.toHaveBeenCalled()
    localStorage.setItem('aigc:scene-draft:3:7:3:settings:w1', '场景设置')
    localStorage.setItem('aigc:scene-draft:3:7:3:script:w2', '台词')
    vi.mocked(confirmAction).mockResolvedValueOnce(false)
    expect(await prepare()).toBe(false)
    expect(confirmAction).toHaveBeenCalledWith(expect.stringContaining('1 个场景的草稿（雨）'), expect.anything())
  })
  it('依次等待剧本与拓扑完成，期间重复点击不会再次提交', async () => {
    const scene = editor(true)
    const graph = editor(true)
    const p = usePublishPreparation(() => [scene, graph], () => [], 7)
    const result = p.prepare()
    expect(await p.prepare()).toBe(false)
    expect(await result).toBe(true)
    expect(scene.savePending).toHaveBeenCalledTimes(1)
    expect(graph.savePending).toHaveBeenCalledTimes(1)
    expect(scene.savePending.mock.invocationCallOrder[0]).toBeLessThan(graph.savePending.mock.invocationCallOrder[0])
    graph.pending = true
    expect(p.ready()).toBe(false)
  })
  it('冲突、网络失败或提交期间再次输入时不得继续发布', async () => {
    const scene = editor(true)
    const graph = editor(true)
    const { prepare, preparing } = usePublishPreparation(() => [scene, graph], () => [], 7)
    scene.savePending.mockResolvedValueOnce(false)
    expect(await prepare()).toBe(false)
    expect(graph.savePending).not.toHaveBeenCalled()
    scene.savePending.mockRejectedValueOnce(new Error('断线'))
    expect(await prepare()).toBe(false)
    expect(preparing.value).toBe(false)
    graph.savePending.mockResolvedValueOnce(true) // 返回成功，但仍有后续的修改
    expect(await prepare()).toBe(false)
  })
  it('加载中、取消或仍有别处的本地草稿时可返回编辑', async () => {
    const scene = editor(true)
    const { prepare } = usePublishPreparation(() => [scene], () => [{ scene_id: 3, title: '雨' }], 7)
    scene.busy = true
    expect(await prepare()).toBe(false)
    scene.busy = false
    vi.mocked(confirmAction).mockResolvedValue(false)
    expect(await prepare()).toBe(false)
    expect(scene.savePending).not.toHaveBeenCalled()
    scene.pending = false
    localStorage.setItem('aigc:scene-draft:3:7:3:script:doc', '暂存')
    expect(await prepare()).toBe(false)
    expect(localStorage.getItem('aigc:scene-draft:3:7:3:script:doc')).toBe('暂存')
  })
})
