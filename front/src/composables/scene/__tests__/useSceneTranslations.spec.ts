import { ref } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ElMessage } from 'element-plus'
import request from '@/utils/request'
import { useSceneTranslations } from '../useSceneTranslations'

vi.mock('@/utils/request', () => ({ default: { put: vi.fn() } }))
vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
}))

const put = vi.mocked(request.put)
beforeEach(() => { vi.resetAllMocks() })

function setup() {
  const saved = { content_id: 5, content_text: '天亮了。', voice_url: '/old.mp3' }
  const dialogues = ref<any[]>([{
    ...saved, translations: { en: 'Dawn.', ja: '夜明け。' },
    review: { voice: true, languages: ['en', 'ja'] },
  }])
  const loading = ref(false)
  const voiceBatchRunning = ref(false)
  const actions = useSceneTranslations({
    scene: ref({}), dialogues, loading, voiceBatchRunning,
    getSavedLine: id => id === 5 ? saved : undefined,
  })
  return { ...actions, row: dialogues.value[0], dialogues, loading, voiceBatchRunning }
}

const voiceResponse = { data: { data: { review: { voice: false, languages: ['en', 'ja'] } } } }
const translationResponse = (text: string) => ({
  data: { data: { content_id: 5, language: 'en', text, review: { voice: true, languages: ['ja'] } } },
})

describe('改稿后校对配音与译文', () => {
  it('确认配音只发送试听的原文和音频，回填服务端返回的状态', async () => {
    const h = setup()
    put.mockResolvedValueOnce(voiceResponse)
    await h.confirmVoice(h.row)
    expect(put).toHaveBeenCalledWith('/project/dialogues/5/confirm_voice', {
      source_text: '天亮了。', voice_url: '/old.mp3',
    })
    expect(h.row.review).toEqual({ voice: false, languages: ['en', 'ja'] })
    expect(h.loading.value).toBe(false)
    await h.confirmVoice(h.row)
    expect(put).toHaveBeenCalledTimes(1)
  })

  it('原文或配音未保存时不能确认，单独更换配音不影响译文', async () => {
    const h = setup()
    h.row.voice_url = '/new.mp3'
    await h.confirmVoice(h.row)
    h.openTranslationDialog(h.row)
    expect(h.translationDialogVisible.value).toBe(true)
    h.row.content_text = '新台词'
    h.row.voice_url = '/old.mp3'
    await h.confirmVoice(h.row)
    await h.saveTranslation({ lang: 'en', text: 'Updated' })
    expect(put).not.toHaveBeenCalled()
    expect(h.row.review.voice).toBe(true)
    expect(h.row.review.languages).toContain('en')
  })

  it('批量配音中、已有保存请求或无服务端基线时不允许确认', async () => {
    const h = setup()
    h.voiceBatchRunning.value = true
    await h.confirmVoice(h.row)
    h.voiceBatchRunning.value = false
    h.loading.value = true
    await h.confirmVoice(h.row)
    h.loading.value = false
    h.row.content_id = 100
    await h.confirmVoice(h.row)
    h.openTranslationDialog(h.row)
    expect(h.translationDialogVisible.value).toBe(false)
    expect(put).not.toHaveBeenCalled()
  })

  it('等待中换配音或替换行，不把旧请求结果写到新内容', async () => {
    const h = setup()
    put.mockResolvedValueOnce(voiceResponse)
    const confirming = h.confirmVoice(h.row)
    h.row.voice_url = '/another.mp3'
    await confirming
    expect(h.row.review.voice).toBe(true)
    h.openTranslationDialog(h.row)
    put.mockResolvedValueOnce(translationResponse('Dawn has come.'))
    const saving = h.saveTranslation({ lang: 'en', text: 'Dawn has come.' })
    h.dialogues.value = [{ ...h.row }]
    await saving
    expect(h.dialogues.value[0].review.languages).toContain('en')
    expect(h.dialogues.value[0].translations.en).toBe('Dawn.')
    expect(h.translationSaving.value).toBe(false)
    expect(h.loading.value).toBe(false)
  })

  it.each(['Dawn.', 'Sunrise.', ''])('译文原样确认、修改或清空均只处理选定语言 [%s]', async text => {
    const h = setup()
    put.mockResolvedValueOnce(translationResponse(text))
    h.openTranslationDialog(h.row)
    await h.saveTranslation({ lang: 'en', text })
    expect(put).toHaveBeenCalledWith('/project/translations/5/en', {
      text, source_text: '天亮了。', previous_text: 'Dawn.',
    })
    expect(h.row.translations.en).toBe(text || undefined)
    expect(h.row.translations.ja).toBe('夜明け。')
    expect(h.row.review).toEqual({ voice: true, languages: ['ja'] })
    expect(h.translationDialogVisible.value).toBe(false)
  })

  it('首次新增译文提交空的原译文，冲突时保持编辑窗口和待校对标记', async () => {
    const h = setup()
    delete h.row.translations.en
    h.openTranslationDialog(h.row)
    put.mockRejectedValueOnce({ response: { status: 409, data: { message: '其他窗口已修改' } } })
    await h.saveTranslation({ lang: 'en', text: 'Dawn' })
    expect(put).toHaveBeenCalledWith('/project/translations/5/en', expect.objectContaining({ previous_text: '' }))
    expect(ElMessage.error).toHaveBeenCalledWith('保存译文失败：其他窗口已修改')
    expect(h.translationDialogVisible.value).toBe(true)
    expect(h.row.review.languages).toContain('en')
    expect(h.loading.value).toBe(false)
  })

  it('服务端拒绝确认时保留配音提示', async () => {
    const h = setup()
    put.mockRejectedValueOnce(new Error('配音文件已变化'))
    await h.confirmVoice(h.row)
    expect(h.row.review.voice).toBe(true)
    expect(ElMessage.error).toHaveBeenCalledWith('确认配音失败：配音文件已变化')
    expect(h.loading.value).toBe(false)
  })
})
