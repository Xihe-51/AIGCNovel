import { beforeEach, describe, expect, it, vi } from 'vitest'
import { confirmAction } from '@/utils/confirm'
import { usePublishPreparation } from '../usePublishPreparation'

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
    const { prepare } = usePublishPreparation(() => [scene], () => [])
    expect(await prepare()).toBe(true)
    expect(confirmAction).not.toHaveBeenCalled()
    expect(scene.savePending).not.toHaveBeenCalled()
  })
  it('依次等待剧本与拓扑完成，期间重复点击不会再次提交', async () => {
    const scene = editor(true)
    const graph = editor(true)
    const p = usePublishPreparation(() => [scene, graph], () => [])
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
    const { prepare, preparing } = usePublishPreparation(() => [scene, graph], () => [])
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
    const { prepare } = usePublishPreparation(() => [scene], () => [{ scene_id: 3, title: '雨' }])
    scene.busy = true
    expect(await prepare()).toBe(false)
    scene.busy = false
    vi.mocked(confirmAction).mockResolvedValue(false)
    expect(await prepare()).toBe(false)
    expect(scene.savePending).not.toHaveBeenCalled()
    scene.pending = false
    localStorage.setItem('scene-draft:3', '暂存')
    expect(await prepare()).toBe(false)
    expect(localStorage.getItem('scene-draft:3')).toBe('暂存')
  })
})
