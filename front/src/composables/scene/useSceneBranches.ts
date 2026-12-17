/**
 * 场景编辑器的分支编排：选择项与自动跳转。
 *
 * 两者共用 branch_paths 表，只是形态不同：
 * 1. 「选择」节点：一条内容挂多条分支，各带文案 / 配图 / 显示条件，用户点选后跳转。
 * 2. 非「选择」节点：最多一条空文案分支，作为自动跳转边。
 *
 * 单独保存分支与保存整场共享选项序列化和后端事务逻辑。
 */
import { emptyCondition, loadChoices, encodeChoices, parseChoiceConditions } from './sceneChoices'
import type { Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { listBranches, createBranch, deleteBranch, saveNodeChoices } from '@/api/branch'
import { uploadSceneFile } from '@/api/scenes'
import {
  buildChoiceTargets,
  formatChoiceTargetLabel,
  hasChoiceCondition as hasChoiceConditionOf,
  jumpTargetOf as jumpTargetOfMap,
} from '@/utils/scene'
import { formatErrorMessage } from '@/utils/errorMessage'

export interface SceneBranchesContext {
  getChoiceBase?: (id: number) => any[] | undefined
  setChoiceBase?: (id: number, branches: any[]) => void
  projectId: Ref<string | number>
  dialogues: Ref<any[]>
  projectNodes: Ref<any[]>
  jumpMap: Ref<Record<string, any>>
  pushHistory: () => void
  markDirty: () => void
  getCharacterName: (characterId: any) => string
}

export type { ChoiceCondition, ChoiceEditorState } from './sceneChoices'

export function useSceneBranches(ctx: SceneBranchesContext) {
  const { projectId, dialogues, projectNodes, jumpMap, pushHistory, markDirty, getCharacterName } = ctx

  /** 可选跳转目标：项目内全部已保存节点（支持跨场景），并合并当前场景未刷新到的节点 */
  const choiceTargets = (selfIndex: number) => {
    const selfId = dialogues.value[selfIndex]?.content_id
    return buildChoiceTargets(dialogues.value, projectNodes.value, selfId)
  }

  const choiceTargetLabel = (d: any) => formatChoiceTargetLabel(d, getCharacterName(d.character_id))

  /* ===== 非「选择」节点：自动跳转 ===== */

  const loadJumpMap = async () => {
    jumpMap.value = {}
    if (!projectId.value) return null
    try {
      const all = await listBranches(Number(projectId.value))
      const map: Record<string, any> = {}
      const groups = new Map<number, any[]>()
      for (const b of all) {
        const id = b.source_content_id
        if (!groups.has(id)) {
          groups.set(id, [])
          map[id] = b
        }
        groups.get(id)!.push(b)
      }
      jumpMap.value = map
      return groups
    } catch (e) {
      console.warn('读取自动跳转失败:', e)
      jumpMap.value = {}
      ElMessage.warning('分支读取失败，重新载入场景后才能编辑选项和自动跳转')
      return null
    }
  }

  const jumpTargetOf = (dialogue: any) => jumpTargetOfMap(jumpMap.value, dialogue?.content_id)

  const setJumpTarget = async (dialogue: any, targetId: any) => {
    if (!dialogue.content_id || !projectId.value) return
    try {
      const all = await listBranches(Number(projectId.value))
      const old = (all || []).filter((b: any) => b.source_content_id === dialogue.content_id)
      for (const b of old) {
        await deleteBranch(b.path_id)
      }
      if (targetId) {
        await createBranch(Number(projectId.value), {
          source_content_id: dialogue.content_id,
          target_content_id: Number(targetId),
          choice_text: '',
          conditions: null,
        })
      }
      await loadJumpMap()
      ElMessage.success(targetId ? '已设置自动跳转' : '已取消自动跳转')
    } catch (e: any) {
      console.error('设置自动跳转失败:', e)
      ElMessage.error(formatErrorMessage('设置跳转失败', e))
    }
  }

  /* ===== 「选择」节点：分支选项 ===== */

  /** 切换类型时，若是「选择」则按需加载已有分支 */
  const onContentTypeChange = (dialogue: any) => {
    pushHistory()
    markDirty()
    if (dialogue.content_type === '选择') ensureChoices(dialogue)
  }

  /** 懒加载某条内容的分支选项 */
  const ensureChoices = async (dialogue: any, force = false, groups?: Map<number, any[]> | null) => {
    if (dialogue._choices && !force) return
    if (!dialogue.content_id || !projectId.value) {
      dialogue._choices = []
      return
    }
    dialogue._choicesFailed = true
    // 初始化时按来源节点复用同一次请求。null 表示请求失败，不能解释为空选项。
    if (groups === null) {
      dialogue._choices ??= []
      return
    }
    if (groups) {
      dialogue._choices = loadChoices(groups.get(dialogue.content_id) || [])
      delete dialogue._choicesFailed
      return
    }
    try {
      const all = await listBranches(Number(projectId.value))
      const rows = all.filter(b => b.source_content_id === dialogue.content_id)
      ctx.setChoiceBase?.(dialogue.content_id, rows)
      dialogue._choices = loadChoices(rows)
      delete dialogue._choicesFailed
    } catch (e) {
      dialogue._choices ??= []
      ElMessage.warning('分支加载失败，重新载入场景后才能保存分支')
    }
  }

  const addChoice = (dialogue: any) => {
    pushHistory()
    markDirty()
    if (!dialogue._choices) dialogue._choices = []
    dialogue._choices.push({
      choice_text: '',
      target_content_id: null,
      cond_mode: 'and',
      cond_items: [emptyCondition()],
    })
  }

  const addChoiceCondition = (dialogue: any, oi: number) => {
    pushHistory()
    markDirty()
    const opt = dialogue._choices?.[oi]
    if (!opt) return
    if (!Array.isArray(opt.cond_items)) opt.cond_items = []
    opt.cond_items.push(emptyCondition())
  }

  const removeChoiceCondition = (dialogue: any, oi: number, ci: number) => {
    pushHistory()
    markDirty()
    const opt = dialogue._choices?.[oi]
    if (!opt || !Array.isArray(opt.cond_items)) return
    opt.cond_items.splice(ci, 1)
    if (!opt.cond_items.length) {
      opt.cond_items.push(emptyCondition())
    }
  }

  const hasChoiceCondition = (opt: any) => hasChoiceConditionOf(opt)

  const removeChoice = (dialogue: any, i: number) => {
    pushHistory()
    markDirty()
    dialogue._choices.splice(i, 1)
  }

  /** 选项配图：上传到当前项目素材目录，保存分支时写入 branch_paths.image_url */
  const handleChoiceImageUpload = async (options: any, opt: any) => {
    if (!projectId.value) {
      ElMessage.warning('项目信息加载中，请稍后再试')
      return
    }
    try {
      const formData = new FormData()
      formData.append('file', options.file)
      formData.append('project_id', String(projectId.value))
      formData.append('file_type', 'image')
      const response: any = await uploadSceneFile(formData)
      if (response?.success && response?.data?.url) {
        pushHistory()
        markDirty()
        opt.image_url = response.data.url
        options.onSuccess?.(response)
        ElMessage.success('选项配图已上传')
      } else {
        throw new Error(response?.message || '上传失败')
      }
    } catch (err: any) {
      console.error('选项配图上传失败:', err)
      ElMessage.error(formatErrorMessage('上传失败', err))
      options.onError?.(err)
    }
  }

  const clearChoiceImage = (opt: any) => {
    pushHistory()
    markDirty()
    opt.image_url = ''
  }

  const saveChoices = async (dialogue: any, _index?: number) => {
    if (!dialogue.content_id) {
      ElMessage.warning('请先保存本条内容，再配置分支选项')
      return
    }
    if (!projectId.value) {
      ElMessage.warning('项目信息加载中，请稍后再试')
      return
    }
    if (!Array.isArray(dialogue._choices) || dialogue._choicesFailed) {
      ElMessage.warning('请重新载入场景后保存分支')
      return
    }
    let choices
    try {
      choices = encodeChoices(dialogue)
    } catch (error: any) {
      ElMessage.error(error.message)
      return
    }
    try {
      const pending = dialogue._choices.slice()
      const base = ctx.getChoiceBase?.(dialogue.content_id)
      const saved = await saveNodeChoices(Number(projectId.value), dialogue.content_id, choices,
        ...(base ? [base] : []))
      ctx.setChoiceBase?.(dialogue.content_id, saved)
      // 仅回填主键，保留请求期间继续输入的文案和配图。
      saved.forEach((branch, i) => { pending[i].path_id = branch.path_id })
      ElMessage.success(`已保存 ${saved.length} 个分支选项`)
    } catch (e: any) {
      markDirty()
      ElMessage.error(formatErrorMessage('保存分支失败', e))
    }
  }

  return {
    choiceTargets,
    choiceTargetLabel,
    loadJumpMap,
    jumpTargetOf,
    setJumpTarget,
    onContentTypeChange,
    parseChoiceConditions,
    ensureChoices,
    addChoice,
    addChoiceCondition,
    removeChoiceCondition,
    hasChoiceCondition,
    removeChoice,
    handleChoiceImageUpload,
    clearChoiceImage,
    saveChoices,
  }
}
