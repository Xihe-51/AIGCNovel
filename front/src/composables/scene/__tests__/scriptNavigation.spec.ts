import { describe, expect, it } from 'vitest'
import { scriptMatches, targetOptions } from '../scriptNavigation'

const cast = [{ character_id: 1, name: '春雨' }]
const rows = [
  { content_id: 10, order_num: 1, content_text: '开场' },
  { character_id: 1, content_text: 'HELLO' },
  { content_id: 8, order_num: 3, content_text: '要如何选择', _choices: [{ choice_text: '打开信封' }] },
]
describe('全场景定位', () => {
  it('行号匹配当前顺序，匹配正文、说话人和选项文案', () => {
    expect(scriptMatches(rows, cast, '#3')).toEqual([2])
    expect(scriptMatches(rows, cast, '#4')).toEqual([])
    expect(scriptMatches(rows, cast, 'hello')).toEqual([1])
    expect(scriptMatches(rows, cast, '春雨')).toEqual([1])
    expect(scriptMatches(rows, cast, '信封')).toEqual([2])
    expect(scriptMatches(rows, cast, '')).toEqual([])
  })
  it('同一 ID 以当前草稿为准，保留跨场景标题和其他节点，忽略无 ID 的新行', () => {
    const options = targetOptions([
      { content_id: 10, content_text: '旧文字', scene_title: '月夜', order_num: 2 },
      { content_id: 11, content_text: '远处', scene_title: '长桥', order_num: 1 },
    ], rows, cast)
    expect(options).toHaveLength(3)
    expect(options[0].label).toContain('月夜 · #1 旁白：开场')
    expect(options[1].label).toContain('长桥')
  })
})
