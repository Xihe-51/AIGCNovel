/**
 * 场景数据装载：进入编辑器时把场景本体、剧情节点、变量、角色、台词一次拉齐，
 * 并按顺序驱动其它 composable 的加载钩子（剧情锁 → 分支 → 审校状态 → 草稿恢复）。
 *
 * 跨 composable 的动作全部以回调注入，这里不反向依赖它们；
 * 状态（scene/projectId/dialogues/...）由父级持有并传入，方便其它 composable 共享。
 */
import { nextTick } from 'vue'
import type { Ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getSceneById,
  getDialoguesBySceneId,
  getCharactersByProjectId,
} from '@/api/dialogue'
import { getCharacterAvatarsBatch } from '@/api/character'
import { getStoryGraph } from '@/api/branch'
import { listVariables, listEffects } from '@/api/variable'

/** 原始数值变化列表 → 按 content_id 聚合，节点级编辑可直接取用。纯函数。 */
export const groupEffectsByContent = (all: any[] | null | undefined) => {
  const map: Record<string, any[]> = {}
  for (const e of all || []) {
    if (!map[e.content_id]) map[e.content_id] = []
    map[e.content_id].push({
      variable_id: e.variable_id,
      label: e.label,
      delta: e.delta,
    })
  }
  return map
}

/** 台词按 order_num 升序；返回新数组，不改入参。纯函数。 */
export const sortDialoguesByOrder = (list: any[] | null | undefined) =>
  [...(list || [])].sort((a, b) => (a?.order_num ?? 0) - (b?.order_num ?? 0))

export interface SceneLoaderContext {
  sceneId: () => string | number
  focusContentId: () => number | null | undefined
  scene: Ref<any>
  projectId: Ref<string | number>
  dialogues: Ref<any[]>
  projectNodes: Ref<any[]>
  variables: Ref<any[]>
  effectsMap: Ref<Record<string, any>>
  characters: Ref<any[]>
  loading: Ref<boolean>
  error: Ref<string>
  sceneReady: Ref<boolean>
  loadSceneLock: (initial?: unknown) => Promise<void> | void
  resetSnapshot: () => void
  loadJumpMap: () => Promise<Map<number, any[]> | null>
  loadFsmStates: () => void
  ensureChoices: (dialogue: any, force: boolean, groups: Map<number, any[]> | null) => Promise<any>
  resetBase?: (rows: any[], groups: Map<number, any[]> | null, effects: Record<string, any[]>) => void
  resetHistory: () => void
  maybeRestoreDraft: () => Promise<void> | void
  focusDialogueByContentId: (contentId: any) => void
}

export function useSceneLoader(ctx: SceneLoaderContext) {
  const { sceneId, focusContentId, scene, projectId, dialogues } = ctx
  const { projectNodes, variables, effectsMap, characters } = ctx
  const { loading, error, sceneReady } = ctx

  /** 加载项目全部剧情节点（供分支跳转目标选择，支持跨场景） */
  const loadProjectNodes = async () => {
    if (!projectId.value) return
    try {
      const graph = await getStoryGraph(Number(projectId.value), false)
      projectNodes.value = graph?.nodes || []
    } catch (e) {
      console.warn('加载项目剧情节点失败，分支目标仅限当前场景:', e)
      projectNodes.value = []
    }
  }

  /** 加载项目变量与全部节点的数值变化 */
  const loadVariablesAndEffects = async () => {
    if (!projectId.value) return
    try {
      const [definitions, all] = await Promise.all([
        listVariables(Number(projectId.value)), listEffects(Number(projectId.value)),
      ])
      variables.value = definitions
      effectsMap.value = groupEffectsByContent(all)
    } catch (e) {
      console.warn('加载变量/数值变化失败:', e)
      variables.value = []
      effectsMap.value = {}
    }
  }

  // 限制单次查询串长度。立绘与差分层按角色归组，避免每个角色一次请求。
  const loadCharacters = async (pid: number) => {
    if (!pid) return []
    const chars = (await getCharactersByProjectId(pid)) || []
    const byId = new Map<number, any[]>()
    for (let start = 0; start < chars.length; start += 100) {
      const ids = chars.slice(start, start + 100).map((c: any) => c.character_id)
      for (const avatar of await getCharacterAvatarsBatch(ids)) {
        if (!byId.has(avatar.character_id)) byId.set(avatar.character_id, [])
        byId.get(avatar.character_id)!.push(avatar)
      }
    }
    return chars.map((ch: any) => ({ ...ch, avatars: byId.get(ch.character_id) || [] }))
  }

  const fetchSceneData = async () => {
    try {
      loading.value = true
      sceneReady.value = false
      const sceneIdNum = Number(sceneId())
      if (isNaN(sceneIdNum)) throw new Error('无效的场景ID')

      const sceneData = await getSceneById(sceneIdNum)
      scene.value = sceneData

      // 先确定 projectId：ensureChoices 依赖它，否则已有分支选项会加载成空数组
      // （表现为「库里有分支，编辑器里一个选项都不显示」）
      projectId.value = sceneData.project_id || ''
      const [dialoguesData, cast, groups] = await Promise.all([
        getDialoguesBySceneId(sceneIdNum), loadCharacters(Number(projectId.value)),
        ctx.loadJumpMap(), loadProjectNodes(), loadVariablesAndEffects(), ctx.loadSceneLock(sceneData.scene_lock),
      ])
      characters.value = cast
      // 场景设置与剧情锁加载完成后才建立基线，避免加载过程被误判成用户改动
      ctx.resetSnapshot()
      sceneReady.value = true
      const rows = sortDialoguesByOrder(dialoguesData)
      await Promise.all(rows.filter(d => d.content_type === '选择')
        .map(d => ctx.ensureChoices(d, false, groups)))
      ctx.resetBase?.(rows, groups, effectsMap.value)
      dialogues.value = rows
      ctx.loadFsmStates()

      // 重置历史，并检查是否有上次未保存的本地草稿
      ctx.resetHistory()
      // 台词卡首次渲染会初始化 _effects。先完成这次渲染，再记录恢复弹窗的比较基准。
      await nextTick()
      await ctx.maybeRestoreDraft()

      nextTick(() => {
        const target = focusContentId()
        if (target) ctx.focusDialogueByContentId(target)
      })
    } catch (err: any) {
      sceneReady.value = false
      console.error('获取场景数据失败:', err)
      error.value = err?.message || '获取数据失败，请稍后重试'
      ElMessage.error(error.value)
    } finally {
      loading.value = false
    }
  }

  return { loadProjectNodes, loadVariablesAndEffects, fetchSceneData }
}
