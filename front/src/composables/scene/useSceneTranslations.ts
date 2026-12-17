/**
 * 场景编辑器的译文入口，以及改稿后逐句译文和配音的校对。
 *
 * 只负责弹窗状态与保存调用；译文内容仍写回页面对应的 dialogue / scene / option 对象。
 */
import { computed, ref } from 'vue'
import type { Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmDialogueVoice } from '@/api/dialogue'
import {
  saveContentTranslation,
  saveSceneTranslation,
  saveBranchTranslation,
  TRANSLATION_LANGUAGES,
} from '@/api/translation'
import { countTranslations, languagesOfTranslations } from '@/utils/scene'
import { formatErrorMessage } from '@/utils/errorMessage'

export interface SceneTranslationsContext {
  scene: Ref<any>
  dialogues: Ref<any[]>
  loading: Ref<boolean>
  voiceBatchRunning: Ref<boolean>
  getSavedLine: (id: number) => { content_text?: string; voice_url?: string } | undefined
}

export function useSceneTranslations(ctx: SceneTranslationsContext) {
  // ===== 逐句译文 =====
  const translationDialogVisible = ref(false)
  const translationSaving = ref(false)
  const translationTarget = ref<any>(null)
  let opened: { sourceText: string; translations: Record<string, string> } | null = null

  const translationCount = (dialogue: any) => countTranslations(dialogue)

  const translatedLanguages = (dialogue: any) => languagesOfTranslations(dialogue, TRANSLATION_LANGUAGES)

  // 场景可能因其他行而处于未保存状态。只检查本行已落库的原文，配音还要核对文件。
  const reviewSource = (target: any, voice = false) => {
    if (ctx.loading.value || ctx.voiceBatchRunning.value) {
      ElMessage.warning('请等当前保存或配音完成后再校对')
      return
    }
    const id = Number(target?.content_id)
    const text = target?.content_text ?? ''
    const url = target?.voice_url
    const isCurrent = () => {
      const base = ctx.getSavedLine(id)
      return id && base && ctx.dialogues.value.includes(target) &&
        Number(target.content_id) === id && (target.content_text ?? '') === text &&
        (base.content_text ?? '') === text &&
        (!voice || (url && target.voice_url === url && base.voice_url === url))
    }
    if (!isCurrent()) {
      ElMessage.warning(voice ? '请先保存本行的台词和配音，再确认保留' : '请先保存这条台词，再校对译文')
      return
    }
    return { id, text, url, isCurrent }
  }

  const confirmVoice = async (target: any) => {
    if (!target?.review?.voice) return
    const source = reviewSource(target, true)
    if (!source) return
    ctx.loading.value = true
    try {
      const saved = await confirmDialogueVoice(source.id, source.text, source.url)
      if (!source.isCurrent()) {
        ElMessage.warning('台词或配音已变化，请保存后重新核对')
        return
      }
      if (!saved?.review || saved.review.voice) throw new Error('配音仍待校对，请重新加载台词')
      target.review = saved.review
      ElMessage.success('已确认保留原配音')
    } catch (error) {
      ElMessage.error(formatErrorMessage('确认配音失败', error))
    } finally {
      ctx.loading.value = false
    }
  }

  const openTranslationDialog = (dialogue: any) => {
    const source = reviewSource(dialogue)
    if (!source) return
    opened = { sourceText: source.text, translations: { ...dialogue.translations } }
    translationTarget.value = dialogue
    translationDialogVisible.value = true
  }

  const saveTranslation = async ({ lang, text }: { lang: string; text: string }) => {
    const target = translationTarget.value
    const source = reviewSource(target)
    if (!source || !opened) return
    const previousText = opened.translations[lang] ?? ''
    if (opened.sourceText !== source.text || (target.translations?.[lang] ?? '') !== previousText) {
      ElMessage.warning('原文或译文已变化，请重新打开译文窗口')
      return
    }
    ctx.loading.value = true
    translationSaving.value = true
    try {
      const saved = await saveContentTranslation(source.id, lang, text, source.text, previousText)
      if (!source.isCurrent() || (target.translations?.[lang] ?? '') !== previousText) {
        ElMessage.warning('台词已变化，请保存后重新核对译文')
        return
      }
      if (saved?.content_id !== source.id || saved.language !== lang || typeof saved.text !== 'string') {
        throw new Error('译文响应不完整，请重新加载台词')
      }
      const next = { ...(target.translations || {}) }
      if (saved.text) next[lang] = saved.text
      else delete next[lang]
      target.translations = next
      if (saved.review) target.review = saved.review
      if (translationTarget.value === target) translationDialogVisible.value = false
      ElMessage.success(saved.text ? '译文已保存' : '译文已清除')
    } catch (error) {
      console.error('保存译文失败:', error)
      ElMessage.error(formatErrorMessage('保存译文失败', error))
    } finally {
      translationSaving.value = false
      ctx.loading.value = false
    }
  }

  // ===== 场景标题/描述译文 =====
  const sceneTransVisible = ref(false)
  const sceneTransSaving = ref(false)

  const sceneTranslationCount = computed(() => {
    return Object.keys(ctx.scene.value.translations || {}).length
  })

  const translatedSceneLanguages = computed(() => {
    const map = ctx.scene.value.translations || {}
    return TRANSLATION_LANGUAGES.filter(lang => !!map[lang.code])
  })

  const openSceneTranslationDialog = () => {
    if (!ctx.scene.value.scene_id) {
      ElMessage.warning('场景尚未加载完成')
      return
    }
    sceneTransVisible.value = true
  }

  const saveSceneTranslations = async ({ lang, title, description }: { lang: string; title: string; description: string }) => {
    if (!ctx.scene.value.scene_id) return
    sceneTransSaving.value = true
    try {
      const saved: any = await saveSceneTranslation(
        Number(ctx.scene.value.scene_id),
        lang,
        title,
        description
      )
      const next = { ...(ctx.scene.value.translations || {}) }
      if (saved?.title || saved?.description) {
        next[saved.language] = { title: saved.title || '', description: saved.description || '' }
      } else {
        delete next[lang]
      }
      ctx.scene.value.translations = next
      sceneTransVisible.value = false
      ElMessage.success(saved?.title || saved?.description ? '场景译文已保存' : '场景译文已清除')
    } catch (error) {
      console.error('保存场景译文失败:', error)
      ElMessage.error(formatErrorMessage('保存场景译文失败', error))
    } finally {
      sceneTransSaving.value = false
    }
  }

  // ===== 选项译文 =====
  const choiceTransVisible = ref(false)
  const choiceTransSaving = ref(false)
  const choiceTransTarget = ref<any>(null)

  const choiceTranslationCount = (opt: any) => {
    return opt && opt.translations ? Object.keys(opt.translations).length : 0
  }

  const openChoiceTranslationDialog = (opt: any) => {
    if (!opt?.path_id) {
      ElMessage.warning('请先保存这条选择节点的选项，再添加译文')
      return
    }
    choiceTransTarget.value = opt
    choiceTransVisible.value = true
  }

  const saveChoiceTranslation = async ({ lang, text }: { lang: string; text: string }) => {
    if (!choiceTransTarget.value?.path_id) return
    choiceTransSaving.value = true
    try {
      const saved: any = await saveBranchTranslation(
        Number(choiceTransTarget.value.path_id),
        lang,
        text
      )
      const next = { ...(choiceTransTarget.value.translations || {}) }
      if (saved?.text) next[saved.language] = saved.text
      else delete next[lang]
      choiceTransTarget.value.translations = next
      choiceTransVisible.value = false
      ElMessage.success(saved?.text ? '选项译文已保存' : '选项译文已清除')
    } catch (error) {
      console.error('保存选项译文失败:', error)
      ElMessage.error(formatErrorMessage('保存选项译文失败', error))
    } finally {
      choiceTransSaving.value = false
    }
  }

  return {
    translationDialogVisible,
    translationSaving,
    translationTarget,
    translationCount,
    translatedLanguages,
    confirmVoice,
    openTranslationDialog,
    saveTranslation,
    sceneTransVisible,
    sceneTransSaving,
    sceneTranslationCount,
    translatedSceneLanguages,
    openSceneTranslationDialog,
    saveSceneTranslations,
    choiceTransVisible,
    choiceTransSaving,
    choiceTransTarget,
    choiceTranslationCount,
    openChoiceTranslationDialog,
    saveChoiceTranslation,
  }
}
