import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { buildAiHistory, useSceneAiAssistant } from '@/composables/scene/useSceneAiAssistant'
import { continueStory } from '@/api/ai'

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
}))

vi.mock('@/api/ai', () => ({
  continueStory: vi.fn(),
}))

const createAssistant = (overrides: Record<string, any> = {}) => {
  const projectId = ref<string | number | null>(7)
  const scene = ref({ scene_id: 15 })
  const dialogues = ref<any[]>([
    { content_type: '对话', character_id: 1, content_text: '第一句' },
    { content_type: '描述', character_id: null, content_text: '   ' },
    { content_type: '对话', character_id: 2, content_text: '第三句' },
    { content_type: '对话', character_id: 1, content_text: '第四句' },
  ])
  const getCharacterName = vi.fn((id: any) => (id ? `角色${id}` : '旁白'))
  const actions = { pushHistory: vi.fn(), markDirty: vi.fn(), clearSelection: vi.fn(), selectDialogue: vi.fn() }
  const assistant = useSceneAiAssistant({ projectId, scene, dialogues, getCharacterName, ...actions, ...overrides })
  return { assistant, projectId, scene, dialogues, getCharacterName, ...actions }
}

describe('buildAiHistory', () => {
  const name = (id: any) => (id ? `角色${id}` : '旁白')

  it('cut 为下标时只取该条之前的剧情', () => {
    const list = [
      { content_type: '对话', character_id: 1, content_text: 'A' },
      { content_type: '对话', character_id: 2, content_text: 'B' },
      { content_type: '对话', character_id: 1, content_text: 'C' },
    ]
    expect(buildAiHistory(list, 2, name).map((h) => h.content_text)).toEqual(['A', 'B'])
  })

  it('cut 为 null 时取全部', () => {
    const list = [
      { content_type: '对话', character_id: 1, content_text: 'A' },
      { content_type: '对话', character_id: 2, content_text: 'B' },
    ]
    expect(buildAiHistory(list, null, name)).toHaveLength(2)
  })

  it('跳过空白文本的占位行', () => {
    const list = [
      { content_type: '对话', character_id: 1, content_text: 'A' },
      { content_type: '对话', character_id: 2, content_text: '' },
      { content_type: '对话', character_id: 3, content_text: '   ' },
    ]
    expect(buildAiHistory(list, null, name)).toHaveLength(1)
  })

  it('把 character_id 映射成角色名', () => {
    const list = [{ content_type: '描述', character_id: null, content_text: '夜色深沉' }]
    expect(buildAiHistory(list, null, name)[0]).toEqual({
      content_type: '描述',
      character_name: '旁白',
      content_text: '夜色深沉',
    })
  })

  it('空列表与负数 cut 都不抛错', () => {
    expect(buildAiHistory([], null, name)).toEqual([])
    expect(buildAiHistory(null, null, name)).toEqual([])
    expect(buildAiHistory([{ content_text: 'A' }], -1, name)).toEqual([])
  })
})

describe('useSceneAiAssistant', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    ;(continueStory as any).mockResolvedValue({ generated_text: '生成的一段', persona_hits: [] })
  })

  it('打开弹窗时清空上次的提问与答案', () => {
    const { assistant } = createAssistant()
    assistant.aiQuestion.value = '旧问题'
    assistant.aiAnswer.value = '旧答案'

    assistant.openAIDialog(2)

    expect(assistant.currentAIIndex.value).toBe(2)
    expect(assistant.aiQuestion.value).toBe('')
    expect(assistant.aiAnswer.value).toBe('')
    expect(assistant.aiDialogVisible.value).toBe(true)
  })

  it('空提问时提示且不发请求', async () => {
    const { assistant } = createAssistant()
    assistant.aiQuestion.value = '   '

    await assistant.sendToAI()

    expect(ElMessage.warning).toHaveBeenCalledWith('请输入问题')
    expect(continueStory).not.toHaveBeenCalled()
    expect(assistant.aiLoading.value).toBe(false)
  })

  it('项目未加载时提示且不发请求', async () => {
    const { assistant } = createAssistant({ projectId: ref(null) })
    assistant.aiQuestion.value = '继续写'

    await assistant.sendToAI()

    expect(ElMessage.warning).toHaveBeenCalledWith('项目信息加载中，请稍后再试')
    expect(continueStory).not.toHaveBeenCalled()
  })

  it('正常请求：带上正确上下文并写入答案', async () => {
    const { assistant, getCharacterName } = createAssistant()
    assistant.openAIDialog(2)
    assistant.aiQuestion.value = '让王医生出场'

    await assistant.sendToAI()

    const [params] = (continueStory as any).mock.calls[0]
    expect(params.project_id).toBe(7)
    expect(params.scene_id).toBe(15)
    expect(params.user_input).toContain('让王医生出场')
    expect(params.user_input).toContain('角色2')
    expect(params.use_rag).toBe(true)
    expect(params.history).toEqual([
      { content_type: '对话', character_name: '角色1', content_text: '第一句' },
    ])
    expect(getCharacterName).toHaveBeenCalledWith(1)

    expect(assistant.aiAnswer.value).toBe('生成的一段')
    expect(assistant.aiRefs.value).toEqual([])
    expect(assistant.aiLoading.value).toBe(false)
    expect(assistant.aiStage.value).toBe('')
  })

  it('命中角色人设时给出参考角色提示', async () => {
    ;(continueStory as any).mockResolvedValue({
      generated_text: '生成的一段',
      persona_hits: [{ name: '王医生' }, { name: '林小雨' }],
    })
    const { assistant } = createAssistant()
    assistant.aiQuestion.value = '继续写'

    await assistant.sendToAI()

    expect(assistant.aiRefs.value).toHaveLength(2)
    expect(ElMessage.success).toHaveBeenCalledWith('已生成（参考角色：王医生、林小雨）')
  })

  it('返回内容为空时报错', async () => {
    ;(continueStory as any).mockResolvedValue({ generated_text: '', persona_hits: [] })
    const { assistant } = createAssistant()
    assistant.aiQuestion.value = '继续写'

    await assistant.sendToAI()

    expect(ElMessage.error).toHaveBeenCalledWith('AI生成失败：返回内容为空')
    expect(assistant.aiAnswer.value).toBe('')
  })

  it('请求失败时报错并复位加载态', async () => {
    ;(continueStory as any).mockRejectedValue(new Error('网络中断'))
    const { assistant } = createAssistant()
    assistant.aiQuestion.value = '继续写'

    await assistant.sendToAI()

    expect(ElMessage.error).toHaveBeenCalledWith('AI服务请求失败：网络中断')
    expect(assistant.aiLoading.value).toBe(false)
    expect(assistant.aiStage.value).toBe('')
  })

  it('应用答案写入当前台词并关闭弹窗', () => {
    const { assistant, dialogues } = createAssistant()
    assistant.openAIDialog(1)
    assistant.aiAnswer.value = '替换后的内容'

    assistant.applyAIAnswer()

    expect(dialogues.value[1].content_text).toBe('替换后的内容')
    expect(ElMessage.success).toHaveBeenCalledWith('已应用到当前对话')
    expect(assistant.aiDialogVisible.value).toBe(false)
  })

  it('没选条目或答案为空时应用不生效', () => {
    const { assistant, dialogues } = createAssistant()
    assistant.aiAnswer.value = '替换后的内容'

    assistant.applyAIAnswer()
    expect(dialogues.value[1].content_text).toBe('   ')

    assistant.openAIDialog(1)
    assistant.aiAnswer.value = ''
    assistant.applyAIAnswer()

    expect(ElMessage.success).not.toHaveBeenCalled()
    expect(assistant.aiDialogVisible.value).toBe(true)
  })
})

describe('候选稿与草稿同步', () => {
  beforeEach(() => { vi.clearAllMocks() })

  it('开场可点名尚未出场的角色，送出前删除名字就不会附带角色卡', async () => {
    const { assistant: ai } = createAssistant({
      characters: ref([{ character_id: 5, name: '王医生' }]),
    })
    ai.openAIDialog(0)
    ai.aiQuestion.value = '让王医生推门进来'
    expect(ai.aiDetails.value.preview?.names).toEqual(['角色1', '角色5'])
    ai.aiQuestion.value = '门外传来敲门声'
    expect(ai.aiDetails.value.preview?.names).toEqual(['角色1'])
    vi.mocked(continueStory).mockResolvedValueOnce({ generated_text: '谁？' } as any)
    await ai.sendToAI()
    expect(vi.mocked(continueStory).mock.calls[0][0]).toMatchObject({
      history: [], editor_context: { character_ids: [1] },
    })
  })

  it('草稿与开关在发送时生效，上一稿保留当时的角色、术语和规则', async () => {
    const { assistant: ai, scene, dialogues } = createAssistant({
      readRules: () => ({ variables: [{ variable_id: 1, name: 'trust', label: '信任' }] }),
    })
    ai.openAIDialog(2)
    ai.aiQuestion.value = '引出旧港'
    dialogues.value[2]._effects = [{ variable_id: 1, delta: 5 }]
    Object.assign(scene.value, { title: '黄昏', description: '雾未散' })
    expect(ai.aiDetails.value.preview?.names).toEqual(['角色2', '角色1'])
    const references = { terms: ['风栖渡'], constraints: ['本句生效后：信任 +5'] }
    vi.mocked(continueStory).mockResolvedValueOnce({
      generated_text: '等一等', persona_hits: [{ name: '角色2' }], references,
    } as any)
    await ai.sendToAI()
    expect(vi.mocked(continueStory).mock.calls[0][0].editor_context).toEqual({
      scene_title: '黄昏', scene_description: '雾未散', character_ids: [2, 1],
      include_terms: true, constraints: references.constraints,
    })
    ai.aiReferenceOptions.value = { characters: false, terms: false, branches: false }
    vi.mocked(continueStory).mockResolvedValueOnce({
      generated_text: '回来', references: { terms: [], constraints: [] },
    } as any)
    await ai.sendToAI()
    expect(vi.mocked(continueStory).mock.calls[1][0]).toMatchObject({
      use_rag: false, refresh: true,
      editor_context: { character_ids: [], include_terms: false, constraints: [] },
    })
    expect(ai.aiDetails.value.references?.terms).toEqual([])
    expect(ai.aiRefs.value).toEqual([])
    ai.aiCandidateIndex.value = 0
    expect(ai.aiDetails.value.references).toEqual(references)
    expect(ai.aiRefs.value[0].name).toBe('角色2')
    ai.openAIDialog(0)
    expect(ai.aiDetails.value.references).toBeUndefined()
  })

  it('润色带原句，上一稿编辑结果不被重新生成覆盖，采用后能撤销并保留本地草稿', async () => {
    const { assistant: ai, dialogues, pushHistory, markDirty } = createAssistant()
    ai.openAIDialog(2)
    ai.aiQuestion.value = '克制一些'
    vi.mocked(continueStory).mockResolvedValueOnce({ generated_text: '第一稿' } as any)
    await ai.sendToAI('polish')
    expect(vi.mocked(continueStory).mock.calls[0][0].user_input).toContain('第三句')
    ai.aiAnswer.value = '改过的候选'
    vi.mocked(continueStory).mockResolvedValueOnce({ generated_text: '第二稿' } as any)
    await ai.sendToAI('polish')
    expect(vi.mocked(continueStory).mock.calls[1][0].refresh).toBe(true)
    expect(ai.aiAnswer.value).toBe('第二稿')
    ai.aiCandidateIndex.value = 0
    expect(dialogues.value[2].content_text).toBe('第三句')
    ai.applyAIAnswer()
    expect(dialogues.value[2].content_text).toBe('改过的候选')
    expect(pushHistory).toHaveBeenCalledOnce()
    expect(markDirty).toHaveBeenCalledOnce()
  })

  it('切换目标后，迟到的回复和进度不再进入新弹窗', async () => {
    const { assistant: ai } = createAssistant()
    ai.openAIDialog(0)
    ai.aiQuestion.value = '开头'
    let finish!: (v: any) => void
    vi.mocked(continueStory).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const old = ai.sendToAI()
    const [params, opts] = vi.mocked(continueStory).mock.calls[0]
    expect(params.history).toEqual([])
    ai.aiDialogVisible.value = false
    expect(opts?.signal?.aborted).toBe(true)
    ai.openAIDialog(2)
    ai.aiQuestion.value = '第三句'
    vi.mocked(continueStory).mockResolvedValueOnce({ generated_text: '新结果' } as any)
    await ai.sendToAI()
    opts?.onProgress?.({ progress: { stage: '旧进度' } } as any)
    finish({ generated_text: '过期结果' })
    await old
    expect(ai.aiStage.value).toBe('')
    expect(ai.aiAnswer.value).toBe('新结果')
  })

  it('原文有变化时禁止覆盖，插入下一条只带角色和立绘', () => {
    const { assistant: ai, dialogues, markDirty, selectDialogue } = createAssistant()
    Object.assign(dialogues.value[2], { avatar_id: 42, content_id: 22, voice_url: 'old.wav' })
    ai.openAIDialog(2)
    ai.aiAnswer.value = 'AI句子'
    dialogues.value[2].content_text = '新原文'
    ai.applyAIAnswer()
    expect(markDirty).not.toHaveBeenCalled()
    ai.applyAIAnswer('insert')
    expect(dialogues.value[2].content_text).toBe('新原文')
    expect(dialogues.value[3]).toMatchObject({ order_num: 4, content_text: 'AI句子', character_id: 2, avatar_id: 42 })
    expect(dialogues.value[3].voice_url).toBeUndefined()
    expect(dialogues.value[3].content_id).toBeUndefined()
    expect(dialogues.value[4].order_num).toBe(5)
    expect(selectDialogue).toHaveBeenCalledWith(3)
  })

  it('重试失败时仍能选用之前的成功结果', async () => {
    const { assistant: ai } = createAssistant()
    ai.openAIDialog(1)
    ai.aiQuestion.value = '继续'
    ai.aiAnswer.value = '保留的旧稿'
    vi.mocked(continueStory).mockRejectedValueOnce(new Error('超时'))
    await ai.sendToAI()
    expect(ai.aiAnswer.value).toBe('保留的旧稿')
  })
})
