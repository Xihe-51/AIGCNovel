import { describe, expect, it } from 'vitest'
import { buildSceneFlow, flowPath, layoutCards, CARD_H, CARD_W } from '../sceneFlow'
import type { Scene } from '@/api/scenes'
import type { StoryGraph } from '@/api/branch'

const scenes = ['河边', '渡口', '城中', '结局'].map((title, i) => ({
  scene_id: i + 1, title, order_num: i + 1,
})) as Scene[]

function tree() {
  return {
    nodes: scenes.map((s, i) => ({
      scene_id: s.scene_id, content_id: i + 11, order_num: 1, scene_order: i + 1,
      content_type: i === 1 ? '选择' : '描述',
    })),
    edges: [
      { source_content_id: 12, target_content_id: 14, choice_text: '坐船' },
      { source_content_id: 12, target_content_id: 14, choice_text: '步行' },
    ],
    validation: { primary_start: 11, terminal_nodes: [14], orphans: [13] },
  } as StoryGraph
}

describe('场景预览', () => {
  it('同一对场景合并分支名，分支取代原顺序线，场景显示真实可达性', () => {
    const { cards, links } = buildSceneFlow(scenes, tree())
    expect(cards.map(c => c.kind)).toEqual(['start', 'branch', 'middle', 'ending'])
    expect(cards.filter(c => c.unreachable).map(c => c.title)).toEqual(['城中'])
    expect(links.find(e => e.from === 2)).toEqual({ from: 2, to: 4, branch: true, choices: ['坐船', '步行'] })
    expect(links.some(e => e.from === 2 && e.to === 3)).toBe(false)
    expect(links.some(e => e.from === 1 && e.to === 2 && !e.branch)).toBe(true)
  })
  it('没有拓扑时按场景顺序展示，窄屏每行一幕', () => {
    const { cards, links } = buildSceneFlow([...scenes].reverse(), null)
    expect(links).toHaveLength(3)
    expect(cards.map(c => c.kind)).toEqual(['start', 'middle', 'middle', 'ending'])
    layoutCards(cards, 1)
    expect(cards.every(c => c.x === 0)).toBe(true)
    expect(cards[2].y).toBeGreaterThan(cards[1].y + CARD_H)
  })
  it('折行对齐，拖动时从卡片边缘重新计算连线', () => {
    const { cards } = buildSceneFlow(scenes, tree())
    layoutCards(cards, 3)
    expect(cards[2].x).toBe(cards[3].x)
    const edge = flowPath(cards[0], cards[1])
    expect(edge.d.startsWith('M ' + (CARD_W + 2) + ' ' + CARD_H / 2)).toBe(true)
    cards[1].y += 200
    expect(flowPath(cards[0], cards[1]).d).not.toBe(edge.d)
    expect(flowPath(cards[0], cards[2]).y).toBeLessThan(0)
  })
})
