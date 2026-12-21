/** 场景设置与剧情锁按字段比较读取基线，一次提交，出现分歧时暂停自动保存。 */
import { computed, ref, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { saveEditorSettings, type EditorSettings } from '@/api/scenes'
import { createProjectVersion } from '@/api/version'
import { formatErrorMessage } from '@/utils/errorMessage'
import { buildSceneLockPayload, normalizeSceneLock } from './useSceneLock'

export interface SceneSettingsAutosaveContext {
  sceneId: () => number | string
  scene: Ref<any>
  projectId: () => string
  getSceneReady: () => boolean
  buildLock: () => EditorSettings['lock']
  applyLock: (value: EditorSettings['lock']) => void
  onSaved: () => void
}

const keys = ['title', 'description', 'background_url', 'music_url', 'lock'] as const
type Field = typeof keys[number]
type FieldValue = EditorSettings[Field]
const same = (a: FieldValue, b: FieldValue) => a === b || JSON.stringify(a) === JSON.stringify(b)

function snapshot(scene: any, rawLock: unknown): EditorSettings {
  const { mode, items } = normalizeSceneLock(rawLock)
  return {
    title: scene?.title || '',
    description: scene?.description || '',
    background_url: scene?.background_url || '',
    music_url: scene?.music_url || '',
    lock: buildSceneLockPayload(mode, items),
  }
}

function isSettings(data: any): data is EditorSettings {
  return !!data && keys.every(k => k === 'lock'
    ? data.lock === null || Array.isArray(data.lock?.items)
    : typeof data[k] === 'string')
}

export function useSceneSettingsAutosave(ctx: SceneSettingsAutosaveContext) {
  const sceneDirty = ref(false)
  const sceneSaving = ref(false)
  const conflictKeys = ref<Field[]>([])
  let baseline: EditorSettings
  let loadedScene = 0
  let generation = 0
  let sceneSaveTimer: ReturnType<typeof setTimeout> | undefined
  let sceneSaveQueued = false

  const read = () => snapshot(ctx.scene.value, ctx.buildLock())
  const currentSceneSnapshot = () => JSON.stringify(read())
  const sceneConflicts = computed(() => {
    if (!conflictKeys.value.length) return []
    const local = read()
    return conflictKeys.value.map(key => ({ key, local: local[key], remote: baseline[key] }))
  })

  const cancelScheduledSave = () => {
    if (sceneSaveTimer !== undefined) clearTimeout(sceneSaveTimer)
    sceneSaveTimer = undefined
  }

  const resetSnapshot = () => {
    cancelScheduledSave()
    generation++
    loadedScene = Number(ctx.sceneId())
    baseline = read()
    conflictKeys.value = []
    sceneSaveQueued = false
    sceneSaving.value = false
    sceneDirty.value = false
  }

  const scheduleSceneSave = () => {
    cancelScheduledSave()
    if (conflictKeys.value.length) return
    sceneSaveTimer = setTimeout(() => {
      sceneSaveTimer = undefined
      if (sceneDirty.value) void persistSceneSettings({ silent: true, version: false })
    }, 1200)
  }

  const refreshSceneDirty = () => {
    if (!ctx.getSceneReady() || !baseline || loadedScene !== Number(ctx.sceneId())) return
    const local = read()
    conflictKeys.value = conflictKeys.value.filter(k => !same(local[k], baseline[k]))
    sceneDirty.value = keys.some(k => !same(local[k], baseline[k]))
    if (sceneDirty.value) scheduleSceneSave()
    else cancelScheduledSave()
  }

  const applyRemote = (field: Field) => {
    if (field === 'lock') ctx.applyLock(baseline.lock)
    else ctx.scene.value[field] = baseline[field]
  }

  const resolveSceneConflict = (key: Field, choice: 'local' | 'remote') => {
    if (!conflictKeys.value.includes(key) || loadedScene !== Number(ctx.sceneId())) return
    if (choice === 'remote') applyRemote(key)
    conflictKeys.value = conflictKeys.value.filter(k => k !== key)
    refreshSceneDirty()
    if (!sceneDirty.value) ctx.onSaved()
  }

  // 成功时以发出请求的那一刻为参照。被拒时整次没有落库，仍以读取时为参照。
  // 请求途中如果作者也编辑了远端刚改变的字段，同样需要确认，不能静默覆盖。
  const reconcile = (remote: EditorSettings, sent: EditorSettings, saved: boolean) => {
    const local = read()
    const previous = saved ? sent : baseline
    baseline = snapshot(remote, remote.lock)
    const conflicts: Field[] = []
    for (const key of keys) {
      if (same(local[key], baseline[key]) || same(previous[key], baseline[key])) continue
      if (same(local[key], previous[key]) && same(local[key], sent[key])) applyRemote(key)
      else conflicts.push(key)
    }
    conflictKeys.value = conflicts
    refreshSceneDirty()
    if (conflicts.length) ElMessage.warning('场景设置有其他版本，请在「场景设置」中逐项确认')
  }

  const persistSceneSettings = async ({ silent = false, version = true } = {}) => {
    const sid = Number(ctx.sceneId())
    if (!sid || !ctx.getSceneReady() || !baseline || sid !== loadedScene) return
    if (conflictKeys.value.length) {
      if (!silent) ElMessage.warning('请先处理场景设置中的版本冲突')
      return
    }
    if (sceneSaving.value) {
      if (silent) sceneSaveQueued = true
      else ElMessage.info('场景设置正在保存，请稍候')
      return
    }
    cancelScheduledSave()
    const pid = Number(ctx.projectId())
    const epoch = generation
    const current = () => epoch === generation && sid === Number(ctx.sceneId()) && pid === Number(ctx.projectId())
    const sent = read()
    const changes = Object.fromEntries(keys.filter(k => !same(sent[k], baseline[k])).map(k => [k, sent[k]]))
    sceneSaving.value = true
    try {
      const response = await saveEditorSettings(sid, changes, baseline)
      if (!current()) return
      if (!isSettings(response)) throw new Error('场景设置保存响应不完整')
      reconcile(response, sent, true)
      if (!silent && !sceneDirty.value) ElMessage.success('场景设置保存成功')
      if (version && pid) createProjectVersion(pid, '保存场景设置').catch(() => {})
      ctx.onSaved()
    } catch (err: any) {
      if (!current()) return
      const server = err?.response?.data?.data
      if (err?.response?.status === 409 && isSettings(server)) {
        reconcile(server, sent, false)
        return
      }
      if (silent) ElMessage.warning('场景设置自动保存失败，请手动保存')
      else ElMessage.error(formatErrorMessage('保存场景设置失败', err))
    } finally {
      if (epoch === generation) {
        sceneSaving.value = false
        const queued = sceneSaveQueued
        sceneSaveQueued = false
        if (queued && current() && sceneDirty.value && !conflictKeys.value.length) {
          void persistSceneSettings({ silent: true, version: false })
        }
      }
    }
  }

  const saveSceneSettings = () => persistSceneSettings({ silent: false, version: true })

  return {
    sceneDirty, sceneSaving, sceneConflicts, resolveSceneConflict,
    currentSceneSnapshot, resetSnapshot, refreshSceneDirty, scheduleSceneSave,
    cancelScheduledSave, persistSceneSettings, saveSceneSettings,
  }
}
