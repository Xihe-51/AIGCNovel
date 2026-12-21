/**
 * 按光标位置提交未保存前文。候选稿在当前弹窗内可比较、编辑，
 * 只有明确采用时才修改剧本并记录撤销与本地草稿。
 */
import type { Ref } from 'vue'
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { continueStory, type ContinueStoryResult, type StoryReferences } from '@/api/ai'
import { formatErrorMessage } from '@/utils/errorMessage'
import type { SceneCharacterLike } from '@/utils/scene'
import { buildWritingContext, mentionedCharacters, type ReferenceOptions, type WritingRules } from './sceneAiContext'

export interface AiHistoryEntry {
  content_type: string | undefined
  character_name: string
  content_text: string
}

/**
 * 取「当前条目之前」的已写剧情，作为续写上下文。
 *
 * cut 为当前编辑条目下标；为 null 时表示「追加到末尾」，取全部。
 * 空文本条目一律跳过——它们只是尚未填写的占位行。
 * 纯函数，便于单测。
 */
export const buildAiHistory = (
  dialogues: any[] | null | undefined,
  cut: number | null | undefined,
  getCharacterName: (characterId: any) => string
): AiHistoryEntry[] => {
  const list = dialogues || []
  const limit = cut === null || cut === undefined ? list.length : cut
  return list
    .slice(0, Math.max(0, limit))
    .filter((d) => (d?.content_text || '').trim())
    .map((d) => ({
      content_type: d.content_type,
      character_name: getCharacterName(d.character_id),
      content_text: d.content_text,
    }))
}

export interface SceneAiAssistantContext {
  projectId: Ref<string | number | null | undefined>
  scene: Ref<any>
  dialogues: Ref<any[]>
  getCharacterName: (characterId: any) => string
  readRules?: (row: any) => WritingRules
  characters?: Ref<SceneCharacterLike[]>
  pushHistory: () => void
  markDirty: () => void
  clearSelection: () => void
  selectDialogue: (index: number) => void
}

interface Candidate {
  text: string
  refs: ContinueStoryResult['persona_hits']
  references?: StoryReferences
  recent?: number
  summarized: boolean
}

export function useSceneAiAssistant(ctx: SceneAiAssistantContext) {
  const { projectId, scene, dialogues, getCharacterName } = ctx
  const aiDialogVisible = ref(false)
  const aiQuestion = ref('')
  const aiLoading = ref(false)
  const currentAIIndex = ref<number | null>(null)
  const aiStage = ref('')
  const originalText = ref('')
  const candidates = ref<Candidate[]>([])
  const aiCandidateIndex = ref(0)
  const aiReferenceOptions = ref<ReferenceOptions>({ characters: true, terms: true, branches: true })
  const active = computed(() => candidates.value[aiCandidateIndex.value])
  const aiRefs = computed(() => active.value?.refs || [])
  const aiAnswer = computed({
    get: () => active.value?.text || '',
    set: (text: string) => {
      if (active.value) active.value.text = text
      else if (text) candidates.value.push({ text, refs: [], summarized: false })
    },
  })
  let target: any
  let targetScene: number
  let targetProject: number
  let pending: AbortController | undefined
  const cancelAiRequest = () => {
    pending?.abort()
    pending = undefined
    aiLoading.value = false
    aiStage.value = ''
  }
  watch(aiDialogVisible, visible => { if (!visible) cancelAiRequest() }, { flush: 'sync' })

  const openAIDialog = (index: number) => {
    cancelAiRequest()
    target = dialogues.value[index]
    if (!target) return
    targetScene = Number(scene.value.scene_id)
    targetProject = Number(projectId.value)
    originalText.value = target.content_text || ''
    currentAIIndex.value = index
    aiQuestion.value = ''
    candidates.value = []
    aiCandidateIndex.value = 0
    aiDialogVisible.value = true
  }

  const resolveTarget = () => {
    if (!target || targetProject !== Number(projectId.value) || targetScene !== Number(scene.value.scene_id)) return -1
    return dialogues.value.findIndex(d => d === target || (target.content_id && d.content_id === target.content_id))
  }

  const writingContext = computed(() => {
    if (!aiDialogVisible.value || currentAIIndex.value === null) return
    const index = resolveTarget()
    if (index < 0) return
    const row = dialogues.value[index]
    const mentions = aiReferenceOptions.value.characters
      ? mentionedCharacters(aiQuestion.value, ctx.characters?.value || []) : []
    return buildWritingContext(dialogues.value, index, scene.value,
      ctx.readRules?.(row) || {}, aiReferenceOptions.value, getCharacterName, mentions)
  })
  const aiDetails = computed(() => ({
    original: originalText.value, count: candidates.value.length, selected: aiCandidateIndex.value,
    recent: active.value?.recent, summarized: active.value?.summarized,
    referenceOptions: aiReferenceOptions.value, preview: writingContext.value?.preview,
    references: active.value?.references,
  }))

  const sendToAI = async (mode: 'continue' | 'polish' = 'continue') => {
    if (aiLoading.value) return
    const question = aiQuestion.value.trim()
    if (!question) {
      ElMessage.warning('请输入问题')
      return
    }
    if (!projectId.value) {
      ElMessage.warning('项目信息加载中，请稍后再试')
      return
    }
    const index = currentAIIndex.value === null ? null : resolveTarget()
    if (index === -1) {
      ElMessage.warning('目标台词已移除或场景已切换，请重新选择')
      return
    }
    if (mode === 'polish' && !originalText.value.trim()) {
      ElMessage.warning('请先填写要润色的原文')
      return
    }
    const request = new AbortController()
    pending = request
    aiLoading.value = true
    aiStage.value = '正在整理上下文…'
    try {
      const history = buildAiHistory(dialogues.value, index, getCharacterName)
      const current = index === null ? null : dialogues.value[index]
      const author = current?.content_type === '对话' && current.character_id
        ? getCharacterName(current.character_id) : ''
      const instruction = mode === 'polish'
        ? '润色当前原文，保留原意，不推进剧情。\n原文：' + originalText.value + '\n要求：' + question
        : question
      const result = await continueStory({
        project_id: Number(projectId.value),
        scene_id: Number(scene.value.scene_id),
        user_input: instruction + (author ? '\n本句由' + author + '说出，只输出台词正文。' : ''),
        history, editor_context: writingContext.value?.snapshot, use_rag: aiReferenceOptions.value.characters,
        length: 500, temperature: 0.8, forbidden_words: '',
        refresh: candidates.value.length > 0,
      }, {
        signal: request.signal,
        onProgress: s => {
          if (pending === request && s?.progress?.stage) aiStage.value = s.progress.stage
        },
      })
      if (pending !== request) return
      const text = result?.generated_text?.trim()
      if (!text) {
        ElMessage.error('AI生成失败：返回内容为空')
        return
      }
      candidates.value.push({
        text, refs: result.persona_hits || [], recent: result.memory?.recent_count,
        summarized: !!result.memory?.summary, references: result.references,
      })
      aiCandidateIndex.value = candidates.value.length - 1
      if (aiRefs.value.length && !result.references) {
        ElMessage.success('已生成（参考角色：' + aiRefs.value.map(r => r.name).join('、') + '）')
      }
    } catch (err: any) {
      if (pending === request) ElMessage.error(formatErrorMessage('AI服务请求失败', err))
    } finally {
      if (pending === request) {
        pending = undefined
        aiLoading.value = false
        aiStage.value = ''
      }
    }
  }

  const applyAIAnswer = (action: 'replace' | 'insert' = 'replace') => {
    if (currentAIIndex.value === null || !aiAnswer.value.trim() || aiLoading.value) return
    const index = resolveTarget()
    const row = dialogues.value[index]
    if (!row) {
      ElMessage.warning('目标台词已移除或场景已切换，请重新选择')
      return
    }
    if (action === 'replace' && (row.content_text || '') !== originalText.value) {
      ElMessage.warning('原文已变化，已保留当前修改。可选择插入下一条')
      return
    }
    ctx.pushHistory()
    if (action === 'insert') {
      const spoken = row.content_type === '对话'
      dialogues.value.splice(index + 1, 0, {
        project_id: targetProject, scene_id: targetScene, content_type: spoken ? '对话' : '描述',
        character_id: spoken ? row.character_id : null, avatar_id: spoken ? row.avatar_id : null,
        content_text: aiAnswer.value,
      })
      dialogues.value.forEach((line, i) => { line.order_num = i + 1 })
      ctx.clearSelection()
    } else {
      row.content_text = aiAnswer.value
    }
    ctx.markDirty()
    ctx.selectDialogue(action === 'insert' ? index + 1 : index)
    ElMessage.success(action === 'insert' ? '已插入下一条' : '已应用到当前对话')
    aiDialogVisible.value = false
  }

  return {
    aiDialogVisible, aiQuestion, aiAnswer, aiLoading, currentAIIndex, aiStage, aiRefs,
    aiCandidateIndex, aiReferenceOptions, aiDetails, openAIDialog, sendToAI, applyAIAnswer, cancelAiRequest,
  }
}
