/**
 * 台词列表的增删改排序：本地变更 + 服务端落库。
 *
 * 组件只负责「哪个按钮传哪个 index」；这里统一处理撤销快照（pushHistory）、
 * 脏标记、草稿清理的先后顺序，删除已落库台词时清空撤销栈（服务端级联删除
 * 无法回滚），以及保存后用服务端返回值回填并保留本地的分支 / 数值变化。
 */
import { encodeChoices, loadChoices } from './sceneChoices'
import { ElMessage } from 'element-plus'
import { confirmAction } from '@/utils/confirm'
import type { Ref } from 'vue'
import { formatErrorMessage } from '@/utils/errorMessage'

/** 新台词的本地草稿（content_id 由后端保存后返回）。纯函数。 */
export const createDialogueDraft = (scene: any, orderNum: number) => ({
  project_id: scene?.project_id,
  scene_id: scene?.scene_id,
  content_type: '对话',
  content_text: '',
  order_num: orderNum,
  character_id: '',
  avatar_id: '',
})

/** 按数组顺序重排 order_num（1..n）。纯函数，原地写入并返回同一数组。 */
export const renumberDialogues = (list: any[]) => {
  list.forEach((d, i) => {
    d.order_num = i + 1
  })
  return list
}

/** 与相邻台词交换位置；index 越界返回 false 且不改动列表。纯函数。 */
export const moveDialogue = (list: any[], index: number, direction: 'up' | 'down') => {
  if (!Number.isInteger(index) || index < 0 || index >= list.length) return false
  const target = direction === 'up' ? index - 1 : index + 1
  if (target < 0 || target >= list.length) return false
  const temp = list[index]
  list[index] = list[target]
  list[target] = temp
  renumberDialogues(list)
  return true
}

/** 保存后回填：服务端字段优先，本地已加载的分支 / 数值变化保留。纯函数。 */
export const mergeSavedDialogue = (previous: any, saved: any) => ({
  ...saved,
  _choices: previous?._choices,
  _effects: previous?._effects,
  ...(previous?._replaceIds ? { _replaceIds: previous._replaceIds } : {}),
  ...(previous?._choicesFailed ? { _choicesFailed: true } : {}),
})

/** 取已落库台词的 id 列表（跳过新增未保存的），作为重排接口入参。纯函数。 */
export const savedDialogueIds = (list: any[]) =>
  list.filter(d => d.content_id).map(d => d.content_id)

// 译文和校对标志单独落库，保存期间继续输入也需要回填这两项。
function syncReview(row: any, saved: any) {
  if (saved.review) row.review = saved.review
  if (saved.translations) row.translations = saved.translations
}

/** 去掉指定台词的数值变化记录，返回新对象（不修改入参）。纯函数。 */
export const omitDialogueEffects = (effects: Record<string, any>, contentId: any) => {
  const rest = { ...effects }
  delete rest[contentId]
  return rest
}

export interface SceneDialogueListContext {
  dialogues: Ref<any[]>
  scene: Ref<any>
  projectId: Ref<any>
  getSceneId: () => string | number
  loading: Ref<boolean>
  dirty: Ref<boolean>
  onSaved?: (rows: any[], pendingEdits: boolean) => void
  clearHistory: () => void
  projectNodes: Ref<any[]>
  effectsMap: Ref<Record<string, any>>
  pushHistory: () => void
  markDirty: () => void
  clearDraft: () => void
  clearSelection: () => void
  saveDialogues: (dialogue: any) => Promise<any>
  deleteDialogueApi: (contentId: any) => Promise<any>
  reorderDialoguesApi: (sceneId: number, contentIds: any[]) => Promise<any>
  saveSceneScript: (sceneId: number, dialogues: any[], replaceIds?: number[]) => Promise<any[]>
}

export function useSceneDialogueList(ctx: SceneDialogueListContext) {
  const { dialogues, scene, projectId, loading, dirty, projectNodes, effectsMap } = ctx

  // 换角色后旧的立绘不再适用，清空 avatar_id 让用户重新选择
  const handleCharacterChange = (index: number) => {
    ctx.pushHistory()
    ctx.markDirty()
    if (dialogues.value[index]) dialogues.value[index].avatar_id = ''
  }

  const addNewDialogue = () => {
    ctx.pushHistory()
    ctx.markDirty()
    ctx.clearSelection()
    dialogues.value.push(createDialogueDraft(scene.value, dialogues.value.length + 1))
  }

  const saveDialogue = async (index: number) => {
    if (loading.value) return
    try {
      loading.value = true
      const dialogue = dialogues.value[index]
      if (!dialogue) return
      dialogue.order_num = index + 1
      const isNew = !dialogue.content_id
      const before = JSON.stringify(dialogue)
      const saved = await ctx.saveDialogues(dialogue)
      // 网络请求期间可移动行或继续输入，不能按原下标覆盖其他台词。
      const currentIndex = dialogues.value.indexOf(dialogue)
      if (currentIndex < 0) return
      const pending = before !== JSON.stringify(dialogue)
      if (pending) {
        dialogue.content_id = saved.content_id
        delete dialogue._copySourceId
        syncReview(dialogue, saved)
        ctx.markDirty()
      } else {
        dialogues.value[currentIndex] = mergeSavedDialogue(dialogue, saved)
      }
      if (isNew && saved.content_id) {
        ctx.clearHistory()
        if (!pending) ctx.markDirty()
      }
      // 新保存的节点要能立刻作为其它节点的跳转目标
      if (saved?.content_id && !projectNodes.value.some(n => n.content_id === saved.content_id)) {
        projectNodes.value.push({ ...saved, scene_title: scene.value?.title })
      }
      if (pending) ElMessage.info('保存期间有新改动，已保留草稿，请再次保存')
      else ElMessage.success('对话保存成功')
    } catch (err: any) {
      console.error('保存对话失败:', err)
      ElMessage.error(formatErrorMessage('保存对话失败', err))
    } finally {
      loading.value = false
    }
  }

  const saveAllDialogues = async () => {
    if (loading.value || !dialogues.value.length) return false
    loading.value = true
    try {
      const original = dialogues.value.slice()
      const before = JSON.stringify(original)
      const replaceIds = original.flatMap(d => d._replaceIds || [])
      const payload = original.map(({ _choices, _effects, _choicesFailed, _replaceIds, review, ...line }, i) => {
        const item: any = { ...line, order_num: i + 1 }
        if (line.content_type === '选择' && (_choicesFailed || Array.isArray(_choices))) {
          item.choices = encodeChoices(original[i])
        }
        if (Array.isArray(_effects)) {
          // 加载失败或仅渲染出的空列表不能当成主动清空。
          const initial = effectsMap.value[line.content_id]
          const values = (items: any[]) => items.map(e => ({ variable_id: e.variable_id, delta: e.delta }))
          const changes = values(_effects)
          const baseline = Array.isArray(initial) ? values(initial) : []
          if (JSON.stringify(changes) !== JSON.stringify(baseline)) item.effects = changes
        }
        return item
      })
      const saved = await ctx.saveSceneScript(Number(ctx.getSceneId()), payload,
        replaceIds.length ? replaceIds : undefined)
      if (saved?.length !== original.length) throw new Error('保存响应不完整，请重新载入核对')
      const changed = before !== JSON.stringify(dialogues.value)
      ctx.onSaved?.(saved, changed)
      if (replaceIds.length) {
        const removed = new Set(replaceIds)
        projectNodes.value = projectNodes.value.filter(n => !removed.has(n.content_id))
        for (const id of removed) delete effectsMap.value[id]
      }
      // 首次落库改变了服务端的节点集合。旧快照没有新 ID，不能据此删除已保存台词。
      const structureChanged = replaceIds.length || original.some((d, i) => !d.content_id && saved[i].content_id)
      const nodes = new Map(projectNodes.value.map(n => [n.content_id, n]))
      saved.forEach(({ choices, effects, _merged, ...line }, i) => {
        const row = original[i]
        delete row._replaceIds
        delete row._copySourceId
        row.content_id = line.content_id
        if (changed) syncReview(row, line)
        if (effects) effectsMap.value[line.content_id] = effects
        if (!changed) {
          Object.assign(row, line)
          if (choices) row._choices = loadChoices(choices)
          if (line.content_type !== '选择') {
            delete row._choices
            delete row._choicesFailed
          }
          if (effects) row._effects = effects.map((e: any) => ({ ...e }))
        } else if (choices) {
          for (const branch of choices) {
            const opt = row._choices?.find((c: any) => c.target_content_id === branch.target_content_id)
            if (opt && !opt.path_id) opt.path_id = branch.path_id
          }
        }
        const node = nodes.get(line.content_id)
        if (node) Object.assign(node, line)
        else projectNodes.value.push({ ...line, scene_title: scene.value?.title })
      })
      const merged = saved.some(row => row._merged)
      if (structureChanged || merged) ctx.clearHistory()
      if (changed) {
        ctx.markDirty()
        ElMessage.info('保存期间有新改动，已保留草稿，请再次保存')
      } else {
        ctx.clearDraft()
        ElMessage.success(merged ? '已保存，并保留了其他窗口修改的台词' : '已保存全部对话、分支和数值变化')
      }
      return !changed
    } catch (err: any) {
      ctx.markDirty()
      ElMessage.error(formatErrorMessage('保存失败', err))
      return false
    } finally {
      loading.value = false
    }
  }

  const deleteDialogue = async (index: number) => {
    const dialogue = dialogues.value[index]
    if (!dialogue) return

    const transferReplaceIds = () => {
      if (dialogue._replaceIds && dialogues.value.length) {
        dialogues.value[0]._replaceIds = dialogue._replaceIds
      }
    }
    // 已落库的台词：服务端删除会级联清理分支/数值/演出/结局/已读，
    // 前端撤销无法把它们一起恢复，所以必须先确认，并清空本地撤销栈。
    if (dialogue.content_id) {
      const confirmed = await confirmAction(
        '删除这条台词会同时删除它的分支、数值变化、演出指令、结局与已读记录，且无法撤销。确定删除？',
        { title: '删除台词', confirmButtonClass: 'el-button--danger' },
      )
      if (!confirmed) return
      const hadUnsaved = dirty.value
      try {
        await ctx.deleteDialogueApi(dialogue.content_id)
        projectNodes.value = projectNodes.value.filter(n => n.content_id !== dialogue.content_id)
        effectsMap.value = omitDialogueEffects(effectsMap.value, dialogue.content_id)
        dialogues.value.splice(index, 1)
        transferReplaceIds()
        renumberDialogues(dialogues.value)
        ctx.clearSelection()
        // 旧快照里还带着已删除的节点，继续撤销会造出服务端不存在的“幽灵节点”
        ctx.clearHistory()
        if (hadUnsaved) ctx.markDirty()
        else ctx.clearDraft()
        ElMessage.success('台词已删除（不可撤销，可用项目版本回滚恢复）')
      } catch (err: any) {
        console.error('删除对话失败:', err)
        ElMessage.error(formatErrorMessage('删除对话失败', err))
      }
      return
    }

    // 尚未保存的新台词：只改本地，保留撤销能力
    ctx.pushHistory()
    ctx.markDirty()
    dialogues.value.splice(index, 1)
    transferReplaceIds()
    renumberDialogues(dialogues.value)
    ctx.clearSelection()
  }

  const moveDialogueUp = (index: number) => {
    if (index <= 0) return
    ctx.pushHistory()
    ctx.markDirty()
    moveDialogue(dialogues.value, index, 'up')
    ctx.clearSelection()
  }

  const moveDialogueDown = (index: number) => {
    if (index >= dialogues.value.length - 1) return
    ctx.pushHistory()
    ctx.markDirty()
    moveDialogue(dialogues.value, index, 'down')
    ctx.clearSelection()
  }

  const reorderDialogues = async () => {
    if (loading.value) return
    try {
      loading.value = true
      const orderedContentIds = dialogues.value.map(d => d.content_id)
      if (orderedContentIds.some(id => !id)) {
        ElMessage.warning('有新台词，请使用保存全部来保存顺序')
        return
      }
      const response = await ctx.reorderDialoguesApi(Number(ctx.getSceneId()), orderedContentIds)
      if (response.success) {
        // 重排只改变顺序，保留尚未提交的文案、分支配图和数值草稿。
        const byId = new Map(dialogues.value.map(d => [d.content_id, d]))
        dialogues.value = response.data.map((saved: any) => ({
          ...saved, ...byId.get(saved.content_id), order_num: saved.order_num,
        }))
        ElMessage.success('对话已重新排序并保存')
      } else {
        ElMessage.error(formatErrorMessage('重新排序失败', response))
      }
    } catch (err: any) {
      console.error('重新排序失败:', err)
      ElMessage.error(formatErrorMessage('重新排序失败', err, '网络错误'))
    } finally {
      loading.value = false
    }
  }

  return {
    handleCharacterChange,
    addNewDialogue,
    saveDialogue,
    saveAllDialogues,
    deleteDialogue,
    moveDialogueUp,
    moveDialogueDown,
    reorderDialogues,
  }
}
