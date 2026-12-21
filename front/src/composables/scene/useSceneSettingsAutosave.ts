/** 场景设置与剧情锁按字段比较读取基线，一次提交，出现分歧时暂停自动保存。 */
import { computed, ref, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { saveEditorSettings, type EditorSettings } from '@/api/scenes'
import { createProjectVersion } from '@/api/version'
import { formatErrorMessage } from '@/utils/errorMessage'
import { confirmChoice } from '@/utils/confirm'
import { createSceneDrafts } from './sceneDrafts'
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
    ? data.lock === null || (Array.isArray(data.lock?.items) && data.lock.items.every((c: any) =>
        typeof c?.variable === 'string' && typeof c.op === 'string' && Number.isFinite(c.value)))
    : typeof data[k] === 'string')
}

export function useSceneSettingsAutosave(ctx: SceneSettingsAutosaveContext) {
  const drafts = createSceneDrafts(ctx, 'settings')
  const sceneDirty = ref(false)
  const sceneSaving = ref(false)
  const conflictKeys = ref<Field[]>([])
  let baseline: EditorSettings
  let loadedScene = 0
  let generation = 0
  let sceneSaveTimer: ReturnType<typeof setTimeout> | undefined
  let sceneSaveQueued = false
  let inFlight: EditorSettings | null = null
  let disposed = false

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
    inFlight = null
    conflictKeys.value = []
    sceneSaveQueued = false
    sceneSaving.value = false
    sceneDirty.value = false
  }

  const scheduleSceneSave = () => {
    cancelScheduledSave()
    if (disposed || conflictKeys.value.length) return
    sceneSaveTimer = setTimeout(() => {
      sceneSaveTimer = undefined
      if (sceneDirty.value) void persistSceneSettings({ silent: true, version: false })
    }, 1200)
  }

  const refreshSceneDirty = () => {
    if (disposed || !ctx.getSceneReady() || !baseline || loadedScene !== Number(ctx.sceneId())) return
    const local = read()
    conflictKeys.value = conflictKeys.value.filter(k => !same(local[k], baseline[k]))
    // 保存途中又改回原值时，也保留这次输入，以防前一次请求先落库。
    const base = { ...baseline }
    if (inFlight) {
      for (const k of keys) {
        if (same(local[k], baseline[k])) Object.assign(base, { [k]: inFlight[k] })
      }
    }
    sceneDirty.value = keys.some(k => !same(local[k], base[k]))
    if (sceneDirty.value) {
      drafts.save({ local, base, conflicts: conflictKeys.value })
      scheduleSceneSave()
    } else {
      drafts.clear()
      cancelScheduledSave()
    }
  }

  const applyField = (field: Field, source: EditorSettings) => {
    if (field === 'lock') ctx.applyLock(source.lock)
    else ctx.scene.value[field] = source[field]
  }

  const maybeRestoreSettingsDraft = async () => {
    if (disposed || sceneDirty.value || !baseline || !ctx.getSceneReady()) return false
    const entry = drafts.latest()
    if (!entry || !isSettings(entry.data.base) || !isSettings(entry.data.local)) return false
    const { base, local, conflicts } = entry.data
    const changed = keys.filter(k => !same(base[k], local[k]) && !same(baseline[k], local[k]))
    if (!changed.length) {
      drafts.clear(entry)
      return false
    }
    // 之前已提示过的冲突即使基线没再改变，也不能用恢复草稿替代逐项确认。
    const pending = changed.filter(k => !same(base[k], baseline[k]) ||
      (Array.isArray(conflicts) && conflicts.includes(k)))
    const epoch = generation
    const initial = currentSceneSnapshot()
    const note = pending.length ? `其中 ${pending.length} 项需要与服务器版本对比确认。` : ''
    const choice = await confirmChoice(
      `本机有 ${new Date(entry.data.at).toLocaleString()} 未保存的场景设置。${note}关闭弹窗可暂时保留。`,
      { title: '恢复场景设置', confirmButtonText: '恢复', cancelButtonText: '丢弃', type: 'info' },
    )
    if (choice === 'close' || disposed || epoch !== generation || sceneDirty.value || sceneSaving.value ||
      initial !== currentSceneSnapshot() || !drafts.adopt(entry)) return false
    if (choice === 'cancel') {
      drafts.clear()
      return false
    }
    for (const k of changed) applyField(k, local)
    conflictKeys.value = pending
    refreshSceneDirty()
    return true
  }

  const resolveSceneConflict = (key: Field, choice: 'local' | 'remote') => {
    if (!conflictKeys.value.includes(key) || loadedScene !== Number(ctx.sceneId())) return
    if (choice === 'remote') applyField(key, baseline)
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
      if (same(local[key], previous[key]) && same(local[key], sent[key])) applyField(key, baseline)
      else conflicts.push(key)
    }
    conflictKeys.value = conflicts
    refreshSceneDirty()
    if (conflicts.length) ElMessage.warning('场景设置有其他版本，请在「场景设置」中逐项确认')
  }

  const persistSceneSettings = async ({ silent = false, version = true } = {}) => {
    const sid = Number(ctx.sceneId())
    if (disposed || !sid || !ctx.getSceneReady() || !baseline || sid !== loadedScene) return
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
    inFlight = sent
    sceneSaving.value = true
    try {
      const response = await saveEditorSettings(sid, changes, baseline)
      if (!current()) return
      if (!isSettings(response)) throw new Error('场景设置保存响应不完整')
      inFlight = null
      if (disposed) {
        if (currentSceneSnapshot() === JSON.stringify(sent)) drafts.clear()
        return
      }
      reconcile(response, sent, true)
      if (!silent && !sceneDirty.value) ElMessage.success('场景设置保存成功')
      if (version && pid) createProjectVersion(pid, '保存场景设置').catch(() => {})
      ctx.onSaved()
    } catch (err: any) {
      if (!current() || disposed) return
      inFlight = null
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
        if (!disposed && queued && current() && sceneDirty.value && !conflictKeys.value.length) {
          void persistSceneSettings({ silent: true, version: false })
        }
      }
    }
  }

  const saveSceneSettings = () => persistSceneSettings({ silent: false, version: true })
  const disposeSettings = () => {
    if (disposed) return
    refreshSceneDirty()
    cancelScheduledSave()
    if (sceneDirty.value && !sceneSaving.value) void persistSceneSettings({ silent: true, version: false })
    disposed = true
  }

  return {
    sceneDirty, sceneSaving, sceneConflicts, resolveSceneConflict,
    currentSceneSnapshot, resetSnapshot, refreshSceneDirty, scheduleSceneSave,
    cancelScheduledSave, persistSceneSettings, saveSceneSettings, maybeRestoreSettingsDraft, disposeSettings,
  }
}
