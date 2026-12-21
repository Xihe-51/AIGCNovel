import type { Scene } from '@/api/scenes'
import type { StoryGraph } from '@/api/branch'
import { sequencePairs, type CanvasPoint } from './storyGraph'

export const CARD_W = 184
export const CARD_H = 70
const STEP_X = CARD_W + 86
const STEP_Y = CARD_H + 78

export const sceneLabels = { start: '起始场景', middle: '普通场景', branch: '分支场景', ending: '结局场景' }
export type SceneKind = keyof typeof sceneLabels
export interface SceneCard extends CanvasPoint {
  id: number
  title: string
  order: number
  kind: SceneKind
  detail: string
  unreachable: boolean
}
type SceneLink = { from: number; to: number; branch: boolean; choices: string[] }

/** 沿阅读方向往返排布，换行时相邻场景垂直对齐。 */
export function layoutCards(cards: SceneCard[], columns: number) {
  cards.forEach((card, i) => {
    const row = Math.floor(i / columns)
    card.x = (row % 2 ? columns - 1 - i % columns : i % columns) * STEP_X
    card.y = row * STEP_Y
  })
}

export function buildSceneFlow(scenes: Scene[], graph: StoryGraph | null) {
  const ordered = [...scenes].sort((a, b) => a.order_num - b.order_num || a.scene_id - b.scene_id)
  const sceneIds = new Set(ordered.map(s => s.scene_id))
  const links = new Map<string, SceneLink>()
  const link = (from: number, to: number, branch: boolean, text = '') => {
    if (from === to || !sceneIds.has(from) || !sceneIds.has(to)) return
    const key = from + '-' + to
    const entry = links.get(key) ?? { from, to, branch, choices: [] as string[] }
    if (branch && text && !entry.choices.includes(text)) entry.choices.push(text)
    links.set(key, entry)
  }
  const nodes = graph?.nodes ?? []
  const byId = new Map(nodes.map(n => [n.content_id, n]))
  const byScene = new Map<number, typeof nodes>()
  for (const node of nodes) {
    if (!byScene.has(node.scene_id)) byScene.set(node.scene_id, [])
    byScene.get(node.scene_id)!.push(node)
  }
  const outgoing = new Map<number, number>()
  for (const edge of graph?.edges ?? []) {
    const from = byId.get(edge.source_content_id)
    const to = byId.get(edge.target_content_id)
    if (!from || !to) continue
    outgoing.set(from.content_id, (outgoing.get(from.content_id) || 0) + 1)
    link(from.scene_id, to.scene_id, true, edge.choice_text || '')
  }
  if (nodes.length) {
    for (const [a, b] of sequencePairs(nodes, new Set(outgoing.keys()))) link(a.scene_id, b.scene_id, false)
  } else {
    ordered.slice(1).forEach((s, i) => link(ordered[i].scene_id, s.scene_id, false))
  }

  const validation = graph?.validation
  const endings = new Set(validation?.terminal_nodes)
  const orphans = new Set(validation?.orphans)
  const cards = ordered.map((scene, i): SceneCard => {
    const lines = byScene.get(scene.scene_id) ?? []
    const choices = lines.filter(n => n.content_type === '选择').length
    const narration = lines.filter(n => n.content_type === '描述').length
    const fork = lines.some(n => (outgoing.get(n.content_id) || 0) > 1)
    let kind: SceneKind = 'middle'
    if (validation?.primary_start != null
      ? lines.some(n => n.content_id === validation.primary_start) : i === 0) kind = 'start'
    else if (fork || choices || (!graph && /分支|选择|分岔|岔路/.test(scene.title))) kind = 'branch'
    else if (lines.some(n => endings.has(n.content_id)) || (!graph && /结局|最终|尾声|结尾|结束/.test(scene.title))) kind = 'ending'
    return {
      id: scene.scene_id, order: scene.order_num, title: scene.title || '场景 ' + scene.order_num,
      kind, x: 0, y: 0, unreachable: lines.length > 0 && lines.every(n => orphans.has(n.content_id)),
      detail: lines.length
        ? `对话 ${lines.length - narration - choices} · 旁白 ${narration} · 选择 ${choices}${fork ? ' · 多分支出口' : ''}`
        : (scene.description || '暂无台词'),
    }
  })
  return { cards, links: Array.from(links.values()) }
}

/** 边的锚点取自当前卡片边界，缩放和拖拽后也保持对齐。跨列分支从上方绕过中间卡片。 */
export function flowPath(from: CanvasPoint, to: CanvasPoint) {
  const dx = to.x - from.x, dy = to.y - from.y
  const x = from.x + CARD_W / 2, y = from.y + CARD_H / 2
  const midX = x + dx / 2, midY = y + dy / 2
  if (Math.abs(dx) > STEP_X * 1.5 && Math.abs(dy) < CARD_H) {
    const dir = dx > 0 ? -1 : 1
    const y1 = y + dir * (CARD_H / 2 + 2)
    const control = midY + dir * (CARD_H / 2 + 76)
    return { d: `M ${x} ${y1} C ${x} ${control} ${x + dx} ${control} ${x + dx} ${y1 + dy}`,
      x: midX, y: midY + dir * (CARD_H / 2 + 58) - 7 }
  }
  if (Math.abs(dy) > STEP_Y * 1.5 && Math.abs(dx) < CARD_W) {
    const dir = dy > 0 ? 1 : -1
    const x1 = x + dir * (CARD_W / 2 + 2)
    const control = midX + dir * (CARD_W / 2 + 53)
    return { d: `M ${x1} ${y} C ${control} ${y} ${control} ${y + dy} ${x1 + dx} ${y + dy}`,
      x: midX + dir * (CARD_W / 2 + 35), y: midY - CARD_H / 2 - 13 }
  }
  if (Math.abs(dy) > CARD_H || Math.abs(dy) > Math.abs(dx)) {
    const offset = Math.sign(dy) * (CARD_H / 2 + 2)
    return { d: `M ${x} ${y + offset} C ${x} ${midY} ${x + dx} ${midY} ${x + dx} ${y + dy - offset}`,
      x: midX + (dx ? 0 : 40), y: midY - (dx ? 7 : -4) }
  }
  const offset = Math.sign(dx) * (CARD_W / 2 + 2)
  return { d: `M ${x + offset} ${y} C ${midX} ${y} ${midX} ${y + dy} ${x + dx - offset} ${y + dy}`,
    x: midX, y: midY - 9 }
}
