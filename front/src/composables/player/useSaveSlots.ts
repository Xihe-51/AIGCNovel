/**
 * 播放器云端存档：槽位列表、保存/读档/删除，云端失败时回退本地存档。
 *
 * 播放器状态通过 capture / apply 适配器注入，composable 只负责存档领域逻辑，
 * 不直接操作页面里的播放进度与舞台状态。
 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmAction } from '@/utils/confirm'
import { listSaves, getSave, putSave, deleteSave } from '@/api/save'

export interface SaveSlotsContext {
  projectId: () => number
  /** 采集当前播放状态与存档摘要 */
  capture: () => { state: Record<string, any>; summary: string }
  /** 恢复播放状态。返回 false 表示原位置失效，播放器已单独提示恢复方式。 */
  apply: (state: Record<string, any>) => Promise<void | boolean> | void | boolean
  /** 云端保存失败时回退本地 */
  onCloudSaveFailed: () => void
  /** 云端读取失败时回退本地 */
  onCloudLoadFailed: () => void
  /**
   * 是否可用云端存档（免登录试玩返回 false，只保留本地进度）。
   * 缺省视为可用，便于已有调用方与单元测试保持原行为。
   */
  canUseCloud?: () => boolean
  t: (key: string, params?: Record<string, any>) => string
}

export function useSaveSlots(ctx: SaveSlotsContext) {
  const saves = ref<any[]>([])
  const saveDialogVisible = ref(false)
  const isRestoring = ref(false)
  const loadingSaves = ref(false)

  const cloudEnabled = () => (ctx.canUseCloud ? ctx.canUseCloud() : true)

  const refreshSaves = async () => {
    if (!cloudEnabled()) {
      saves.value = []
      return
    }
    loadingSaves.value = true
    try {
      saves.value = await listSaves(ctx.projectId())
    } catch (e) {
      console.warn('读取云端存档失败:', e)
    } finally {
      loadingSaves.value = false
    }
  }

  const openSaveDialog = () => {
    // 匿名试玩没有云端槽位，直接提示登录，不打必然 401 的请求
    if (!cloudEnabled()) {
      ElMessage.info(ctx.t('save.loginRequired'))
      return
    }
    saveDialogVisible.value = true
    refreshSaves()
  }

  const saveToSlot = async (slot: number, silent = false) => {
    if (!cloudEnabled()) {
      if (!silent) ElMessage.info(ctx.t('save.loginRequired'))
      return
    }
    try {
      const { state, summary } = ctx.capture()
      const info = await putSave(ctx.projectId(), slot, state, summary)
      saves.value = [...saves.value.filter(s => s.slot !== slot), info]
        .sort((a, b) => a.slot - b.slot)
      if (!silent) {
        ElMessage.success(slot === 0 ? ctx.t('save.autoSaved') : ctx.t('save.saved'))
      }
    } catch (e) {
      console.warn('云端存档失败，回退到本地:', e)
      ctx.onCloudSaveFailed()
      if (!silent) ElMessage.warning(ctx.t('save.cloudSaveFailed'))
    }
  }

  const loadFromSlot = async (slot: number) => {
    try {
      isRestoring.value = true
      const detail = await getSave(ctx.projectId(), slot)
      const restored = await ctx.apply(detail.state || {})
      saveDialogVisible.value = false
      if (restored !== false) ElMessage.success(ctx.t('save.loaded'))
    } catch (e) {
      console.warn('读取云端存档失败，尝试本地:', e)
      ctx.onCloudLoadFailed()
      saveDialogVisible.value = false
    } finally {
      setTimeout(() => { isRestoring.value = false }, 300)
    }
  }

  const deleteSlot = async (slot: number) => {
    const confirmed = await confirmAction(ctx.t('save.deleteConfirm'), {
      title: ctx.t('save.deleteTitle'),
      confirmButtonText: ctx.t('save.delete'),
      cancelButtonText: ctx.t('common.cancel'),
    })
    if (!confirmed) return
    try {
      await deleteSave(ctx.projectId(), slot)
      saves.value = saves.value.filter(s => s.slot !== slot)
      ElMessage.success(ctx.t('save.deleted'))
    } catch (e) {
      console.warn('删除存档失败:', e)
      ElMessage.error(ctx.t('save.deleteFailed'))
    }
  }

  return {
    saves,
    saveDialogVisible,
    isRestoring,
    loadingSaves,
    refreshSaves,
    openSaveDialog,
    saveToSlot,
    loadFromSlot,
    deleteSlot,
  }
}
