import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import VoiceBatchDialog from '@/components/scene/VoiceBatchDialog.vue'
import { EMOTION_OPTIONS, useSceneVoiceBatch } from '@/composables/scene/useSceneVoiceBatch'

const api = vi.hoisted(() => ({
  tts: vi.fn(), tag: vi.fn(), importAsset: vi.fn(), save: vi.fn(), version: vi.fn(),
}))
vi.mock('@/api/ai', () => ({ submitAndWait: api.tts, generateVoice: vi.fn() }))
vi.mock('@/api/asset', () => ({ importAiAsset: api.importAsset }))
vi.mock('@/api/dialogue', () => ({ autoTagEmotions: api.tag, saveDialogues: api.save }))
vi.mock('@/api/version', () => ({ createProjectVersion: api.version }))
vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))

const lines = () => [
  { content_id: 1, content_text: '还没有声音', emotion: '平静' },
  { content_id: 2, content_text: '原文改过', voice_url: '/old.mp3', review: { voice: true, languages: ['en'] } },
  { content_id: 3, content_text: '仅译文待校对', voice_url: '/en.mp3', review: { voice: false, languages: ['en'] } },
  { content_id: 4, content_text: '旧版台词', voice_url: '/old-client.mp3' },
  { content_id: 5, content_text: '选择去处', content_type: '选择' },
  { content_id: 6, content_text: '  ' },
]

function openDialog() {
  const items = lines().map((dialogue, index) => ({ dialogue, index }))
  return mount(VoiceBatchDialog, {
    props: {
      items, visible: true, selectedCount: items.length, emotionOptions: EMOTION_OPTIONS,
      running: false, done: 0, total: 0, current: '', errors: [],
    },
    global: {
      stubs: {
        'el-dialog': { template: '<div><slot /><slot name="footer" /></div>' },
        'el-select': {
          props: ['modelValue'],
          template: '<select :value="modelValue" @change="$emit(\'update:modelValue\', $event.target.value)"><slot /></select>',
        },
        'el-option': { props: ['value', 'label'], template: '<option :value="value">{{ label }}</option>' },
        'el-button': { template: '<button><slot /></button>' },
      },
    },
  })
}

describe('批量配音范围', () => {
  it('默认只补未配音，明确选择后再重配待校对或全部，重新打开恢复安全默认值', async () => {
    const dialog = openDialog()
    const start = dialog.findAll('button').find(button => button.text() === '开始生成')!
    await start.trigger('click')
    expect(dialog.emitted('run')![0][0]).toMatchObject({ queue: [0], includeReview: false, overwrite: false })
    await dialog.get('input[value="review"]').setValue()
    expect(dialog.text()).toContain('重配待校对的 1 条')
    expect(dialog.text()).toContain('保留其余 2 条已有配音')
    await start.trigger('click')
    expect(dialog.emitted('run')![1][0]).toMatchObject({ queue: [0, 1], includeReview: true, overwrite: false })
    await dialog.get('input[value="all"]').setValue()
    expect(dialog.text()).toContain('将替换 3 条已有配音')
    await start.trigger('click')
    expect(dialog.emitted('run')![2][0]).toMatchObject({ queue: [0, 1, 2, 3], overwrite: true })
    await dialog.setProps({ visible: false })
    await dialog.setProps({ visible: true })
    await start.trigger('click')
    expect(dialog.emitted('run')![3][0]).toMatchObject({ queue: [0], includeReview: false, overwrite: false })
  })

  it('情绪过滤同步更新范围，空队列禁用提交，执行中保持提交时的计数', async () => {
    const dialog = openDialog()
    const start = dialog.findAll('button').find(button => button.text() === '开始生成')!
    await dialog.findAll('select')[1].setValue('none')
    expect(start.attributes('disabled')).toBeDefined()
    await dialog.get('input[value="review"]').setValue()
    await start.trigger('click')
    expect(dialog.emitted('run')![0][0]).toMatchObject({ queue: [1], emotionFilter: 'none' })
    await dialog.setProps({ running: true, total: 1, items: [] })
    expect(dialog.get('.voice-batch-hint').text()).toContain('处理 1 条')
    await dialog.setProps({ running: false })
    expect(start.attributes('disabled')).toBeDefined()
  })
})

function batch(rows: any[] = lines()) {
  const dialogues = ref(rows)
  const scene = ref({ project_id: 1, scene_id: 10 })
  const onRowCreated = vi.fn()
  const state = useSceneVoiceBatch({
    projectId: ref(1), scene, dialogues, selectedIndexes: ref([0]),
    getCharacters: () => [], onRowCreated,
  })
  const run = (queue = [0], autoTag = false) => state.runVoiceBatch({
    voice: 'female', overwrite: false, includeReview: true, useCharacter: false,
    useEmotion: true, autoTag, queue,
  })
  return { ...state, dialogues, scene, onRowCreated, run }
}

describe('待校对配音和异步回填', () => {
  beforeEach(() => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.tts.mockResolvedValue({ file: 'https://example.org/generated.mp3' })
    api.importAsset.mockResolvedValue({ url: '/new.mp3' })
    api.save.mockImplementation(async row => ({
      ...row, review: { voice: false, languages: row.review?.languages || [] },
    }))
    api.version.mockResolvedValue(undefined)
  })
  afterEach(() => vi.restoreAllMocks())

  it('执行时再次筛选，保留已有配音和译文待校对标记，按服务器响应更新重配行', async () => {
    const b = batch()
    await b.run([0, 1, 1, 2, 3, 4, 5])
    expect(b.voiceBatchTotal.value).toBe(2)
    expect(api.save.mock.calls.map(([row]) => row.content_id)).toEqual([1, 2])
    expect(b.dialogues.value[1]).toMatchObject({
      voice_url: '/new.mp3', review: { voice: false, languages: ['en'] },
    })
    expect(b.dialogues.value.slice(2)).toEqual(lines().slice(2))
    await b.run([0, 1])
    expect(api.tts).toHaveBeenCalledTimes(2)
  })

  it('识别期间改动情绪或文本时保留手动输入，后续台词仍能继续', async () => {
    const b = batch()
    api.tag.mockImplementationOnce(async () => {
      b.dialogues.value[1].emotion = '低声'
      return [{ index: 1, emotion: '生气' }]
    })
    await b.run([1, 0], true)
    expect(b.dialogues.value[1]).toEqual({ ...lines()[1], emotion: '低声' })
    expect(api.save).toHaveBeenCalledOnce()
    expect(b.dialogues.value[0].voice_url).toBe('/new.mp3')
    expect(b.voiceBatchDone.value).toBe(2)
    expect(b.voiceBatchErrors.value[0]).toContain('#2')
  })

  it('TTS 期间改写原文后不再导入旧音频，也不覆盖原有配音和待校对标记', async () => {
    const b = batch()
    const task = b.run([1])
    b.dialogues.value[1].content_text = '最新一稿'
    await task
    expect(api.tts).toHaveBeenCalledOnce()
    expect(api.importAsset).not.toHaveBeenCalled()
    expect(api.save).not.toHaveBeenCalled()
    expect(b.dialogues.value[1]).toEqual({ ...lines()[1], content_text: '最新一稿' })
    expect(b.voiceBatchErrors.value).toHaveLength(1)
  })

  it('导入期间手动换音频时不保存过期结果', async () => {
    const b = batch()
    api.importAsset.mockImplementationOnce(async () => {
      b.dialogues.value[0].voice_url = '/manual.mp3'
      return { url: '/stale.mp3' }
    })
    await b.run()
    expect(api.save).not.toHaveBeenCalled()
    expect(b.dialogues.value[0].voice_url).toBe('/manual.mp3')
    expect(api.version).not.toHaveBeenCalled()
  })

  it('前一项等待期间删除台词，不按旧下标为下一项或替代行配音', async () => {
    const b = batch()
    const task = b.run([0, 1])
    b.dialogues.value.shift()
    await task
    expect(api.tts).toHaveBeenCalledOnce()
    expect(api.save).not.toHaveBeenCalled()
    expect(b.dialogues.value).toEqual(lines().slice(1))
    expect(b.voiceBatchDone.value).toBe(2)
    expect(b.voiceBatchErrors.value).toHaveLength(2)
  })

  it('新行首次落库期间修改原文，只关联返回的主键', async () => {
    const b = batch([{ content_text: '旧草稿' }])
    api.save.mockImplementationOnce(async row => ({ ...row, content_id: 99 }))
    const task = b.run()
    b.dialogues.value[0].content_text = '新草稿'
    await task
    expect(b.dialogues.value[0]).toMatchObject({ content_id: 99, content_text: '新草稿' })
    expect(b.onRowCreated).toHaveBeenCalledOnce()
    expect(api.tts).not.toHaveBeenCalled()
  })

  it('服务器保存成功但本地已继续编辑时保留输入，并提示作者核对', async () => {
    const b = batch()
    api.save.mockImplementationOnce(async row => {
      b.dialogues.value[0].content_text = '作者输入'
      return row
    })
    await b.run()
    expect(b.dialogues.value[0].content_text).toBe('作者输入')
    expect(b.voiceBatchErrors.value[0]).toContain('配音已保存')
    expect(api.version).toHaveBeenCalledOnce()
  })
})
