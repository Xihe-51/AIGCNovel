/**
 * 场景批量配音：把选中的台词逐条走 TTS，生成音频后回填 voice_url。
 *
 * 弹窗和执行前的检查共用同一套筛选，异步回填前再次核对原行。
 */
import { computed, ref } from 'vue'
import { mergeSavedDialogue } from './useSceneDialogueList'
import type { Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { generateVoice, submitAndWait } from '@/api/ai'
import { importAiAsset } from '@/api/asset'
import { saveDialogues, autoTagEmotions } from '@/api/dialogue'
import { createProjectVersion } from '@/api/version'
import { extractErrorMessage } from '@/utils/errorMessage'

/** 台词情绪标签（与后端 EMOTION_OPTIONS 一致） */
export const EMOTION_OPTIONS = ['平静', '犹豫', '生气', '哭腔', '低声']

interface VoiceBatchFilter {
  overwrite: boolean
  includeReview?: boolean
  emotionFilter?: string
}

export interface VoiceBatchRequest extends VoiceBatchFilter {
  voice: string
  useCharacter: boolean
  useEmotion: boolean
  autoTag: boolean
  queue: number[]
}

/** 先限定选区、有效文本和情绪，再统计三种互斥状态。译文待校对不影响配音。 */
export function planVoiceBatch(
  items: { index: number; dialogue: any }[],
  { overwrite, includeReview, emotionFilter = 'all' }: VoiceBatchFilter,
  emotions = EMOTION_OPTIONS,
) {
  const queue: number[] = []
  const counts = { missing: 0, review: 0, voiced: 0 }
  const seen = new Set<number>()
  for (const { index, dialogue: row } of items) {
    if (seen.has(index) || !row || row.content_type === '选择' || !String(row.content_text || '').trim()) continue
    const emotion = emotions.includes(row.emotion) ? row.emotion : 'none'
    if (emotionFilter !== 'all' && emotionFilter !== emotion) continue
    seen.add(index)
    const kind = !row.voice_url ? 'missing' : row.review?.voice === true ? 'review' : 'voiced'
    counts[kind]++
    if (kind === 'missing' || overwrite || (includeReview && kind === 'review')) queue.push(index)
  }
  return { ...counts, queue }
}

// 台词对象会被原地编辑。保存时还会带上角色、立绘和顺序等字段，不能只比对文本。
const voiceInput = (row: any) => JSON.stringify([
  row.project_id, row.scene_id, row.content_id, row.content_type, row.content_text, row.voice_url,
  row.emotion, row.character_id, row.avatar_id, row.order_num, row.branch_condition, row.review, row.translations,
])

export interface SceneVoiceBatchContext {
  saveLine?: (line: any) => Promise<any>
  onRowCreated: () => void
  /** 当前项目 id（字符串形式，可能为空） */
  projectId: Ref<any>
  /** 当前场景，兜底取 project_id */
  scene: Ref<any>
  /** 场景全部台词 */
  dialogues: Ref<any[]>
  /** 项目角色，用于取默认音色（角色列表在页面里较晚加载，用 getter 注入） */
  getCharacters: () => any[]
  /** 当前选中的台词下标 */
  selectedIndexes: Ref<number[]>
}

export function useSceneVoiceBatch(ctx: SceneVoiceBatchContext) {
  const saveLine = ctx.saveLine ?? saveDialogues
  const voiceBatchVisible = ref(false)
  const voiceBatchRunning = ref(false)
  const voiceBatchDone = ref(0)
  const voiceBatchTotal = ref(0)
  const voiceBatchCurrent = ref('')
  const voiceBatchErrors = ref<string[]>([])

  // 弹窗队列预览的数据源：当前选中的台词
  const voiceBatchItems = computed(() =>
    ctx.selectedIndexes.value.map(i => ({ index: i, dialogue: ctx.dialogues.value[i] }))
  )

  const openVoiceBatch = () => {
    if (voiceBatchRunning.value || !ctx.selectedIndexes.value.length) return
    voiceBatchErrors.value = []
    voiceBatchDone.value = 0
    voiceBatchTotal.value = 0
    voiceBatchCurrent.value = ''
    voiceBatchVisible.value = true
  }

  // 台词对应角色的默认音色（未设置时返回空串）
  const characterVoiceFor = (dialogue: any): string => {
    if (!dialogue || !dialogue.character_id) return ''
    const c = (ctx.getCharacters() || []).find((x: any) => x.character_id === dialogue.character_id)
    return (c && c.voice_type) || ''
  }

  const runVoiceBatch = async (request: VoiceBatchRequest) => {
    if (voiceBatchRunning.value) return
    const { voice, useCharacter, useEmotion, autoTag } = request
    const projectId = () => Number(ctx.projectId.value || ctx.scene.value?.project_id)
    const pid = projectId()
    const sceneId = ctx.scene.value?.scene_id
    if (!pid) {
      ElMessage.warning('项目信息加载中，请稍后再试')
      return
    }
    const plan = planVoiceBatch(
      request.queue.map(index => ({ index, dialogue: ctx.dialogues.value[index] })),
      request,
    )
    const jobs = plan.queue.map(index => {
      const dialogue = ctx.dialogues.value[index]
      return { index, dialogue, original: voiceInput(dialogue) }
    })
    const isCurrent = (job: typeof jobs[number]) =>
      projectId() === pid && ctx.scene.value?.scene_id === sceneId &&
      ctx.dialogues.value[job.index] === job.dialogue && voiceInput(job.dialogue) === job.original

    if (!jobs.length) {
      ElMessage.info('没有符合筛选条件的台词，请检查情绪筛选或勾选「覆盖已有配音」')
      return
    }

    voiceBatchRunning.value = true
    voiceBatchErrors.value = []
    voiceBatchTotal.value = jobs.length
    voiceBatchDone.value = 0
    let success = 0
    let savedVoice = false

    try {
      // 情绪建议随音频一起提交，识别请求返回时不写入可能已经改动的台词。
      const suggestions = new Map<number, string>()
      if (autoTag) {
        const missing = jobs.filter(({ dialogue }) => !EMOTION_OPTIONS.includes(dialogue.emotion))
        if (missing.length) {
          try {
            const tags = await autoTagEmotions(pid, missing.map(({ index, dialogue }) => ({
              index,
              content_id: dialogue.content_id || null,
              text: String(dialogue.content_text || '')
            })))
            for (const tag of tags) {
              if (tag.emotion && EMOTION_OPTIONS.includes(tag.emotion)) suggestions.set(tag.index, tag.emotion)
            }
          } catch (e) {
            console.warn('情绪自动识别失败，按未标注继续配音:', e)
          }
        }
      }

      for (const job of jobs) {
        const { index } = job
        const checkCurrent = () => {
          if (!isCurrent(job)) throw new Error('台词或配音已更改，已跳过。请核对后重试。')
        }
        try {
          checkCurrent()
          voiceBatchCurrent.value = `#${index + 1} ${String(job.dialogue.content_text).slice(0, 24)}`
          // 新行先取得主键。等待期间若有输入，只关联主键，保留本地草稿。
          if (!job.dialogue.content_id) {
            const saved = await saveLine({ ...job.dialogue, order_num: index + 1 })
            if (!isCurrent(job)) {
              if (!job.dialogue.content_id && ctx.dialogues.value.includes(job.dialogue)) {
                job.dialogue.content_id = saved.content_id
                ctx.onRowCreated()
              }
              throw new Error('新台词保存期间已更改，已保留本地输入。请重新配音。')
            }
            ctx.dialogues.value[index] = mergeSavedDialogue(job.dialogue, saved)
            job.dialogue = ctx.dialogues.value[index]
            job.original = voiceInput(job.dialogue)
            ctx.onRowCreated()
          }

          const dialogue = job.dialogue
          const text = String(dialogue.content_text).trim()
          const voiceType = (useCharacter && characterVoiceFor(dialogue)) || voice
          const tag = !EMOTION_OPTIONS.includes(dialogue.emotion) && suggestions.get(index)
          const emotion = useEmotion ? (tag || dialogue.emotion || '') : ''
          const info: any = await submitAndWait(
            () => generateVoice({ text, voice_type: voiceType, emotion }),
            { onProgress: (s: any) => { if (s.progress?.stage) voiceBatchCurrent.value = s.progress.stage } }
          )
          checkCurrent()
          const sourceUrl = info?.file || info?.generated_text
          if (!sourceUrl) throw new Error('TTS 未返回音频地址')

          const extMatch = String(sourceUrl).match(/\.([a-z0-9]+)(?:\?|$)/i)
          const ext = extMatch ? extMatch[1] : 'mp3'
          const targetUrl = `/static/project/${pid}/voice/voice_${dialogue.content_id}_${Date.now()}.${ext}`
          const imported = await importAiAsset(pid, targetUrl, sourceUrl)
          checkCurrent()
          const saved = await saveLine({
            ...dialogue,
            ...(tag ? { emotion: tag } : {}),
            voice_url: imported?.url || targetUrl,
          })
          savedVoice = true
          if (!isCurrent(job)) {
            throw new Error('配音已保存，但本地台词有新改动。已保留本地内容，请核对配音。')
          }
          ctx.dialogues.value[index] = mergeSavedDialogue(dialogue, saved)
          success += 1
        } catch (e: any) {
          console.error('批量配音失败:', e)
          voiceBatchErrors.value.push(`#${index + 1} ${extractErrorMessage(e)}`)
        } finally {
          voiceBatchDone.value += 1
        }
      }
      if (savedVoice) createProjectVersion(pid, '批量配音').catch(() => {})
      if (success) {
        ElMessage.success(`已为 ${success} 条台词生成配音`)
      }
      if (voiceBatchErrors.value.length) {
        ElMessage.warning(`${voiceBatchErrors.value.length} 条配音失败，详见弹窗`)
      }
    } finally {
      voiceBatchRunning.value = false
      voiceBatchCurrent.value = ''
    }
  }

  return {
    voiceBatchVisible,
    voiceBatchRunning,
    voiceBatchDone,
    voiceBatchTotal,
    voiceBatchCurrent,
    voiceBatchErrors,
    voiceBatchItems,
    openVoiceBatch,
    characterVoiceFor,
    runVoiceBatch,
  }
}
