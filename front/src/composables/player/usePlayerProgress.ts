/**
 * 播放器进度存档：本地兜底存档、云端存档槽位编排与退出游戏。
 *
 * 播放进度、变量、回退快照等状态通过适配器注入，composable 只负责存档领域逻辑，
 * 不直接持有剧情数据，也不直接操作路由。
 */
import { createPlayerStorage, type PlayerStorage } from './playerStorage'
import { packHistory, unpackHistory } from './playerHistory'
import { nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmAction } from '@/utils/confirm'
import { canUseCloudWrites } from '@/utils/request'
import { useSaveSlots } from '@/composables/player/useSaveSlots'

export interface PlayerProgressContext {
  storage?: PlayerStorage
  projectId: () => number
  getSceneIndex: () => number
  setSceneIndex: (value: number) => void
  getDialogueIndex: () => number
  setDialogueIndex: (value: number) => void
  getHistory: () => any[]
  setHistory: (value: any[]) => void
  getVariables: () => Record<string, any>
  setVariables: (value: Record<string, any>) => void
  getLastEffectKey: () => string
  setLastEffectKey: (value: string) => void
  getEndings: () => Set<any>
  setEndings: (value: Set<any>) => void
  getPlaythrough: () => number
  setPlaythrough: (value: number) => void
  playthroughKey: () => string
  getScene: () => any
  getDialogue: () => any
  /** 场景与台词全集：按 ID 还原存档位置时使用；未装载时缺省，退回下标 */
  getScenes?: () => any[]
  getAllDialogues?: () => Record<string | number, any[]>
  getCoverUrl: () => string
  sceneTitleOf: (scene: any) => string
  textOf: (dialogue: any) => string
  initVariableValues: () => void
  /** 暂停推进，恢复后只对目标台词豁免一次跳过已读。 */
  prepareRestore?: () => void
  /** 存档所在场景已被移除，按新作品的起始条件重新定位。 */
  recoverStart?: () => void
  clearLineSnapshots: () => void
  syncProjectMeta: (immediate?: boolean) => void
  startTyping: () => void
  applyVolumes: () => void
  stopBackgroundMusic: () => void
  exitToHome: () => void
  t: (key: string, params?: Record<string, any>) => string
}

export interface ResolveSavePositionParams {
  sceneId?: number | string | null
  contentId?: number | string | null
  sceneIndex?: number | string
  dialogueIndex?: number | string
  scenes: any[]
  allDialogues: Record<string | number, any[]>
}

/**
 * 把存档里的位置还原成当前剧情树下的下标。
 *
 * 优先级：content_id（作者插删场景后下标会漂移，content_id 不会）→ scene_id
 * （台词被删时至少停在原场景）。只有未保存 ID 的老存档才可按有效下标定位。
 */
interface SavePosition {
  sceneIndex: number
  dialogueIndex: number
  missing?: boolean
}

export const resolveSavePosition = (params: ResolveSavePositionParams): SavePosition => {
  const { scenes, allDialogues } = params
  const sceneList = scenes || []
  const fallbackSceneIndex = Number(params.sceneIndex ?? 0)
  const fallbackDialogueIndex = Number(params.dialogueIndex ?? 0)

  const wantedContent = Number(params.contentId) || 0
  if (wantedContent) {
    for (let i = 0; i < sceneList.length; i++) {
      const nodes = allDialogues?.[sceneList[i]?.scene_id] || []
      const j = nodes.findIndex((node: any) => Number(node?.content_id) === wantedContent)
      if (j >= 0) return { sceneIndex: i, dialogueIndex: j }
    }
  }

  const wantedScene = Number(params.sceneId) || 0
  if (wantedScene) {
    const i = sceneList.findIndex((scene: any) => Number(scene?.scene_id) === wantedScene)
    if (i >= 0) {
      const nodes = allDialogues?.[sceneList[i]?.scene_id] || []
      if (nodes.length) {
        const index = Number.isInteger(fallbackDialogueIndex) ? fallbackDialogueIndex : 0
        return { sceneIndex: i, dialogueIndex: Math.min(Math.max(index, 0), nodes.length - 1) }
      }
    }
  }

  if (!wantedContent && !wantedScene && sceneList[fallbackSceneIndex]) {
    const nodes = allDialogues?.[sceneList[fallbackSceneIndex].scene_id] || []
    if (nodes[fallbackDialogueIndex]) {
      return { sceneIndex: fallbackSceneIndex, dialogueIndex: fallbackDialogueIndex }
    }
  }
  return { sceneIndex: 0, dialogueIndex: 0, missing: true }
}

// 旧版本使用 current* 字段。空对象或非数值位置不能按默认的 0 号台词覆盖现有进度。
function normalizeSave(state: Record<string, any>) {
  if (!state || typeof state !== 'object' || Array.isArray(state)) return
  const index = (value: unknown, minimum = 0) => {
    if (typeof value !== 'number' && !(typeof value === 'string' && /^\d+$/.test(value))) return
    const parsed = Number(value)
    return Number.isSafeInteger(parsed) && parsed >= minimum ? parsed : undefined
  }
  const scene_id = index(state.currentSceneId ?? state.scene_id, 1)
  const content_id = index(state.currentContentId ?? state.content_id, 1)
  const sceneIndex = index(state.currentSceneIndex ?? state.sceneIndex)
  const dialogueIndex = index(state.currentDialogueIndex ?? state.dialogueIndex)
  if (!scene_id && !content_id && sceneIndex == null && dialogueIndex == null) return
  return { ...state, scene_id, content_id, sceneIndex, dialogueIndex }
}

export function usePlayerProgress(ctx: PlayerProgressContext) {
  const storage = ctx.storage ?? createPlayerStorage(ctx.projectId)
  const progressKey = () => storage.key('progress')

  const resolvePosition = (state: Record<string, any>): SavePosition => {
    const scenes = typeof ctx.getScenes === 'function' ? ctx.getScenes() : []
    if (!scenes || !scenes.length) {
      return {
        sceneIndex: Number(state.sceneIndex) || 0,
        dialogueIndex: Number(state.dialogueIndex) || 0,
      }
    }
    return resolveSavePosition({
      sceneId: state.scene_id,
      contentId: state.content_id,
      sceneIndex: state.sceneIndex,
      dialogueIndex: state.dialogueIndex,
      scenes,
      allDialogues: typeof ctx.getAllDialogues === 'function' ? ctx.getAllDialogues() : {},
    })
  }

  const recoverStart = () => {
    // 丢失的路线不能把旧变量和结算标记套到另一条台词，也不回写存档或跨周目元数据。
    ctx.prepareRestore?.()
    ctx.setSceneIndex(0)
    ctx.setDialogueIndex(0)
    ctx.setHistory([])
    ctx.setVariables({})
    ctx.initVariableValues()
    ctx.setLastEffectKey('')
    ctx.setEndings(new Set())
    ctx.clearLineSnapshots()
    ctx.recoverStart?.()
    ElMessage.warning(ctx.t('save.positionMissing'))
  }

  const saveProgress = (silent = false) => {
    if (!storage.active()) return false
    try {
      const scene = ctx.getScene() || {}
      const dialogue = ctx.getDialogue() || {}
      const progressData = {
        projectId: ctx.projectId(),
        currentSceneIndex: ctx.getSceneIndex(),
        currentDialogueIndex: ctx.getDialogueIndex(),
        currentSceneId: scene.scene_id ?? null,
        currentContentId: dialogue.content_id ?? null,
        historyDialogues: packHistory(ctx.getHistory()),
        playthrough: ctx.getPlaythrough(),
        variables: { ...ctx.getVariables() },
        lastEffectKey: ctx.getLastEffectKey(),
        triggeredEndings: [...ctx.getEndings()],
        saveTime: new Date().toISOString(),
      }
      localStorage.setItem(progressKey(), JSON.stringify(progressData))
      if (!silent) ElMessage.success(ctx.t('save.saved'))
      return true
    } catch (error) {
      console.error('保存进度失败:', error)
      if (!silent) ElMessage.error(ctx.t('save.saveFailed'))
      return false
    }
  }

  const currentSaveSummary = () => {
    const title = ctx.sceneTitleOf(ctx.getScene()) || ctx.t('save.unnamedScene')
    const text = String(ctx.textOf(ctx.getDialogue()) || '').replace(/\s+/g, ' ').slice(0, 24)
    return text ? `${title} · ${text}` : title
  }

  const buildSaveState = () => {
    const scene = ctx.getScene() || {}
    const dialogue = ctx.getDialogue() || {}
    return {
      sceneIndex: ctx.getSceneIndex(),
      dialogueIndex: ctx.getDialogueIndex(),
      historyDialogues: packHistory(ctx.getHistory()),
      variables: { ...ctx.getVariables() },
      lastEffectKey: ctx.getLastEffectKey(),
      triggeredEndings: [...ctx.getEndings()],
      playthrough: ctx.getPlaythrough(),
      scene_id: scene.scene_id || null,
      content_id: dialogue.content_id || null,
      scene_title: scene.title || '',
      thumbnail_url: scene.background_url || ctx.getCoverUrl() || '',
      savedAt: new Date().toISOString(),
    }
  }

  // 本地续读和存档槽位共用位置、历史、变量、结局还原逻辑，避免旧档沿用上一路线的状态。
  const restore = (state: Record<string, any>) => {
    const position = resolvePosition(state)
    if (position.missing) {
      recoverStart()
      return false
    }
    const history = unpackHistory(state.historyDialogues, ctx.getScenes?.() || [],
      ctx.getAllDialogues?.() || {}, ctx.t('history.unavailable'))
    const variables = state.variables
    const hasVariables = variables && typeof variables === 'object' && !Array.isArray(variables)
    ctx.prepareRestore?.()
    ctx.setSceneIndex(position.sceneIndex)
    ctx.setDialogueIndex(position.dialogueIndex)
    ctx.setHistory(history)
    ctx.setVariables(hasVariables ? { ...variables } : {})
    ctx.setLastEffectKey(typeof state.lastEffectKey === 'string' ? state.lastEffectKey : '')
    const endings = state.triggeredEndings ?? state.triggered_endings
    ctx.setEndings(new Set(Array.isArray(endings) ? endings : []))
    const playthrough = Number(state.playthrough)
    if (Number.isSafeInteger(playthrough) && playthrough > 0) {
      ctx.setPlaythrough(playthrough)
      try {
        localStorage.setItem(ctx.playthroughKey(), String(playthrough))
      } catch (_) { /* ignore */ }
    }
    ctx.initVariableValues()
    ctx.clearLineSnapshots()
    if (hasVariables) ctx.syncProjectMeta(true)
    return true
  }

  const replay = async () => {
    await nextTick()
    if (!storage.active()) return false
    ctx.startTyping()
    ctx.applyVolumes()
    return true
  }

  const applySaveState = async (state: Record<string, any>) => {
    const saved = normalizeSave(state)
    if (!saved) throw new Error('云端存档缺少有效位置')
    if (!storage.active() || !restore(saved) || !(await replay())) return false
    // 读档后同步本地进度，避免刷新时回到读档前的旧位置
    saveProgress(true)
  }

  const {
    saves,
    saveDialogVisible,
    isRestoring,
    loadingSaves,
    pendingSlots,
    openSaveDialog,
    saveToSlot,
    loadFromSlot,
    deleteSlot,
  } = useSaveSlots({
    projectId: () => Number(ctx.projectId()),
    capture: () => ({ state: buildSaveState(), summary: currentSaveSummary() }),
    apply: applySaveState,
    onCloudSaveFailed: () => saveProgress(true),
    onCloudLoadFailed: async () => {
      const result = loadProgress(true)
      if (result === 'restored') return replay()
      return result === 'restarted'
    },
    canUseCloud: () => storage.active() && canUseCloudWrites(),
    t: ctx.t,
  })

  const loadProgress = (fallback = false) => {
    if (!storage.active()) return
    try {
      const stored = localStorage.getItem(progressKey())
      if (!stored) return
      const saved = JSON.parse(stored)
      if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return
      if (saved?.projectId != null && Number(saved.projectId) !== ctx.projectId()) return
      const normalized = normalizeSave(saved)
      if (!normalized) return
      const restored = restore(normalized)
      if (!restored) return 'restarted'
      if (fallback) ElMessage.warning(ctx.t('save.localRestored'))
      else ElMessage.success(ctx.t('toast.progressLoaded'))
      return 'restored'
    } catch (error) {
      console.error('加载进度失败:', error)
    }
  }

  const exitGame = async () => {
    const confirmed = await confirmAction(ctx.t('toast.exitConfirm'), {
      title: ctx.t('toast.exitTitle'),
      confirmButtonText: ctx.t('toast.exitBtn'),
      cancelButtonText: ctx.t('common.cancel'),
    })
    if (!confirmed) {
      ElMessage.info(ctx.t('toast.exitCancelled'))
      return
    }
    ctx.stopBackgroundMusic()
    ctx.exitToHome()
  }

  return {
    saves,
    saveDialogVisible,
    isRestoring,
    loadingSaves,
    pendingSlots,
    saveProgress,
    loadProgress,
    exitGame,
    openSaveDialog,
    saveToSlot,
    loadFromSlot,
    deleteSlot,
  }
}
