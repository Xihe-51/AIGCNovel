import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { useSaveSlots } from '@/composables/player/useSaveSlots'
import { ElMessage, ElMessageBox } from 'element-plus'

const listSaves = vi.fn()
const getSave = vi.fn()
const putSave = vi.fn()
const deleteSave = vi.fn()

vi.mock('@/api/save', () => ({
  listSaves: (...args: any[]) => listSaves(...args),
  getSave: (...args: any[]) => getSave(...args),
  putSave: (...args: any[]) => putSave(...args),
  deleteSave: (...args: any[]) => deleteSave(...args),
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
  ElMessageBox: { confirm: vi.fn() },
}))

const t = (key: string) => key

function createSlots(overrides: Partial<Parameters<typeof useSaveSlots>[0]> = {}) {
  const capture = vi.fn(() => ({ state: { sceneIndex: 1 }, summary: '第一幕 · 开场' }))
  const apply = vi.fn()
  const onCloudSaveFailed = vi.fn()
  const onCloudLoadFailed = vi.fn()

  const slots = useSaveSlots({
    projectId: () => 7,
    capture,
    apply,
    onCloudSaveFailed,
    onCloudLoadFailed,
    t,
    ...overrides,
  })

  return { ...slots, capture, apply, onCloudSaveFailed, onCloudLoadFailed }
}

describe('useSaveSlots', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    listSaves.mockReset().mockResolvedValue([])
    getSave.mockReset()
    putSave.mockReset()
    deleteSave.mockReset().mockResolvedValue({ success: true })
    ;(ElMessageBox.confirm as any).mockReset()
  })

  it('打开存档面板时刷新槽位列表', async () => {
    listSaves.mockResolvedValue([{ slot: 0, summary: '自动存档' }])
    const slots = createSlots()

    slots.openSaveDialog()
    expect(slots.saveDialogVisible.value).toBe(true)
    await vi.waitFor(() => expect(slots.saves.value).toHaveLength(1))
    expect(listSaves).toHaveBeenCalledWith(7)
  })

  it('读取列表失败时保留原列表且不抛错', async () => {
    const slots = createSlots()
    slots.saves.value = [{ slot: 1 }]
    listSaves.mockRejectedValueOnce(new Error('network'))

    await slots.refreshSaves()

    expect(slots.saves.value).toEqual([{ slot: 1 }])
  })

  it('采集进度失败时不覆盖存档，也不锁住槽位', async () => {
    const slots = createSlots()
    slots.capture.mockImplementationOnce(() => { throw new Error('invalid') })
    await slots.saveToSlot(2)
    expect(putSave).not.toHaveBeenCalled()
    expect(slots.pendingSlots.value.size).toBe(0)
    expect(ElMessage.error).toHaveBeenCalledWith('save.saveFailed')
  })

  it('保存到槽位后按 slot 排序并提示', async () => {
    const slots = createSlots()
    slots.saves.value = [{ slot: 2 }]
    putSave.mockResolvedValue({ slot: 1, summary: '第一幕' })

    await slots.saveToSlot(1)

    expect(slots.capture).toHaveBeenCalled()
    expect(putSave).toHaveBeenCalledWith(7, 1, { sceneIndex: 1 }, '第一幕 · 开场')
    expect(slots.saves.value.map(s => s.slot)).toEqual([1, 2])
    expect(ElMessage.success).toHaveBeenCalledWith('save.saved')
  })

  it('自动存档使用自动存档文案，静默保存不提示', async () => {
    const slots = createSlots()
    putSave.mockResolvedValue({ slot: 0 })

    await slots.saveToSlot(0)
    expect(ElMessage.success).toHaveBeenLastCalledWith('save.autoSaved')

    await slots.saveToSlot(0, true)
    expect(ElMessage.success).toHaveBeenCalledTimes(1)
  })

  it('云端保存失败时回退本地并提示', async () => {
    const slots = createSlots()
    putSave.mockRejectedValueOnce(new Error('cloud down'))

    await slots.saveToSlot(3)

    expect(slots.onCloudSaveFailed).toHaveBeenCalledTimes(1)
    expect(ElMessage.warning).toHaveBeenCalledWith('save.cloudSaveFailed')
  })

  it('读档时把状态交给 apply，成功后关闭弹窗', async () => {
    const slots = createSlots()
    slots.saveDialogVisible.value = true
    getSave.mockResolvedValue({ state: { sceneIndex: 4, dialogueIndex: 2 } })

    await slots.loadFromSlot(1)

    expect(getSave).toHaveBeenCalledWith(7, 1)
    expect(slots.apply).toHaveBeenCalledWith({ sceneIndex: 4, dialogueIndex: 2 })
    expect(slots.saveDialogVisible.value).toBe(false)
    expect(ElMessage.success).toHaveBeenCalledWith('save.loaded')
  })

  it('云端读档失败时回退本地并关闭弹窗', async () => {
    const slots = createSlots()
    slots.saveDialogVisible.value = true
    getSave.mockRejectedValueOnce(new Error('cloud down'))

    const pending = slots.loadFromSlot(2)
    expect(slots.isRestoring.value).toBe(true)
    await pending

    expect(slots.onCloudLoadFailed).toHaveBeenCalledTimes(1)
    expect(slots.saveDialogVisible.value).toBe(false)
    expect(slots.isRestoring.value).toBe(false)
  })

  it('删除确认后移除槽位，取消时不调用接口', async () => {
    const slots = createSlots()
    slots.saves.value = [{ slot: 1 }, { slot: 2 }]

    ;(ElMessageBox.confirm as any).mockResolvedValueOnce('confirm')
    await slots.deleteSlot(1)
    expect(deleteSave).toHaveBeenCalledWith(7, 1)
    expect(slots.saves.value).toEqual([{ slot: 2 }])

    ;(ElMessageBox.confirm as any).mockRejectedValueOnce('cancel')
    await slots.deleteSlot(2)
    expect(deleteSave).toHaveBeenCalledTimes(1)
    expect(slots.saves.value).toEqual([{ slot: 2 }])
    expect(ElMessage.error).not.toHaveBeenCalled()
  })

  it('删除接口失败时提示错误', async () => {
    const slots = createSlots()
    ;(ElMessageBox.confirm as any).mockResolvedValueOnce('confirm')
    deleteSave.mockRejectedValueOnce(new Error('boom'))

    await slots.deleteSlot(1)

    expect(ElMessage.error).toHaveBeenCalledWith('save.deleteFailed')
  })

  it('较早发出的列表请求不能覆盖刚写入的槽位或重新显示已删除的槽位', async () => {
    const slots = createSlots()
    let resolve!: (value: any[]) => void
    listSaves.mockImplementation(() => new Promise(r => { resolve = r }))
    const request = slots.refreshSaves()
    putSave.mockResolvedValue({ slot: 0, summary: '新进度' })
    await slots.saveToSlot(0, true)
    ;(ElMessageBox.confirm as any).mockResolvedValueOnce('confirm')
    await slots.deleteSlot(2)
    resolve([{ slot: 0, summary: '旧进度' }, { slot: 1 }, { slot: 2 }])
    await request
    expect(slots.saves.value).toEqual([{ slot: 0, summary: '新进度' }, { slot: 1 }])
  })

  it('同槽位自动保存按操作顺序发送，慢请求不能最后覆盖新进度', async () => {
    const slots = createSlots()
    let finish!: (info: object) => void
    putSave.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
      .mockResolvedValueOnce({ slot: 0, summary: '新' })
    const first = slots.saveToSlot(0, true)
    const second = slots.saveToSlot(0, true)
    await flushPromises()
    expect(putSave).toHaveBeenCalledTimes(1)
    finish({ slot: 0, summary: '旧' })
    await Promise.all([first, second])
    expect(putSave).toHaveBeenCalledTimes(2)
    expect(slots.saves.value[0].summary).toBe('新')
  })

  it('账号失效后不应用迟到的进度、回退本地或删除存档', async () => {
    let active = true
    const slots = createSlots({ canUseCloud: () => active })
    let resolve!: (value: any) => void
    getSave.mockImplementation(() => new Promise(r => { resolve = r }))
    const request = slots.loadFromSlot(1)
    active = false
    resolve({ state: { sceneIndex: 7 } })
    await request
    expect(slots.apply).not.toHaveBeenCalled()
    expect(slots.onCloudLoadFailed).not.toHaveBeenCalled()
    ;(ElMessageBox.confirm as any).mockResolvedValueOnce('confirm')
    await slots.deleteSlot(1)
    expect(deleteSave).not.toHaveBeenCalled()
  })

  it('云端和本地都没有可读的进度时仍可选择其他槽位', async () => {
    const slots = createSlots({ onCloudLoadFailed: () => false })
    slots.saveDialogVisible.value = true
    getSave.mockRejectedValue(new Error('network'))
    await slots.loadFromSlot(1)
    expect(slots.saveDialogVisible.value).toBe(true)
    expect(ElMessage.error).toHaveBeenCalledWith('save.loadFailed')
    expect(ElMessage.success).not.toHaveBeenCalled()
  })

  it('重复点击读档只请求一次，主动关闭后迟到的结果不影响本轮', async () => {
    const slots = createSlots()
    slots.saveDialogVisible.value = true
    let finish!: (value: any) => void
    getSave.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const one = slots.loadFromSlot(1)
    await slots.loadFromSlot(2)
    expect(getSave).toHaveBeenCalledTimes(1)
    slots.saveDialogVisible.value = false
    slots.saveDialogVisible.value = true
    finish({ state: { sceneIndex: 4 } })
    await one
    expect(slots.apply).not.toHaveBeenCalled()
    expect(slots.saveDialogVisible.value).toBe(true)
    expect(slots.isRestoring.value).toBe(false)
    expect(ElMessage.success).not.toHaveBeenCalled()
  })

  it('云端和本地都写失败时不会说已保存到本地', async () => {
    const slots = createSlots({ onCloudSaveFailed: () => false })
    putSave.mockRejectedValue(new Error('storage full'))
    await slots.saveToSlot(1)
    expect(ElMessage.error).toHaveBeenCalledWith('save.saveFailed')
    expect(ElMessage.warning).not.toHaveBeenCalled()
    expect(slots.pendingSlots.value.size).toBe(0)
  })
})
