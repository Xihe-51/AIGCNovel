import { describe, expect, it } from 'vitest'
import { packHistory, unpackHistory } from '../playerHistory'

const size = (rows: unknown[]) => new TextEncoder().encode(JSON.stringify(rows)).length

function route(count: number) {
  return Array.from({ length: count }, (_, i) => ({
    content_id: i + 1, character_id: 3, content_type: '对话', scene_id: 2, scene_title: '黄昏的庭院',
    content_text: `庭院深处传来第${i + 1}声钟响。窗前的少女望向远方，山间的风吹动她的裙摆。`,
    voice_url: '/static/project/7/audio/take_0000000000000000.wav',
    project_id: 7, order_num: i + 1, branch_condition: null, avatar_id: null, emotion: null,
    translations: {},
  }))
}

describe('回想与存档体积', () => {
  it('1500 句的保存结果保留回想需要的内容，移除音频、演出和编辑数据', () => {
    const lines = route(1500)
    expect(size(lines)).toBeGreaterThan(512 * 1024)
    const packed = packHistory(lines)
    expect(size(packed)).toBeLessThan(384 * 1024)
    expect(packed).toHaveLength(lines.length)
    expect(packed[0]).toEqual({ content_id: 1, character_id: 3, content_text: lines[0].content_text,
      scene_id: 2, scene_title: '黄昏的庭院' })
    expect(lines[0].voice_url).toContain('take_')
  })

  it('长路线按经过顺序恢复，保留重复选择、译文、缺失提示及最后几行正文', () => {
    const lines = route(6000)
    lines[0].translations = { en: 'One' }
    const choice = { ...lines[1], chosen: '留下', chosen_path_id: 20, translations: { en: 'Stay?' } }
    const history = [lines[0], choice, lines[0], { ...choice, chosen: '前进', chosen_path_id: 21 }, ...lines.slice(2)]
    const packed = packHistory(history)
    expect(size(packed)).toBeLessThan(384 * 1024)
    expect(packed[0]).toEqual({ history_ref: 1 })
    expect(packed[packed.length - 1].content_text).toBe(lines[5999].content_text)
    const loaded = unpackHistory(packed, [{ scene_id: 2, title: '庭院' }], { 2: [lines[0], ...lines.slice(3)] }, '已删除')
    expect(loaded).toHaveLength(history.length)
    expect(loaded[0]).toMatchObject({ content_id: 1, scene_title: '庭院', translations: { en: 'One' } })
    expect(loaded[2]).toEqual(loaded[0])
    expect(loaded[1]).toMatchObject({ chosen: '留下', chosen_path_id: 20, translations: { en: 'Stay?' } })
    expect(loaded[3]).toMatchObject({ chosen: '前进', chosen_path_id: 21 })
    expect(loaded[4]).toMatchObject({ content_id: 3, content_text: '已删除' })
  })

  it('旧存档无需补全，没有编号的回想不会丢失', () => {
    const legacy = { scene_title: '第一幕', content_text: '回来吧。', chosen: '继续' }
    expect(unpackHistory([legacy, null, 99], [], {}, '已删除')).toEqual([legacy])
    expect(unpackHistory({}, [], {}, '已删除')).toEqual([])
    expect(packHistory([legacy, ...route(3000)])[0]).toEqual(legacy)
  })
})
