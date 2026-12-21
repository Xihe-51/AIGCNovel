import type { StoryEditorContext } from '@/api/ai'
import type { ContentEffect, ProjectVariable } from '@/api/variable'
import type { SceneCharacterLike, SceneNodeLike } from '@/utils/scene'
import { describeSceneLock } from './useSceneLock'

export interface ReferenceOptions {
  characters: boolean
  terms: boolean
  branches: boolean
}

export interface WritingRules {
  sceneLock?: unknown
  variables?: Pick<ProjectVariable, 'variable_id' | 'name' | 'label'>[]
  effects?: Pick<ContentEffect, 'variable_id' | 'delta'>[]
  jump?: { conditions?: unknown } | null
}

export interface ReferencePreview {
  names: string[]
  constraints: string[]
  omittedRules: number
  sceneClipped: boolean
}

const MAX_ACTORS = 4
const MAX_RULES = 10
const MAX_RULE_LENGTH = 180

/** 只匹配作者在创作要求中点出的全名。重名时不代选，长名字优先于其中的短名字。 */
export function mentionedCharacters(request: string, cast: SceneCharacterLike[]) {
  if (!request.trim()) return []
  const matches = new Map<string, { id: number; start: number }>()
  for (const actor of cast) {
    const name = actor.name?.trim()
    const id = Number(actor.character_id)
    if (!name || !Number.isSafeInteger(id) || id < 1) continue
    const start = request.indexOf(name)
    if (start !== -1) matches.set(name, { id: matches.has(name) ? 0 : id, start })
  }
  const ordered = [...matches].sort(([a, x], [b, y]) => x.start - y.start || b.length - a.length)
  const result: number[] = []
  let end = 0
  for (const [name, { id, start }] of ordered) {
    if (start < end) continue
    end = start + name.length
    if (id) result.push(id)
    if (result.length === MAX_ACTORS) break
  }
  return result
}

/** 本句说话人、作者点名、前文角色依次优先。忽略空占位和转成旁白后遗留的编号。 */
function nearbySpeakers(rows: SceneNodeLike[], index: number, mentions: number[]) {
  const ids = new Set<number>()
  const add = (row: SceneNodeLike) => {
    const id = Number(row?.character_id)
    if (row?.content_type === '对话' && Number.isSafeInteger(id) && id > 0) ids.add(id)
  }
  add(rows[index])
  for (const id of mentions) {
    if (ids.size >= MAX_ACTORS) break
    ids.add(id)
  }
  for (let i = index - 1; i >= 0 && ids.size < MAX_ACTORS; i--) {
    const row = rows[i]
    if (row?.content_text?.trim()) add(row)
  }
  return Array.from(ids)
}

/** 仅描述本句相关的规则，不解析跳转目标，也不把变量初值当作当前值。 */
function currentRules(row: SceneNodeLike, rules: WritingRules) {
  const labels = new Map<string, string>()
  const byId = new Map<number, string>()
  for (const v of rules.variables || []) {
    labels.set(v.name, v.label || v.name)
    byId.set(Number(v.variable_id), v.label || v.name)
  }
  const constraints: string[] = []
  let omittedRules = 0
  const add = (rule: string) => {
    // 不从中间截断比较式或条件组，避免改变 AND/OR 语义。
    if (constraints.length >= MAX_RULES || Array.from(rule).length > MAX_RULE_LENGTH) omittedRules++
    else constraints.push(rule)
  }
  const entrance = describeSceneLock(rules.sceneLock, labels)
  const visible = describeSceneLock(row.branch_condition, labels)
  if (entrance) add('进入场景需满足：' + entrance)
  if (visible) add('显示本句需满足：' + visible)
  const effects = Array.isArray(row._effects) ? row._effects : rules.effects || []
  for (const effect of effects) {
    const label = byId.get(Number(effect?.variable_id))
    const delta = Number(effect?.delta)
    if (label && Number.isFinite(delta) && delta) add(`本句生效后：${label} ${delta > 0 ? '+' : ''}${delta}`)
  }
  if (row.content_type === '选择') {
    if (row._choicesFailed) omittedRules++
    else for (const option of row._choices || []) {
      const text = option.choice_text?.trim()
      if (!text) continue
      const checks = describeSceneLock({ mode: option.cond_mode, items: option.cond_items }, labels)
      add(`选项「${text}」${checks ? '显示条件：' + checks : ''}`)
    }
  } else if (rules.jump) {
    const checks = describeSceneLock(rules.jump.conditions, labels)
    add(checks ? '自动跳转条件：' + checks : '本句后自动跳转')
  }
  return { constraints, omittedRules }
}

export function buildWritingContext(
  rows: SceneNodeLike[], index: number,
  scene: { title?: string; description?: string | null },
  rules: WritingRules, options: ReferenceOptions, nameOf: (id: number) => string,
  mentions: number[] = []
): { snapshot: StoryEditorContext; preview: ReferencePreview } {
  const ids = nearbySpeakers(rows, index, mentions)
  const { constraints, omittedRules } = currentRules(rows[index], rules)
  const description = Array.from(scene.description ?? '')
  return {
    snapshot: {
      scene_title: scene.title == null ? undefined : Array.from(scene.title).slice(0, 100).join(''),
      scene_description: scene.description === undefined ? undefined : description.slice(0, 800).join(''),
      character_ids: options.characters ? ids : [],
      include_terms: options.terms,
      constraints: options.branches ? constraints : [],
    },
    preview: { names: ids.map(nameOf), constraints, omittedRules, sceneClipped: description.length > 800 },
  }
}
