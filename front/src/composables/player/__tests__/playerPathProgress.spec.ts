/** 挂载完整播放器控制器和面板，接口替身保存真实的存档请求与选项上报。 */
import { afterEach, expect, it, vi } from 'vitest'
import { createApp, h, type App } from 'vue'
import { flushPromises } from '@vue/test-utils'
import { ElMessage } from 'element-plus'
import request from '@/utils/request'
import { usePlayerController, type PlayerCore } from '../usePlayerController'
import { usePlayerPanels, type PlayerPanels } from '../usePlayerPanels'

vi.mock('@/utils/request', async (original) => {
  const api = await original<typeof import('@/utils/request')>()
  const axios = (await import('axios')).default
  return { ...api, default: axios.create(), canUseCloudWrites: () => true }
})
vi.mock('element-plus', () => ({
  ElMessage: { warning: vi.fn(), success: vi.fn(), info: vi.fn(), error: vi.fn() },
  ElMessageBox: { confirm: vi.fn(), alert: vi.fn() },
}))

const story = (): Record<string, any> => ({
  '/project/project/7': { project_id: 7, user_id: 35 },
  '/project/scenes/7': [{ scene_id: 9, order_num: 1, title: '草原' }],
  '/project/dialogues/9': [
    { content_id: 1, content_type: '选择', content_text: '决定' },
    { content_id: 2, content_type: '描述', content_text: '秘密路线A',
      branch_condition: { variable: 'affection', op: '>=', value: 10 } },
    { content_id: 3, content_type: '描述', content_text: '路线B' },
    { content_id: 4, content_type: '描述', content_text: '结尾' },
  ],
  '/project/branches/7': [
    { path_id: 1, source_content_id: 1, target_content_id: 2, choice_text: 'A' },
    { path_id: 2, source_content_id: 1, target_content_id: 3, choice_text: 'B' },
  ],
  '/project/variables/7': [
    { variable_id: 1, name: 'affection', label: '好感度', initial_value: 0 },
    { variable_id: 2, name: 'behavior_review', initial_value: 0 },
    { variable_id: 3, name: 'behavior_hesitation', initial_value: 0 },
  ],
  '/project/effects/7': [{ variable_id: 1, content_id: 3, delta: 5 }],
})

let app: App | undefined
const close = () => {
  app?.unmount()
  app = undefined
}
afterEach(() => {
  close()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

async function openPlayer(api: Record<string, any>) {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
  const choices: number[] = []
  request.defaults.adapter = async config => {
    const path = config.url!
    if (path === '/project/play_event/7') {
      const event = JSON.parse(config.data)
      if (event.event_type === 'choice') choices.push(event.path_id)
    }
    if (path.startsWith('/project/saves/') && config.method === 'put') {
      api[path] = { ...JSON.parse(config.data), slot: Number(path.split('/').pop()) }
    }
    return { data: { success: true, data: api[path] ?? [] }, status: 200, config, headers: {}, statusText: 'OK' }
  }
  let core!: PlayerCore
  let panels!: PlayerPanels
  app = createApp({
    setup() {
      core = usePlayerController({
        projectId: () => 7, releaseMode: () => false, routeQuery: () => ({}), goHome: vi.fn(),
      })
      panels = usePlayerPanels(core)
      return () => h('span')
    },
  })
  app.mount(document.createElement('div'))
  await flushPromises()
  expect(core.loading.value).toBe(false)
  expect(core.error.value).toBe('')
  return { core, panels, choices }
}

it('续读保留真实选择和选项编号，隐藏未访问台词，旧档缺失历史时不推断路线', async () => {
  const api = story()
  const first = await openPlayer(api)
  first.core.handleChoiceSelect(2)
  await flushPromises()
  first.core.panelPort.saveProgress(true)
  const saved = JSON.parse(localStorage.getItem('aigc:player:v2:guest:reader:7:progress')!)
  expect(saved.historyDialogues).toMatchObject([{ content_id: 1, chosen: 'B', chosen_path_id: 2 }])
  close()
  const resumed = await openPlayer(api)
  expect(resumed.core.currentDialogue.value.content_id).toBe(3)
  expect(resumed.core.historyDialogues.value).toEqual(saved.historyDialogues)
  expect(resumed.core.historyItemViews.value).toMatchObject([{ text: '决定', choiceText: 'B' }])
  close()
  delete saved.historyDialogues
  localStorage.setItem('aigc:player:v2:guest:reader:7:progress', JSON.stringify(saved))
  const legacy = await openPlayer(api)
  expect(legacy.core.historyDialogues.value).toEqual([])
})

it.each(['本地', '云端'])('%s存档跨版本移动台词不重复加好感，离开并再次进入仍结算', async mode => {
  const api = story()
  const first = await openPlayer(api)
  first.core.handleChoiceSelect(2)
  await flushPromises()
  expect(first.core.variableValues.value.affection).toBe(5)
  expect(first.core.lastEffectKey.value).toBe('0:2:3')
  if (mode === '云端') await first.panels.saveToSlot(1)
  else first.core.panelPort.saveProgress(true)
  close()
  api['/project/dialogues/9'].splice(2, 0, { content_id: 5, content_type: '描述', content_text: '新增' })
  const { core, panels } = await openPlayer(api)
  if (mode === '云端') await panels.loadFromSlot(1)
  await flushPromises()
  expect(core.currentDialogue.value.content_id).toBe(3)
  expect(core.currentDialogueIndex.value).toBe(3)
  expect(core.variableValues.value.affection).toBe(5)
  expect(core.historyDialogues.value).toMatchObject([{ chosen: 'B', chosen_path_id: 2 }])
  core.jumpToDialogue(4)
  await flushPromises()
  core.jumpToDialogue(3)
  await flushPromises()
  expect(core.variableValues.value.affection).toBe(10)
})

it('目标台词不满足时展示锁定条件，只将有效选择加入回想和统计', async () => {
  const { core, choices } = await openPlayer(story())
  expect(core.dialogueChoiceViews.value[0].locked).toBe(true)
  expect(core.dialogueChoiceViews.value[0].lockText).toContain('好感度 ≥ 10')
  core.handleChoiceSelect(1)
  await flushPromises()
  expect(core.currentDialogue.value.content_id).toBe(1)
  expect(core.historyDialogues.value).toEqual([])
  expect(choices).toEqual([])
  core.handleChoiceSelect(2)
  await flushPromises()
  expect(core.historyDialogues.value).toMatchObject([{ chosen: 'B' }])
  expect(choices).toEqual([2])
})

it.each(['本地', '云端'])('%s原场景和台词均被移除时从首个可播节点重开，保留原档', async mode => {
  const api = story()
  api['/project/scenes/7'].unshift({ scene_id: 8, order_num: 0, title: '锁定' })
  api['/project/scene_locks/7'] = { 8: { variable: 'affection', op: '>=', value: 10 } }
  api['/project/dialogues/8'] = [{ content_id: 8, content_type: '描述', content_text: '不可播放' }]
  api['/project/effects/7'].push({ variable_id: 1, content_id: 8, delta: 20 })
  const stale = {
    variables: { affection: 80 }, lastEffectKey: '5:8:99',
    historyDialogues: [{ content_id: 97, content_text: '旧路线' }], triggeredEndings: [3],
  }
  const oldLocal = JSON.stringify({
    ...stale, currentSceneId: 77, currentContentId: 99, currentSceneIndex: 5, currentDialogueIndex: 8,
  })
  const oldCloud = { state: { ...stale, scene_id: 77, content_id: 99, sceneIndex: 5, dialogueIndex: 8 } }
  if (mode === '本地') localStorage.setItem('aigc:player:v2:guest:reader:7:progress', oldLocal)
  else api['/project/saves/7/1'] = oldCloud
  const { core, panels } = await openPlayer(api)
  if (mode === '云端') {
    core.handleChoiceSelect(2)
    await flushPromises()
    await panels.loadFromSlot(1)
    await flushPromises()
  }
  expect(core.currentScene.value.scene_id).toBe(9)
  expect(core.currentDialogue.value.content_id).toBe(1)
  expect(core.historyDialogues.value).toEqual([])
  expect(core.triggeredEndings.value.size).toBe(0)
  expect(core.variableValues.value.affection).toBe(0)
  expect(ElMessage.warning).toHaveBeenCalledWith(expect.stringContaining('存档位置'))
  expect(localStorage.getItem('aigc:player:v2:guest:reader:7:progress')).toBe(mode === '本地' ? oldLocal : null)
  if (mode === '云端') expect(api['/project/saves/7/1']).toBe(oldCloud)
})

it('回退后回看次数累加，能够解锁依赖该变量的场景', async () => {
  const api = story()
  api['/project/scenes/7'].push({ scene_id: 10, order_num: 2, title: '山谷' })
  api['/project/dialogues/10'] = [{ content_id: 6, content_type: '描述', content_text: '隐藏分支' }]
  api['/project/branches/7'][0].target_content_id = 6
  api['/project/scene_locks/7'] = { 10: { variable: 'behavior_review', op: '>=', value: 2 } }
  const { core, choices } = await openPlayer(api)
  for (let i = 1; i <= 2; i++) {
    expect(core.currentChoices.value[0].locked).toBe(true)
    core.handleChoiceSelect(1)
    core.handleChoiceSelect(2)
    await flushPromises()
    core.rollbackOneLine()
    await flushPromises()
    expect(core.variableValues.value.behavior_review).toBe(i)
    expect(core.variableValues.value.affection).toBe(0)
  }
  expect(core.currentChoices.value[0].locked).toBe(false)
  core.handleChoiceSelect(1)
  await flushPromises()
  expect(core.currentScene.value.scene_id).toBe(10)
  expect(choices).toEqual([2, 1])
})

it('按点击时的犹豫时长判断，失败后继续计时，成功才提交本轮数值', async () => {
  const api = story()
  const now = vi.spyOn(Date, 'now').mockReturnValue(10000)
  const timing = { variable: 'behavior_hesitation', op: '>=', value: 3 }
  api['/project/dialogues/9'][1].branch_condition = { mode: 'and', items: [timing] }
  api['/project/branches/7'][0].conditions = { ...timing, value: 1 }
  const { core, choices } = await openPlayer(api)
  expect(core.currentChoices.value[0].locked).toBe(false)
  now.mockReturnValue(12000)
  core.handleChoiceSelect(1)
  await flushPromises()
  expect(core.variableValues.value.behavior_hesitation).toBe(0)
  expect(choices).toEqual([])
  now.mockReturnValue(14000)
  core.handleChoiceSelect(1)
  await flushPromises()
  expect(core.currentDialogue.value.content_id).toBe(2)
  expect(core.variableValues.value.behavior_hesitation).toBe(4)
  expect(choices).toEqual([1])
})
