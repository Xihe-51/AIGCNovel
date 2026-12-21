import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { saveEditorSettings } from '@/api/scenes'
import { createProjectVersion } from '@/api/version'
import { confirmChoice } from '@/utils/confirm'
import { scenesWithDrafts } from '../sceneDrafts'
import { useSceneSettingsAutosave } from '@/composables/scene/useSceneSettingsAutosave'

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
}))

vi.mock('@/api/scenes', () => ({
  saveEditorSettings: vi.fn(),
}))

vi.mock('@/api/version', () => ({
  createProjectVersion: vi.fn(),
}))
vi.mock('@/utils/confirm', () => ({ confirmChoice: vi.fn() }))

function createAutosave(options: {
  scene?: any
  sceneId?: number | string
  projectId?: string
  ready?: boolean
  lock?: any
} = {}) {
  const scene = ref<any>({
    scene_id: 15,
    project_id: 7,
    title: '初稿',
    description: '描述',
    background_url: 'bg.png',
    music_url: '',
    order_num: 1,
    ...options.scene,
  })
  const sceneId = options.sceneId ?? 15
  const projectId = options.projectId ?? '7'
  const ready = ref(options.ready ?? true)
  const lock = ref<any>(options.lock ?? null)
  const onSaved = vi.fn()

  const api = useSceneSettingsAutosave({
    sceneId: () => sceneId,
    scene,
    projectId: () => projectId,
    getSceneReady: () => ready.value,
    buildLock: () => lock.value,
    applyLock: value => { lock.value = value },
    onSaved,
  })

  return { ...api, scene, ready, lock, onSaved, sceneId, projectId }
}

beforeEach(() => {
  vi.useRealTimers()
  vi.mocked(ElMessage.success).mockReset()
  vi.mocked(ElMessage.warning).mockReset()
  vi.mocked(ElMessage.error).mockReset()
  vi.mocked(ElMessage.info).mockReset()
  vi.mocked(saveEditorSettings).mockReset().mockImplementation(async (_, changes, base) => ({ ...base, ...changes }))
  vi.mocked(createProjectVersion).mockReset().mockResolvedValue({} as any)
})

describe('useSceneSettingsAutosave / 快照与脏标记', () => {
  it('初始不脏，resetSnapshot 后依然不脏', () => {
    const a = createAutosave()
    expect(a.sceneDirty.value).toBe(false)
    a.resetSnapshot()
    expect(a.sceneDirty.value).toBe(false)
  })

  it('只有可保存字段变化才标记为脏', () => {
    const a = createAutosave()
    a.resetSnapshot()

    a.scene.value.order_num = 99
    a.scene.value.created_at = '2026-01-01'
    a.refreshSceneDirty()
    expect(a.sceneDirty.value).toBe(false)

    a.scene.value.title = '改过的标题'
    a.refreshSceneDirty()
    expect(a.sceneDirty.value).toBe(true)
  })

  it('剧情锁变化也会标记为脏', () => {
    const a = createAutosave()
    a.resetSnapshot()
    a.lock.value = { mode: 'and', items: [{ variable: 'gold', op: '>=', value: 10 }] }
    a.refreshSceneDirty()
    expect(a.sceneDirty.value).toBe(true)
  })

  it('改回原值后脏标记自动清除', () => {
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = '临时'
    a.refreshSceneDirty()
    expect(a.sceneDirty.value).toBe(true)
    a.scene.value.title = '初稿'
    a.refreshSceneDirty()
    expect(a.sceneDirty.value).toBe(false)
  })

  it('场景未加载完成时 refreshSceneDirty 直接返回', () => {
    const a = createAutosave({ ready: false })
    a.scene.value.title = '改过'
    a.refreshSceneDirty()
    expect(a.sceneDirty.value).toBe(false)
  })
})

describe('场景设置草稿恢复', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    localStorage.setItem('token', 'test.' + btoa('{"identity":5}') + '.test')
    vi.mocked(confirmChoice).mockReset().mockResolvedValue('confirm')
  })

  const edit = () => {
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = '本地稿'
    a.refreshSceneDirty()
    a.cancelScheduledSave()
    return a
  }

  it('时隔一次刷新，只恢复本地修改过的字段，不覆盖远端新说明', async () => {
    edit()
    const b = createAutosave({ scene: { description: '新的说明' } })
    b.resetSnapshot()
    expect(await b.maybeRestoreSettingsDraft()).toBe(true)
    expect(b.scene.value).toMatchObject({ title: '本地稿', description: '新的说明' })
    await vi.advanceTimersByTimeAsync(1200)
    expect(saveEditorSettings).toHaveBeenCalledWith(15, { title: '本地稿' },
      expect.objectContaining({ description: '新的说明' }))
    expect(scenesWithDrafts(7).size).toBe(0)
  })

  it('恢复前服务器有新标题会暂停保存，已提示的冲突再次刷新仍须逐项确认', async () => {
    edit()
    const b = createAutosave({ scene: { title: '远端稿' } })
    b.resetSnapshot()
    expect(await b.maybeRestoreSettingsDraft()).toBe(true)
    expect(b.sceneConflicts.value).toEqual([{ key: 'title', local: '本地稿', remote: '远端稿' }])
    b.disposeSettings()
    const c = createAutosave({ scene: { title: '远端稿' } })
    c.resetSnapshot()
    expect(await c.maybeRestoreSettingsDraft()).toBe(true)
    expect(c.sceneConflicts.value).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(5000)
    expect(saveEditorSettings).not.toHaveBeenCalled()
    c.resolveSceneConflict('title', 'remote')
    expect(c.scene.value.title).toBe('远端稿')
    expect(scenesWithDrafts(7).size).toBe(0)
  })

  it('断网后离开保留剧情锁，恢复时可关闭保留，也可主动丢弃', async () => {
    const a = edit()
    a.lock.value = { mode: 'or', items: [{ variable: 'gold', op: '>=', value: 12 }] }
    vi.mocked(saveEditorSettings).mockRejectedValueOnce(new Error('断线'))
    a.disposeSettings()
    await vi.advanceTimersByTimeAsync(1)
    expect(scenesWithDrafts(7).size).toBe(1)
    const b = createAutosave()
    b.resetSnapshot()
    vi.mocked(confirmChoice).mockResolvedValueOnce('close')
    expect(await b.maybeRestoreSettingsDraft()).toBe(false)
    expect(scenesWithDrafts(7).size).toBe(1)
    vi.mocked(confirmChoice).mockResolvedValueOnce('cancel')
    expect(await b.maybeRestoreSettingsDraft()).toBe(false)
    expect(scenesWithDrafts(7).size).toBe(0)
    expect(b.scene.value.title).toBe('初稿')
    expect(b.lock.value).toBeNull()
  })

  it('提交刚成功但未收到响应时，重开不提示相同的草稿', async () => {
    edit()
    const b = createAutosave({ scene: { title: '本地稿' } })
    b.resetSnapshot()
    expect(await b.maybeRestoreSettingsDraft()).toBe(false)
    expect(confirmChoice).not.toHaveBeenCalled()
    expect(scenesWithDrafts(7).size).toBe(0)
  })

  it('保存途中改回原值并切走，迟到的成功回包不能删除刚改的版本', async () => {
    const a = edit()
    const saving = a.persistSceneSettings()
    a.scene.value.title = '初稿'
    a.refreshSceneDirty()
    a.disposeSettings()
    await saving
    expect(scenesWithDrafts(7).size).toBe(1)
    const b = createAutosave({ scene: { title: '本地稿' } })
    b.resetSnapshot()
    expect(await b.maybeRestoreSettingsDraft()).toBe(true)
    expect(b.scene.value.title).toBe('初稿')
    expect(b.sceneConflicts.value).toHaveLength(0)
    b.cancelScheduledSave()
  })

  it('确认框显示期间换号或卸载后，迟到的恢复不能写回旧内容', async () => {
    edit()
    const b = createAutosave()
    b.resetSnapshot()
    const restore = b.maybeRestoreSettingsDraft()
    b.disposeSettings()
    expect(await restore).toBe(false)
    const c = createAutosave()
    c.resetSnapshot()
    const pending = c.maybeRestoreSettingsDraft()
    localStorage.setItem('token', 'test.' + btoa('{"identity":6}') + '.test')
    expect(await pending).toBe(false)
    expect(scenesWithDrafts(7).size).toBe(0)
    expect(saveEditorSettings).not.toHaveBeenCalled()
  })
})

describe('useSceneSettingsAutosave / 防抖自动保存', () => {
  it('连续改动只在 1200ms 静默后保存一次', async () => {
    vi.useFakeTimers()
    const a = createAutosave()
    a.resetSnapshot()

    a.scene.value.title = 'A'
    a.refreshSceneDirty()
    await vi.advanceTimersByTimeAsync(600)
    a.scene.value.title = 'AB'
    a.refreshSceneDirty()
    await vi.advanceTimersByTimeAsync(1199)
    expect(saveEditorSettings).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(1)
    expect(saveEditorSettings).toHaveBeenCalledTimes(1)
    expect(vi.mocked(saveEditorSettings).mock.calls[0][1]).toEqual(expect.objectContaining({ title: 'AB' }))
  })

  it('自动保存为静默模式：不提示成功也不打版本', async () => {
    vi.useFakeTimers()
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = 'A'
    a.refreshSceneDirty()
    await vi.advanceTimersByTimeAsync(1200)

    expect(ElMessage.success).not.toHaveBeenCalled()
    expect(createProjectVersion).not.toHaveBeenCalled()
    expect(a.onSaved).toHaveBeenCalledTimes(1)
    expect(a.sceneDirty.value).toBe(false)
  })

  it('cancelScheduledSave 取消未触发的自动保存', async () => {
    vi.useFakeTimers()
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = 'A'
    a.refreshSceneDirty()
    a.cancelScheduledSave()
    await vi.advanceTimersByTimeAsync(5000)
    expect(saveEditorSettings).not.toHaveBeenCalled()
  })
})

describe('useSceneSettingsAutosave / 手动保存', () => {
  it('保存成功：写场景、写剧情锁、打版本、回调通知', async () => {
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = '新标题'
    a.lock.value = { mode: 'and', items: [{ variable: 'trust', op: '>=', value: 1 }] }

    await a.persistSceneSettings({ silent: false, version: true })

    expect(saveEditorSettings).toHaveBeenCalledWith(15, { title: '新标题', lock: a.lock.value },
      expect.objectContaining({ title: '初稿', lock: null }))
    expect(createProjectVersion).toHaveBeenCalledWith(7, '保存场景设置')
    expect(ElMessage.success).toHaveBeenCalledWith('场景设置保存成功')
    expect(a.onSaved).toHaveBeenCalledTimes(1)
    expect(a.sceneDirty.value).toBe(false)
    expect(a.sceneSaving.value).toBe(false)
  })

  it('没有 projectId 时仍按场景保存，不创建版本', async () => {
    const a = createAutosave({ projectId: '' })
    a.resetSnapshot()
    await a.persistSceneSettings({ silent: false, version: true })
    expect(saveEditorSettings).toHaveBeenCalledTimes(1)
    expect(createProjectVersion).not.toHaveBeenCalled()
  })

  it('没有 sceneId 或场景未就绪时直接返回', async () => {
    const noId = createAutosave({ sceneId: 0 })
    await noId.persistSceneSettings({ silent: false, version: true })

    const notReady = createAutosave({ ready: false })
    await notReady.persistSceneSettings({ silent: false, version: true })

    expect(saveEditorSettings).not.toHaveBeenCalled()
  })

  it('saveSceneSettings 取消排队并走非静默保存', async () => {
    vi.useFakeTimers()
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = 'A'
    a.refreshSceneDirty()

    a.saveSceneSettings()
    await vi.advanceTimersByTimeAsync(5000)

    expect(saveEditorSettings).toHaveBeenCalledTimes(1)
    expect(ElMessage.success).toHaveBeenCalledWith('场景设置保存成功')
  })

  it('保存期间用户又改动时，保存后仍标记为脏并继续排队', async () => {
    vi.useFakeTimers()
    let mutated = false
    vi.mocked(saveEditorSettings).mockImplementation(async (_, changes, base) => {
      if (!mutated) {
        mutated = true
        a.scene.value.title = '保存中又改的'
      }
      return { ...base, ...changes }
    })
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = '第一次'

    a.saveSceneSettings()
    await vi.advanceTimersByTimeAsync(0)

    expect(a.sceneDirty.value).toBe(true)

    await vi.advanceTimersByTimeAsync(1200)
    expect(saveEditorSettings).toHaveBeenCalledTimes(2)
    expect(a.sceneDirty.value).toBe(false)
  })
})

describe('useSceneSettingsAutosave / 并发与失败', () => {
  const trust = (value: number) => ({ mode: 'and', items: [{ variable: 'trust', op: '>=', value }] })

  it('只提交改过的字段，不回写排序；远端标题、剧情锁合入当前表单', async () => {
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.description = '新的说明'
    a.scene.value.order_num = 7
    vi.mocked(saveEditorSettings).mockImplementationOnce(async (_, changes, base) => ({
      ...base, ...changes, title: '另一位作者', lock: trust(3),
    }) as any)
    await a.persistSceneSettings()
    const [, changes, base] = vi.mocked(saveEditorSettings).mock.calls[0]
    expect(changes).toEqual({ description: '新的说明' })
    expect(base).not.toHaveProperty('order_num')
    expect(a.scene.value.title).toBe('另一位作者')
    expect(a.lock.value).toEqual(trust(3))
    expect(a.sceneDirty.value).toBe(false)
  })

  it('冲突暂停补写，逐项解决后只提交保留的修改，并按最新服务器版本比较', async () => {
    vi.useFakeTimers()
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = '我的标题'
    a.scene.value.description = '我的说明'
    a.lock.value = trust(2)
    a.refreshSceneDirty()
    vi.mocked(saveEditorSettings).mockImplementationOnce(async (_, changes, base) => {
      const data = { ...base, title: '远端标题', background_url: 'other.png', lock: trust(8) }
      throw { response: { status: 409, data: { data } } }
    })
    await vi.advanceTimersByTimeAsync(1200)
    expect(a.sceneConflicts.value.map(item => item.key)).toEqual(['title', 'lock'])
    expect(a.scene.value.title).toBe('我的标题')
    expect(a.scene.value.background_url).toBe('other.png')
    expect(a.sceneDirty.value).toBe(true)
    a.resolveSceneConflict('title', 'remote')
    await a.persistSceneSettings({ silent: true })
    await vi.advanceTimersByTimeAsync(5000)
    expect(saveEditorSettings).toHaveBeenCalledTimes(1)
    expect(a.scene.value.title).toBe('远端标题')
    a.resolveSceneConflict('lock', 'local')
    await vi.advanceTimersByTimeAsync(1200)
    expect(a.sceneConflicts.value).toEqual([])
    expect(saveEditorSettings).toHaveBeenLastCalledWith(15,
      { description: '我的说明', lock: trust(2) },
      expect.objectContaining({ title: '远端标题', lock: trust(8) }))
    expect(a.sceneDirty.value).toBe(false)
    expect(createProjectVersion).not.toHaveBeenCalled()
  })

  it('保存途中才开始修改的字段也与远端冲突，不丢字，不自动覆盖', async () => {
    vi.useFakeTimers()
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = '改过的标题'
    vi.mocked(saveEditorSettings).mockImplementationOnce(async (_, changes, base) => {
      a.scene.value.description = '刚打的字'
      return { ...base, ...changes, description: '其他窗口的说明' }
    })
    await a.persistSceneSettings()
    await vi.advanceTimersByTimeAsync(2400)
    expect(saveEditorSettings).toHaveBeenCalledOnce()
    expect(a.sceneConflicts.value).toEqual([{ key: 'description', local: '刚打的字', remote: '其他窗口的说明' }])
    expect(a.scene.value.description).toBe('刚打的字')
    a.resolveSceneConflict('description', 'remote')
    expect(a.scene.value.description).toBe('其他窗口的说明')
    expect(a.sceneDirty.value).toBe(false)
  })

  it('重新载入时废弃旧请求，旧响应不会改写新场景，也不会创建错误版本', async () => {
    const a = createAutosave()
    a.resetSnapshot()
    a.scene.value.title = '发出去的标题'
    vi.mocked(saveEditorSettings).mockImplementationOnce(async (_, changes, base) => {
      a.scene.value.title = '重载后的标题'
      a.resetSnapshot()
      return { ...base, ...changes, description: '过期结果' }
    })
    await a.persistSceneSettings()
    expect(a.scene.value.title).toBe('重载后的标题')
    expect(a.scene.value.description).toBe('描述')
    expect(createProjectVersion).not.toHaveBeenCalled()
    expect(a.onSaved).not.toHaveBeenCalled()
    expect(a.sceneDirty.value).toBe(false)
  })

  it('静默保存撞上正在保存时会排队补一次', async () => {
    const a = createAutosave()
    a.resetSnapshot()

    let resolveFirst: (v: any) => void = () => {}
    vi.mocked(saveEditorSettings).mockImplementationOnce(() => new Promise((resolve) => {
      resolveFirst = resolve
    }) as any)

    a.scene.value.title = 'A'
    const first = a.persistSceneSettings({ silent: false, version: false })
    expect(a.sceneSaving.value).toBe(true)

    a.scene.value.title = 'AB'
    await a.persistSceneSettings({ silent: true, version: false })
    expect(saveEditorSettings).toHaveBeenCalledTimes(1)

    resolveFirst({ ...vi.mocked(saveEditorSettings).mock.calls[0][2], title: 'A' })
    await first
    await vi.waitFor(() => expect(a.sceneDirty.value).toBe(false))

    expect(saveEditorSettings).toHaveBeenCalledTimes(2)
    expect(vi.mocked(saveEditorSettings).mock.calls[1][1]).toEqual(expect.objectContaining({ title: 'AB' }))
    a.cancelScheduledSave()
  })

  it('手动保存在保存中时提示稍候，不发第二次请求', async () => {
    const a = createAutosave()
    a.resetSnapshot()

    let resolveFirst: (v: any) => void = () => {}
    vi.mocked(saveEditorSettings).mockImplementationOnce(() => new Promise((resolve) => {
      resolveFirst = resolve
    }) as any)

    const first = a.persistSceneSettings({ silent: false, version: false })
    await a.persistSceneSettings({ silent: false, version: false })

    expect(ElMessage.info).toHaveBeenCalledWith('场景设置正在保存，请稍候')
    expect(saveEditorSettings).toHaveBeenCalledTimes(1)

    resolveFirst(vi.mocked(saveEditorSettings).mock.calls[0][2])
    await first
  })

  it('静默保存失败给出警告，保留脏标记', async () => {
    vi.mocked(saveEditorSettings).mockRejectedValue(new Error('network'))
    const a = createAutosave()
    a.resetSnapshot()
    a.sceneDirty.value = true

    await a.persistSceneSettings({ silent: true, version: false })

    expect(ElMessage.warning).toHaveBeenCalledWith('场景设置自动保存失败，请手动保存')
    expect(a.sceneDirty.value).toBe(true)
    expect(a.sceneSaving.value).toBe(false)
  })

  it('手动保存失败给出错误信息，保留脏标记', async () => {
    vi.mocked(saveEditorSettings).mockRejectedValue(new Error('boom'))
    const a = createAutosave()
    a.resetSnapshot()
    a.sceneDirty.value = true

    await a.persistSceneSettings({ silent: false, version: true })

    expect(ElMessage.error).toHaveBeenCalledWith('保存场景设置失败：boom')
    expect(a.sceneDirty.value).toBe(true)
    expect(createProjectVersion).not.toHaveBeenCalled()
  })

  it('剧情锁写入失败同样按保存失败处理', async () => {
    vi.mocked(saveEditorSettings).mockRejectedValue(new Error('lock down'))
    const a = createAutosave()
    a.resetSnapshot()
    a.lock.value = { mode: 'and', items: [{ variable: 'trust', op: '<', value: 1 }] }
    a.refreshSceneDirty()
    await a.persistSceneSettings({ silent: false, version: true })
    expect(ElMessage.error).toHaveBeenCalledWith('保存场景设置失败：lock down')
    expect(a.sceneDirty.value).toBe(true)
  })
})
