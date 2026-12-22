/**
 * 云端存档管理。每个槽位的写入和删除按请求顺序执行，互不影响其他槽位。
 * 读取期间不覆盖自动存档，账号或作品发生变化时丢弃迟到的结果。
 */
import { getCurrentScope, onScopeDispose, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmAction } from '@/utils/confirm'
import { listSaves, getSave, putSave, deleteSave } from '@/api/save'
import type { SaveSlotInfo } from '@/api/save'

export interface SaveSlotsContext {
  projectId: () => number
  capture: () => { state: Record<string, any>; summary: string }
  /** false 表示原位置失效，播放器已提示恢复方式。 */
  apply: (state: Record<string, any>) => Promise<void | boolean> | void | boolean
  /** false 表示本地回退也未成功。 */
  onCloudSaveFailed: () => void | boolean
  onCloudLoadFailed: () => Promise<void | boolean> | void | boolean
  canUseCloud?: () => boolean
  t: (key: string, params?: Record<string, any>) => string
}

export function useSaveSlots(ctx: SaveSlotsContext) {
  const saves = ref<SaveSlotInfo[]>([])
  const saveDialogVisible = ref(false)
  const isRestoring = ref(false)
  const loadingSaves = ref(false)
  const pendingSlots = ref(new Set<number>())
  const writes = new Map<number, Promise<void>>()
  const changes = new Map<number, number>()
  let listVersion = 0
  let loadVersion = 0
  let disposed = false
  if (getCurrentScope()) onScopeDispose(() => { disposed = true })

  const active = (id: number) => !disposed && id === ctx.projectId() && (ctx.canUseCloud?.() ?? true)
  const sortBySlot = (a: SaveSlotInfo, b: SaveSlotInfo) => a.slot - b.slot
  const updateSlot = (slot: number, info?: SaveSlotInfo) => {
    changes.set(slot, (changes.get(slot) || 0) + 1)
    const rows = saves.value.filter(s => s.slot !== slot)
    if (info) rows.push(info)
    saves.value = rows.sort(sortBySlot)
  }

  const refreshSaves = async () => {
    const id = ctx.projectId()
    const request = ++listVersion
    if (!active(id)) {
      saves.value = []
      loadingSaves.value = false
      return
    }
    const before = new Map(changes)
    loadingSaves.value = true
    try {
      const rows = await listSaves(id)
      if (request !== listVersion || !active(id)) return
      // 只采用请求期间未被本地操作修改的槽位，包括刚被删除的空位。
      const changed = (s: SaveSlotInfo) => changes.get(s.slot) !== before.get(s.slot)
      saves.value = [...rows.filter(s => !changed(s)), ...saves.value.filter(changed)].sort(sortBySlot)
    } catch (e) {
      console.warn('读取云端存档失败:', e)
    } finally {
      if (request === listVersion) loadingSaves.value = false
    }
  }

  const openSaveDialog = () => {
    if (!active(ctx.projectId())) {
      ElMessage.info(ctx.t('save.loginRequired'))
      return
    }
    saveDialogVisible.value = true
    void refreshSaves()
  }

  const queueWrite = async (slot: number, run: () => Promise<void>) => {
    pendingSlots.value.add(slot)
    const previous = writes.get(slot)
    const task = previous ? previous.then(run, run) : run()
    writes.set(slot, task)
    try {
      await task
    } finally {
      if (writes.get(slot) === task) {
        pendingSlots.value.delete(slot)
        writes.delete(slot)
      }
    }
  }

  const saveToSlot = async (slot: number, silent = false) => {
    const id = ctx.projectId()
    if (!active(id)) {
      if (!silent) ElMessage.info(ctx.t('save.loginRequired'))
      return
    }
    if (isRestoring.value || (!silent && pendingSlots.value.has(slot))) return
    // 在点击时采集，排队期间玩家可能已前往另一个场景。
    let snapshot: ReturnType<SaveSlotsContext['capture']>
    try {
      snapshot = ctx.capture()
    } catch (e) {
      console.warn('采集存档失败:', e)
      if (!silent) ElMessage.error(ctx.t('save.saveFailed'))
      return
    }
    const { state, summary } = snapshot
    return queueWrite(slot, async () => {
      if (!active(id)) return
      try {
        const info = await putSave(id, slot, state, summary)
        if (!active(id)) return
        updateSlot(slot, info)
        if (!silent) ElMessage.success(ctx.t(slot === 0 ? 'save.autoSaved' : 'save.saved'))
      } catch (e) {
        if (!active(id)) return
        console.warn('云端存档失败，回退到本地:', e)
        const saved = ctx.onCloudSaveFailed()
        if (silent) return
        if (saved === false) ElMessage.error(ctx.t('save.saveFailed'))
        else ElMessage.warning(ctx.t('save.cloudSaveFailed'))
      }
    })
  }

  // 关闭面板表示放弃尚未返回的读档。再打开同一作品也不能应用过期位置。
  watch(saveDialogVisible, visible => {
    if (!visible && isRestoring.value) {
      loadVersion++
      isRestoring.value = false
    }
  }, { flush: 'sync' })

  const loadFromSlot = async (slot: number) => {
    const id = ctx.projectId()
    if (!active(id) || isRestoring.value || pendingSlots.value.has(slot)) return
    const request = ++loadVersion
    const current = () => request === loadVersion && active(id)
    isRestoring.value = true
    try {
      const detail = await getSave(id, slot)
      if (!current()) return
      const restored = await ctx.apply(detail.state || {})
      if (!current()) return
      if (restored !== false) ElMessage.success(ctx.t('save.loaded'))
      saveDialogVisible.value = false
    } catch (e) {
      if (!current()) return
      console.warn('读取云端存档失败，尝试本地:', e)
      const restored = await ctx.onCloudLoadFailed()
      if (!current()) return
      if (restored === false) ElMessage.error(ctx.t('save.loadFailed'))
      else saveDialogVisible.value = false
    } finally {
      if (request === loadVersion) isRestoring.value = false
    }
  }

  const deleteSlot = async (slot: number) => {
    const id = ctx.projectId()
    if (!active(id) || isRestoring.value || pendingSlots.value.has(slot)) return
    const version = changes.get(slot)
    const confirmed = await confirmAction(ctx.t('save.deleteConfirm'), {
      title: ctx.t('save.deleteTitle'),
      confirmButtonText: ctx.t('save.delete'),
      cancelButtonText: ctx.t('common.cancel'),
    })
    if (!confirmed || !active(id) || isRestoring.value || pendingSlots.value.has(slot) || version !== changes.get(slot)) return
    return queueWrite(slot, async () => {
      try {
        await deleteSave(id, slot)
        if (!active(id)) return
        updateSlot(slot)
        ElMessage.success(ctx.t('save.deleted'))
      } catch (e) {
        if (!active(id)) return
        console.warn('删除存档失败:', e)
        ElMessage.error(ctx.t('save.deleteFailed'))
      }
    })
  }

  return {
    saves, saveDialogVisible, isRestoring, loadingSaves, pendingSlots,
    refreshSaves, openSaveDialog, saveToSlot, loadFromSlot, deleteSlot,
  }
}
