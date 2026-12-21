import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { withSetup } from '@/__tests__/helpers'
import { useSceneHistory, type SceneHistoryContext } from '@/composables/scene/useSceneHistory'

vi.mock('element-plus', () => ({
  ElMessageBox: { confirm: vi.fn() },
}))

vi.mock('@/utils/currentUser', () => ({ readCurrentUserId: () => '3' }))
const DRAFT_PREFIX = 'aigc:scene-draft:3:7:12:script:'
const DRAFT_KEY = DRAFT_PREFIX + 'test'
const activeKey = () => Object.keys(localStorage).find(key => key.startsWith(DRAFT_PREFIX)) || DRAFT_KEY

function createHistory(
  initial: any[] = [],
  saveBase: Pick<SceneHistoryContext, 'getSaveBase' | 'restoreSaveBase'> = {},
) {
  const sceneId = ref(12)
  const dialogues = ref<any[]>(JSON.parse(JSON.stringify(initial)))
  const currentIndex = ref(0)
  const clearSelection = vi.fn()
  const reloadDirectives = vi.fn()

  const { result, wrapper } = withSetup(() => useSceneHistory({
    ...saveBase,
    projectId: () => 7,
    sceneId: () => sceneId.value,
    getDialogues: () => dialogues.value,
    setDialogues: (list) => { dialogues.value = list },
    getCurrentIndex: () => currentIndex.value,
    setCurrentIndex: (i) => { currentIndex.value = i },
    clearSelection,
    reloadDirectives,
  }))

  return { ...result, sceneId, dialogues, currentIndex, clearSelection, reloadDirectives, wrapper }
}

beforeEach(() => {
  vi.mocked(ElMessageBox.confirm).mockReset()
})

describe('useSceneHistory / 快照与历史栈', () => {
  it('cloneDialogues 是深拷贝，改副本不影响原数组', () => {
    const h = createHistory([{ content_text: 'a', _choices: [{ id: 1 }] }])
    const clone = h.cloneDialogues()
    clone[0].content_text = 'changed'
    clone[0]._choices[0].id = 9
    expect(h.dialogues.value[0].content_text).toBe('a')
    expect(h.dialogues.value[0]._choices[0].id).toBe(1)
  })

  it('pushHistory 记录当前台词快照', () => {
    const h = createHistory([{ content_text: 'a' }])
    h.pushHistory()
    expect(h.undoStack.value).toHaveLength(1)
    expect(h.undoStack.value[0].snapshot).toEqual([{ content_text: 'a' }])
    expect(h.canUndo.value).toBe(true)
  })

  it('连续相同快照不重复入栈', () => {
    const h = createHistory([{ content_text: 'a' }])
    h.pushHistory()
    h.pushHistory()
    h.pushHistory()
    expect(h.undoStack.value).toHaveLength(1)
  })

  it('推入新快照会清空重做栈', () => {
    const h = createHistory([{ content_text: 'a' }])
    h.pushHistory()
    h.dialogues.value = [{ content_text: 'b' }]
    h.undo()
    expect(h.canRedo.value).toBe(true)
    h.pushHistory()
    expect(h.redoStack.value).toHaveLength(0)
  })

  it('撤销栈上限 50，超出丢弃最早的', () => {
    const h = createHistory()
    for (let i = 0; i < 60; i++) {
      h.pushHistory([{ content_text: `v${i}` }])
    }
    expect(h.undoStack.value).toHaveLength(50)
    expect(h.undoStack.value[0].snapshot[0].content_text).toBe('v10')
    expect(h.undoStack.value[49].snapshot[0].content_text).toBe('v59')
  })
})

describe('useSceneHistory / 撤销与重做', () => {
  it('空栈时撤销是空操作', () => {
    const h = createHistory([{ content_text: 'a' }])
    h.undo()
    expect(h.dialogues.value).toEqual([{ content_text: 'a' }])
  })

  it('撤销回到上一个快照并把当前压入重做栈', async () => {
    const h = createHistory([{ content_text: 'a' }])
    h.pushHistory()
    h.dialogues.value = [{ content_text: 'b' }]
    h.undo()
    expect(h.dialogues.value).toEqual([{ content_text: 'a' }])
    expect(h.redoStack.value).toHaveLength(1)
    expect(h.redoStack.value[0].snapshot).toEqual([{ content_text: 'b' }])
  })

  it('重做把快照推回去', () => {
    const h = createHistory([{ content_text: 'a' }])
    h.pushHistory()
    h.dialogues.value = [{ content_text: 'b' }]
    h.undo()
    h.redo()
    expect(h.dialogues.value).toEqual([{ content_text: 'b' }])
    expect(h.canRedo.value).toBe(false)
  })

  it('撤销时清空多选、标记脏并在下一帧重载预览指令', async () => {
    const h = createHistory([{ content_text: 'a' }])
    h.pushHistory()
    h.dialogues.value = [{ content_text: 'b' }]
    h.undo()
    expect(h.clearSelection).toHaveBeenCalledTimes(1)
    expect(h.dirty.value).toBe(true)
    expect(h.reloadDirectives).not.toHaveBeenCalled()
    await nextTick()
    expect(h.reloadDirectives).toHaveBeenCalledTimes(1)
  })

  it('撤销后当前下标越界时收敛到最后一条', () => {
    const h = createHistory([{ content_text: 'a' }, { content_text: 'b' }])
    h.pushHistory()
    h.dialogues.value = [{ content_text: 'a' }, { content_text: 'b' }, { content_text: 'c' }]
    h.currentIndex.value = 2
    h.undo()
    expect(h.currentIndex.value).toBe(1)
  })
})

describe('useSceneHistory / 草稿', () => {
  it('markDirty 置脏并防抖写入草稿', () => {
    vi.useFakeTimers()
    try {
      const h = createHistory([{ content_text: 'a' }])
      h.markDirty()
      expect(h.dirty.value).toBe(true)
      expect(localStorage.getItem(activeKey())).toBeNull()
      vi.advanceTimersByTime(1000)
      const draft = JSON.parse(localStorage.getItem(activeKey()) as string)
      expect(draft.dialogues).toEqual([{ content_text: 'a' }])
      expect(typeof draft.at).toBe('number')
    } finally {
      vi.useRealTimers()
    }
  })

  it('未置脏时 saveDraftNow 不写草稿', () => {
    const h = createHistory([{ content_text: 'a' }])
    h.saveDraftNow()
    expect(localStorage.getItem(activeKey())).toBeNull()
  })

  it('clearDraft 取消脏标记并删除草稿', () => {
    vi.useFakeTimers()
    try {
      const h = createHistory([{ content_text: 'a' }])
      h.markDirty()
      vi.advanceTimersByTime(1000)
      expect(localStorage.getItem(activeKey())).not.toBeNull()
      h.clearDraft()
      expect(h.dirty.value).toBe(false)
      expect(localStorage.getItem(activeKey())).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it('本页保存完成后不能清除其他标签页刚写入的草稿', () => {
    const h = createHistory([{ content_text: '本页' }])
    h.markDirty()
    h.saveDraftNow()
    const newer = JSON.stringify({ at: Date.now(), dialogues: [{ content_text: '另一页' }] })
    const key = activeKey()
    localStorage.setItem(key, newer)
    h.clearDraft()
    expect(h.dirty.value).toBe(false)
    expect(localStorage.getItem(key)).toBe(newer)
  })
})

describe('useSceneHistory / 文本输入历史', () => {
  it('聚焦记基线，停顿 800ms 后落一条历史', () => {
    vi.useFakeTimers()
    try {
      const h = createHistory([{ content_text: 'a' }])
      h.beginTextEdit()
      h.dialogues.value = [{ content_text: 'a1' }]
      h.queueTextHistory()
      expect(h.undoStack.value).toHaveLength(0)
      vi.advanceTimersByTime(800)
      expect(h.undoStack.value).toHaveLength(1)
      expect(h.undoStack.value[0].snapshot).toEqual([{ content_text: 'a' }])
    } finally {
      vi.useRealTimers()
    }
  })

  it('多次输入只落一条历史', () => {
    vi.useFakeTimers()
    try {
      const h = createHistory([{ content_text: 'a' }])
      h.beginTextEdit()
      h.queueTextHistory()
      h.dialogues.value = [{ content_text: 'a1' }]
      h.queueTextHistory()
      h.dialogues.value = [{ content_text: 'a2' }]
      h.queueTextHistory()
      vi.advanceTimersByTime(800)
      expect(h.undoStack.value).toHaveLength(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('flushTextHistory 立即落历史并清空基线', () => {
    const h = createHistory([{ content_text: 'a' }])
    h.beginTextEdit()
    h.dialogues.value = [{ content_text: 'a1' }]
    h.queueTextHistory()
    h.flushTextHistory()
    expect(h.undoStack.value).toHaveLength(1)
    // 基线已清空，再次 flush 不应重复入栈
    h.flushTextHistory()
    expect(h.undoStack.value).toHaveLength(1)
  })
})

describe('useSceneHistory / 草稿恢复', () => {
  it('没有草稿时不做任何事', async () => {
    const h = createHistory([{ content_text: 'a' }])
    await h.maybeRestoreDraft()
    expect(ElMessageBox.confirm).not.toHaveBeenCalled()
  })

  it('草稿与当前内容一致时直接丢弃草稿', async () => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ at: Date.now(), dialogues: [{ content_text: 'a' }] }))
    const h = createHistory([{ content_text: 'a' }])
    await h.maybeRestoreDraft()
    expect(ElMessageBox.confirm).not.toHaveBeenCalled()
    expect(localStorage.getItem(DRAFT_KEY)).toBeNull()
  })

  it('确认恢复后替换台词并置脏', async () => {
    vi.mocked(ElMessageBox.confirm).mockResolvedValue('confirm' as any)
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ at: Date.now(), dialogues: [{ content_text: 'draft' }] }))
    const h = createHistory([{ content_text: 'a' }])
    await h.maybeRestoreDraft()
    expect(h.dialogues.value).toEqual([{ content_text: 'draft' }])
    expect(h.dirty.value).toBe(true)
    h.clearDraft()
    expect(localStorage.getItem(DRAFT_KEY)).toBeNull()
  })

  it('恢复时沿用草稿写入时的服务端基线', async () => {
    const base = [{ content_id: 42, content_text: '原始台词' }]
    const writer = createHistory([{ content_text: '草稿' }], { getSaveBase: () => base })
    writer.markDirty()
    writer.saveDraftNow()
    writer.wrapper.unmount()

    vi.mocked(ElMessageBox.confirm).mockResolvedValue('confirm' as any)
    const restoreSaveBase = vi.fn()
    const h = createHistory([{ content_text: '其他页保存的台词' }], { restoreSaveBase })
    await h.maybeRestoreDraft()
    expect(restoreSaveBase).toHaveBeenCalledWith(base)
    expect(h.dialogues.value).toEqual([{ content_text: '草稿' }])
  })

  it('关闭弹窗保留草稿，下次打开仍可恢复', async () => {
    const raw = JSON.stringify({ at: Date.now(), dialogues: [{ content_text: '草稿' }] })
    localStorage.setItem(DRAFT_KEY, raw)
    vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('close')
    const restoreSaveBase = vi.fn()
    const h = createHistory([{ content_text: '原文' }], { restoreSaveBase })
    await h.maybeRestoreDraft()
    expect(ElMessageBox.confirm).toHaveBeenCalledWith(expect.any(String), '恢复草稿',
      expect.objectContaining({ distinguishCancelAndClose: true, cancelButtonText: '丢弃' }))
    expect(h.dialogues.value).toEqual([{ content_text: '原文' }])
    expect(h.dirty.value).toBe(false)
    expect(restoreSaveBase).not.toHaveBeenCalled()
    h.clearDraft()
    expect(localStorage.getItem(DRAFT_KEY)).toBe(raw)

    vi.mocked(ElMessageBox.confirm).mockResolvedValueOnce('confirm' as any)
    await h.maybeRestoreDraft()
    expect(h.dialogues.value).toEqual([{ content_text: '草稿' }])
  })

  it.each(['cancel', 'confirm'])('弹窗打开后其他页面更新的草稿不受旧操作 %s 影响', async action => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ at: 1, dialogues: [{ content_text: '旧草稿' }] }))
    if (action === 'cancel') vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('cancel')
    else vi.mocked(ElMessageBox.confirm).mockResolvedValueOnce('confirm' as any)
    const h = createHistory([{ content_text: '原文' }])
    const pending = h.maybeRestoreDraft()
    const newer = JSON.stringify({ at: 2, dialogues: [{ content_text: '新草稿' }] })
    localStorage.setItem(DRAFT_KEY, newer)
    await pending
    expect(localStorage.getItem(DRAFT_KEY)).toBe(newer)
    expect(h.dialogues.value).toEqual([{ content_text: '原文' }])
    expect(h.dirty.value).toBe(false)
  })

  it('切换场景后之前的丢弃操作不能删除任一场景的草稿', async () => {
    const raw = JSON.stringify({ at: 1, dialogues: [{ content_text: '草稿' }] })
    localStorage.setItem(DRAFT_KEY, raw)
    localStorage.setItem('aigc:scene-draft:3:7:13:script:test', raw)
    vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('cancel')
    const h = createHistory()
    const pending = h.maybeRestoreDraft()
    h.sceneId.value = 13
    await pending
    expect(localStorage.getItem(DRAFT_KEY)).toBe(raw)
    expect(localStorage.getItem('aigc:scene-draft:3:7:13:script:test')).toBe(raw)
  })

  it('编辑器已经卸载时不再响应旧弹窗的丢弃操作', async () => {
    const raw = JSON.stringify({ at: 1, dialogues: [{ content_text: '草稿' }] })
    localStorage.setItem(DRAFT_KEY, raw)
    vi.mocked(ElMessageBox.confirm).mockRejectedValueOnce('cancel')
    const h = createHistory()
    const pending = h.maybeRestoreDraft()
    h.wrapper.unmount()
    await pending
    expect(localStorage.getItem(DRAFT_KEY)).toBe(raw)
  })

  it('恢复前本页已经修改的台词不会被旧弹窗覆盖', async () => {
    const raw = JSON.stringify({ at: 1, dialogues: [{ content_text: '草稿' }] })
    localStorage.setItem(DRAFT_KEY, raw)
    vi.mocked(ElMessageBox.confirm).mockResolvedValueOnce('confirm' as any)
    const h = createHistory([{ content_text: '原文' }])
    const pending = h.maybeRestoreDraft()
    h.dialogues.value[0].content_text = '最新修改'
    await pending
    expect(h.dialogues.value[0].content_text).toBe('最新修改')
    expect(localStorage.getItem(DRAFT_KEY)).toBe(raw)
  })

  it('丢弃草稿时删除 localStorage 且不改台词', async () => {
    vi.mocked(ElMessageBox.confirm).mockRejectedValue('cancel')
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ at: Date.now(), dialogues: [{ content_text: 'draft' }] }))
    const h = createHistory([{ content_text: 'a' }])
    await h.maybeRestoreDraft()
    expect(h.dialogues.value).toEqual([{ content_text: 'a' }])
    expect(localStorage.getItem(DRAFT_KEY)).toBeNull()
  })

  it('草稿内容不是数组时忽略', async () => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ at: Date.now(), dialogues: 'oops' }))
    const h = createHistory([{ content_text: 'a' }])
    await h.maybeRestoreDraft()
    expect(ElMessageBox.confirm).not.toHaveBeenCalled()
    expect(h.dialogues.value).toEqual([{ content_text: 'a' }])
  })
})

it('采用 AI 候选后仅聚焦和失焦不新增历史，一次撤销回到原文', () => {
  const h = createHistory([{ content_text: '原文' }])
  h.pushHistory()
  h.dialogues.value[0].content_text = '候选稿'
  h.beginTextEdit()
  h.flushTextHistory()
  expect(h.undoStack.value).toHaveLength(1)
  h.undo()
  expect(h.dialogues.value[0].content_text).toBe('原文')
  h.redo()
  expect(h.dialogues.value[0].content_text).toBe('候选稿')
})
