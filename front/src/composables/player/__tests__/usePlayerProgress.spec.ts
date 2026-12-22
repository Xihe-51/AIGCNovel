import { ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getSave, putSave } from '@/api/save'
import { resolveSavePosition, usePlayerProgress } from '@/composables/player/usePlayerProgress'

vi.mock('element-plus', () => ({
  ElMessage: {
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
  },
  ElMessageBox: {
    confirm: vi.fn(),
  },
}))

vi.mock('@/api/save', () => ({
  listSaves: vi.fn(async () => []),
  getSave: vi.fn(),
  putSave: vi.fn(),
  deleteSave: vi.fn(async () => ({})),
}))

function createProgress() {
  const state = {
    sceneIndex: ref(2),
    dialogueIndex: ref(1),
    history: ref<any[]>([{ content_id: 11, content_text: '第一句台词' }]),
    variables: ref<Record<string, any>>({ hp: 5 }),
    lastEffectKey: ref('e1'),
    endings: ref<Set<any>>(new Set(['end_a'])),
    playthrough: ref(3),
    scene: ref<any>({ scene_id: 9, title: '场景一', background_url: 'bg.png' }),
    dialogue: ref<any>({ content_id: 11, content_text: '第一句台词' }),
    scenes: ref<any[]>([]),
    allDialogues: ref<Record<string | number, any[]>>({}),
    cover: ref(''),
    initVariableValues: vi.fn(),
    clearLineSnapshots: vi.fn(),
    syncProjectMeta: vi.fn(),
    startTyping: vi.fn(),
    applyVolumes: vi.fn(),
    stopBackgroundMusic: vi.fn(),
    exitToHome: vi.fn(),
  }

  const api = usePlayerProgress({
    projectId: () => 7,
    getSceneIndex: () => state.sceneIndex.value,
    setSceneIndex: (value) => { state.sceneIndex.value = value },
    getDialogueIndex: () => state.dialogueIndex.value,
    setDialogueIndex: (value) => { state.dialogueIndex.value = value },
    getHistory: () => state.history.value,
    setHistory: (value) => { state.history.value = value },
    getVariables: () => state.variables.value,
    setVariables: (value) => { state.variables.value = value },
    getLastEffectKey: () => state.lastEffectKey.value,
    setLastEffectKey: (value) => { state.lastEffectKey.value = value },
    getEndings: () => state.endings.value,
    setEndings: (value) => { state.endings.value = value },
    getPlaythrough: () => state.playthrough.value,
    setPlaythrough: (value) => { state.playthrough.value = value },
    playthroughKey: () => 'playthrough_7',
    getScene: () => state.scene.value,
    getDialogue: () => state.dialogue.value,
    getScenes: () => state.scenes.value,
    getAllDialogues: () => state.allDialogues.value,
    getCoverUrl: () => state.cover.value,
    sceneTitleOf: (scene) => scene?.title || '',
    textOf: (dialogue) => dialogue?.content_text || '',
    initVariableValues: () => state.initVariableValues(),
    clearLineSnapshots: () => state.clearLineSnapshots(),
    syncProjectMeta: (immediate) => state.syncProjectMeta(immediate),
    startTyping: () => state.startTyping(),
    applyVolumes: () => state.applyVolumes(),
    stopBackgroundMusic: () => state.stopBackgroundMusic(),
    exitToHome: () => state.exitToHome(),
    t: (key) => key,
  })

  return { api, state }
}

describe('usePlayerProgress', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    localStorage.setItem('token', 'test.' + btoa('{"identity":1}') + '.test')
  })

  it('保存进度写入本地存储并提示', () => {
    const { api } = createProgress()

    api.saveProgress()

    const stored = JSON.parse(localStorage.getItem('aigc:player:v2:user-1:reader:7:progress') || '{}')
    expect(stored).toMatchObject({
      projectId: 7,
      currentSceneIndex: 2,
      currentDialogueIndex: 1,
      playthrough: 3,
      variables: { hp: 5 },
      lastEffectKey: 'e1',
      triggeredEndings: ['end_a'],
    })
    expect(typeof stored.saveTime).toBe('string')
    expect(ElMessage.success).toHaveBeenCalledWith('save.saved')
  })

  it('静默保存不弹提示', () => {
    const { api } = createProgress()

    api.saveProgress(true)

    expect(localStorage.getItem('aigc:player:v2:user-1:reader:7:progress')).toBeTruthy()
    expect(ElMessage.success).not.toHaveBeenCalled()
  })

  it('本地写入失败时报错但不抛出', () => {
    const { api } = createProgress()
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota exceeded')
    })
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})

    try {
      expect(() => api.saveProgress()).not.toThrow()
      expect(ElMessage.error).toHaveBeenCalledWith('save.saveFailed')
    } finally {
      spy.mockRestore()
      errorSpy.mockRestore()
    }
  })

  it('匿名访客不发起云端存档请求', async () => {
    localStorage.removeItem('token')
    const { api } = createProgress()

    await api.saveToSlot(1)

    expect(putSave).not.toHaveBeenCalled()
    expect(ElMessage.info).toHaveBeenCalledWith('save.loginRequired')
  })

  it('不加载旧的无归属进度，切换账号后旧实例的延迟保存不会覆盖新用户', async () => {
    localStorage.setItem('gameProgress_7', JSON.stringify({
      currentSceneIndex: 0, currentDialogueIndex: 0, variables: { hp: 777 },
    }))
    const { api, state } = createProgress()
    api.loadProgress()
    expect(state.variables.value.hp).toBe(5)
    localStorage.setItem('token', 'test.' + btoa('{"identity":2}') + '.test')
    api.saveProgress(true)
    await api.saveToSlot(0, true)
    expect(putSave).not.toHaveBeenCalled()
    expect(localStorage.getItem('aigc:player:v2:user-2:reader:7:progress')).toBeNull()
    expect(localStorage.getItem('gameProgress_7')).toContain('777')
  })

  it('存档摘要包含场景名与台词片段', async () => {
    const { api } = createProgress()
    vi.mocked(putSave).mockResolvedValue({ slot: 1 } as any)

    await api.saveToSlot(1)

    const [, slot, , summary] = vi.mocked(putSave).mock.calls[0]
    expect(slot).toBe(1)
    expect(summary).toBe('场景一 · 第一句台词')
  })

  it('台词为空时摘要只保留场景名', async () => {
    const { api, state } = createProgress()
    state.dialogue.value = null
    state.scene.value = { scene_id: 9, title: '', background_url: '' }
    vi.mocked(putSave).mockResolvedValue({ slot: 2 } as any)

    await api.saveToSlot(2)

    const [, , , summary] = vi.mocked(putSave).mock.calls[0]
    expect(summary).toBe('save.unnamedScene')
  })

  it('采集存档状态包含进度、变量与缩略图', async () => {
    const { api } = createProgress()
    vi.mocked(putSave).mockResolvedValue({ slot: 1 } as any)

    await api.saveToSlot(1)

    const [, , saveState] = vi.mocked(putSave).mock.calls[0]
    expect(saveState).toMatchObject({
      sceneIndex: 2,
      dialogueIndex: 1,
      lastEffectKey: 'e1',
      playthrough: 3,
      scene_id: 9,
      scene_title: '场景一',
      thumbnail_url: 'bg.png',
      triggeredEndings: ['end_a'],
      variables: { hp: 5 },
    })
  })

  it('采集存档状态带上当前台词的 content_id', async () => {
    const { api } = createProgress()
    vi.mocked(putSave).mockResolvedValue({ slot: 1 } as any)

    await api.saveToSlot(1)

    const [, , saveState] = vi.mocked(putSave).mock.calls[0]
    expect(saveState).toMatchObject({ scene_id: 9, content_id: 11 })
  })

  it('本地进度同时记录 scene_id 与 content_id', () => {
    const { api } = createProgress()

    api.saveProgress(true)

    const stored = JSON.parse(localStorage.getItem('aigc:player:v2:user-1:reader:7:progress') || '{}')
    expect(stored).toMatchObject({ currentSceneId: 9, currentContentId: 11 })
  })

  it('读档时作者插过场景也能按 content_id 定位同一句', async () => {
    const { api, state } = createProgress()
    state.scenes.value = [{ scene_id: 30 }, { scene_id: 9 }, { scene_id: 31 }]
    state.allDialogues.value = {
      30: [{ content_id: 30 }, { content_id: 31 }],
      9: [{ content_id: 10 }, { content_id: 11 }],
      31: [{ content_id: 40 }],
    }
    vi.mocked(getSave).mockResolvedValue({
      state: {
        sceneIndex: 0,
        dialogueIndex: 1,
        scene_id: 9,
        content_id: 11,
        historyDialogues: [],
        variables: {},
      },
    } as any)

    await api.loadFromSlot(1)

    expect(state.sceneIndex.value).toBe(1)
    expect(state.dialogueIndex.value).toBe(1)
  })

  it('存档台词被删时退回 scene_id 并夹住下标', async () => {
    const { api, state } = createProgress()
    state.scenes.value = [{ scene_id: 30 }, { scene_id: 9 }]
    state.allDialogues.value = { 30: [{ content_id: 30 }], 9: [{ content_id: 10 }] }
    vi.mocked(getSave).mockResolvedValue({
      state: {
        sceneIndex: 0,
        dialogueIndex: 5,
        scene_id: 9,
        content_id: 999,
        historyDialogues: [],
        variables: {},
      },
    } as any)

    await api.loadFromSlot(1)

    expect(state.sceneIndex.value).toBe(1)
    expect(state.dialogueIndex.value).toBe(0)
  })

  it('本地进度优先按 content_id 恢复位置', () => {
    const { api, state } = createProgress()
    state.scenes.value = [{ scene_id: 30 }, { scene_id: 9 }]
    state.allDialogues.value = {
      30: [{ content_id: 30 }],
      9: [{ content_id: 10 }, { content_id: 11 }],
    }
    localStorage.setItem('aigc:player:v2:user-1:reader:7:progress', JSON.stringify({
      currentSceneIndex: 0,
      currentDialogueIndex: 0,
      currentSceneId: 9,
      currentContentId: 11,
      historyDialogues: [],
      variables: {},
    }))

    api.loadProgress()

    expect(state.sceneIndex.value).toBe(1)
    expect(state.dialogueIndex.value).toBe(1)
  })

  it('场景无背景图时缩略图回退到作品封面', async () => {
    const { api, state } = createProgress()
    state.scene.value = { scene_id: 9, title: '场景一', background_url: '' }
    state.cover.value = 'cover.png'
    vi.mocked(putSave).mockResolvedValue({ slot: 1 } as any)

    await api.saveToSlot(1)

    const [, , saveState] = vi.mocked(putSave).mock.calls[0]
    expect(saveState.thumbnail_url).toBe('cover.png')
  })

  it('云端存档失败时回退本地且不提示成功', async () => {
    const { api } = createProgress()
    vi.mocked(putSave).mockRejectedValue(new Error('network'))
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})

    try {
      await api.saveToSlot(1)
      expect(localStorage.getItem('aigc:player:v2:user-1:reader:7:progress')).toBeTruthy()
      expect(ElMessage.warning).toHaveBeenCalledWith('save.cloudSaveFailed')
      expect(ElMessage.success).not.toHaveBeenCalled()
    } finally {
      warnSpy.mockRestore()
    }
  })

  it('槽位和本地都缺少有效位置时保留当前对话和变量', async () => {
    const { api, state } = createProgress()
    vi.mocked(getSave).mockResolvedValue({ state: { variables: { hp: 99 } } } as any)
    localStorage.setItem('aigc:player:v2:user-1:reader:7:progress',
      JSON.stringify({ sceneIndex: [], dialogueIndex: false }))
    await api.loadFromSlot(1)
    expect(state.sceneIndex.value).toBe(2)
    expect(state.variables.value).toEqual({ hp: 5 })
    expect(state.startTyping).not.toHaveBeenCalled()
    expect(state.syncProjectMeta).not.toHaveBeenCalled()
    expect(ElMessage.error).toHaveBeenCalledWith('save.loadFailed')
  })

  it('旧槽位里的 current 字段和字符串数字仍可定位到开头', async () => {
    const { api, state } = createProgress()
    vi.mocked(getSave).mockResolvedValue({
      state: { currentSceneIndex: '0', currentDialogueIndex: '0' },
    } as any)
    await api.loadFromSlot(1)
    expect(state.sceneIndex.value).toBe(0)
    expect(state.dialogueIndex.value).toBe(0)
    expect(ElMessage.success).toHaveBeenCalledWith('save.loaded')
  })

  it('读取云端存档后回写播放状态并恢复演出', async () => {
    const { api, state } = createProgress()
    vi.mocked(getSave).mockResolvedValue({
      state: {
        sceneIndex: 5,
        dialogueIndex: 2,
        historyDialogues: [{ content_id: 21 }],
        variables: { hp: 1 },
        lastEffectKey: 'e9',
        triggeredEndings: ['end_b'],
        playthrough: 4,
      },
    } as any)

    await api.loadFromSlot(1)

    expect(state.sceneIndex.value).toBe(5)
    expect(state.dialogueIndex.value).toBe(2)
    expect(state.history.value).toEqual([{ content_id: 21 }])
    expect(state.variables.value).toEqual({ hp: 1 })
    expect(state.lastEffectKey.value).toBe('e9')
    expect([...state.endings.value]).toEqual(['end_b'])
    expect(state.playthrough.value).toBe(4)
    expect(localStorage.getItem('playthrough_7')).toBe('4')
    expect(state.initVariableValues).toHaveBeenCalled()
    expect(state.clearLineSnapshots).toHaveBeenCalled()
    expect(state.syncProjectMeta).toHaveBeenCalledWith(true)
    expect(ElMessage.success).toHaveBeenCalledWith('save.loaded')
    await vi.waitFor(() => expect(state.startTyping).toHaveBeenCalled())
    expect(state.applyVolumes).toHaveBeenCalled()
  })

  it('读取云端存档失败时回退本地进度', async () => {
    const { api, state } = createProgress()
    vi.mocked(getSave).mockRejectedValue(new Error('network'))
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
    localStorage.setItem('aigc:player:v2:user-1:reader:7:progress', JSON.stringify({
      currentSceneIndex: 8,
      currentDialogueIndex: 0,
      historyDialogues: [],
      playthrough: 2,
      variables: { hp: 9 },
      lastEffectKey: 'e7',
      triggeredEndings: ['end_c'],
    }))

    try {
      await api.loadFromSlot(1)
      expect(state.sceneIndex.value).toBe(8)
      expect(state.variables.value).toEqual({ hp: 9 })
      expect(ElMessage.warning).toHaveBeenCalledWith('save.localRestored')
      expect(state.startTyping).toHaveBeenCalledTimes(1)
    } finally {
      warnSpy.mockRestore()
    }
  })

  it('读取本地进度恢复进度、变量与结局', () => {
    const { api, state } = createProgress()
    localStorage.setItem('aigc:player:v2:user-1:reader:7:progress', JSON.stringify({
      currentSceneIndex: 6,
      currentDialogueIndex: 3,
      historyDialogues: [{ content_id: 31 }],
      playthrough: 5,
      variables: { hp: 2 },
      lastEffectKey: 'e5',
      triggeredEndings: ['end_d'],
    }))

    api.loadProgress()

    expect(state.sceneIndex.value).toBe(6)
    expect(state.dialogueIndex.value).toBe(3)
    expect(state.history.value).toEqual([{ content_id: 31 }])
    expect(state.playthrough.value).toBe(5)
    expect(state.variables.value).toEqual({ hp: 2 })
    expect(state.lastEffectKey.value).toBe('e5')
    expect([...state.endings.value]).toEqual(['end_d'])
    expect(state.clearLineSnapshots).toHaveBeenCalled()
    expect(state.syncProjectMeta).toHaveBeenCalledWith(true)
    expect(ElMessage.success).toHaveBeenCalledWith('toast.progressLoaded')
  })

  it('没有本地进度时不做任何恢复', () => {
    const { api, state } = createProgress()

    api.loadProgress()

    expect(state.sceneIndex.value).toBe(2)
    expect(state.syncProjectMeta).not.toHaveBeenCalled()
    expect(ElMessage.success).not.toHaveBeenCalled()
  })

  it('本地进度损坏时静默失败', () => {
    const { api, state } = createProgress()
    localStorage.setItem('aigc:player:v2:user-1:reader:7:progress', '{bad json')
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})

    try {
      expect(() => api.loadProgress()).not.toThrow()
      expect(state.sceneIndex.value).toBe(2)
      expect(ElMessage.success).not.toHaveBeenCalled()
    } finally {
      errorSpy.mockRestore()
    }
  })

  it('确认退出时停止音乐并回到首页', async () => {
    const { api, state } = createProgress()
    vi.mocked(ElMessageBox.confirm).mockResolvedValue('confirm' as any)

    api.exitGame()

    await vi.waitFor(() => expect(state.exitToHome).toHaveBeenCalled())
    expect(state.stopBackgroundMusic).toHaveBeenCalled()
  })

  it('取消退出时提示已取消', async () => {
    const { api, state } = createProgress()
    vi.mocked(ElMessageBox.confirm).mockRejectedValue('cancel')

    api.exitGame()

    await vi.waitFor(() => expect(ElMessage.info).toHaveBeenCalledWith('toast.exitCancelled'))
    expect(state.stopBackgroundMusic).not.toHaveBeenCalled()
    expect(state.exitToHome).not.toHaveBeenCalled()
  })
})

describe('resolveSavePosition', () => {
  const scenes = [{ scene_id: 30 }, { scene_id: 9 }]
  const allDialogues = {
    30: [{ content_id: 30 }, { content_id: 31 }],
    9: [{ content_id: 10 }, { content_id: 11 }],
  }

  it('content_id 命中优先于原始下标', () => {
    expect(resolveSavePosition({
      contentId: 11, sceneId: 9, sceneIndex: 0, dialogueIndex: 0, scenes, allDialogues,
    })).toEqual({ sceneIndex: 1, dialogueIndex: 1 })
  })

  it('content_id 失效时按 scene_id 定位并夹住台词下标', () => {
    expect(resolveSavePosition({
      contentId: 999, sceneId: 9, sceneIndex: 0, dialogueIndex: 9, scenes, allDialogues,
    })).toEqual({ sceneIndex: 1, dialogueIndex: 1 })
  })

  it('没有任何 ID 的老存档退回原始下标', () => {
    expect(resolveSavePosition({
      sceneIndex: 1, dialogueIndex: 0, scenes, allDialogues,
    })).toEqual({ sceneIndex: 1, dialogueIndex: 0 })
  })
})
