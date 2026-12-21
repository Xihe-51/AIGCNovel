import { describe, expect, it } from 'vitest'
import { buildWritingContext, mentionedCharacters } from '../sceneAiContext'

const all = { characters: true, terms: true, branches: true }
const name = (id: number) => '演员' + id
const variables = [
  { name: 'hope', label: '期待', variable_id: 1 },
  { name: 'trust', label: '信任', variable_id: 2 },
]
const group = {
  mode: 'or',
  items: [{ variable: 'trust', op: '>=', value: 3 }, { variable: 'hope', op: '!=', value: 0 }],
}

describe('剧本即时参考资料', () => {
  it('明确点名的人物排在近期说话人之前，同名和被包含的短名不误选', () => {
    const cast = ['小月', '王医', '王医生', '阿久', '小月', '月'].map((name, i) => ({ name, character_id: i + 5 }))
    const ids = mentionedCharacters('让王医生叫住小月，阿久在门口等。', cast)
    expect(ids).toEqual([7, 8])
    const rows = [1, 2, 3, 4].map(character_id => ({ character_id, content_type: '对话', content_text: '一句' }))
    expect(buildWritingContext(rows, 3, {}, {}, all, name, ids).snapshot.character_ids).toEqual([4, 7, 8, 3])
  })

  it('当前说话人优先，去重、跳过空白与旁白，不读取后面的人物和台词', () => {
    const rows = [7, 5, 1, 2, 3, 2, 9, 6, 4, 8].map(character_id => ({
      content_type: '对话', character_id, content_text: '第' + character_id + '句',
    }))
    rows[6].content_type = '描述'
    rows[7].content_text = '  '
    rows[8].content_text = ''
    const { snapshot, preview } = buildWritingContext(rows, 8, { title: '雨中', description: '' }, {}, all, name)
    expect(snapshot).toEqual({
      scene_title: '雨中', scene_description: '', character_ids: [4, 2, 3, 1], include_terms: true, constraints: [],
    })
    expect(preview.names).toEqual(['演员4', '演员2', '演员3', '演员1'])
    expect(buildWritingContext(rows, 0, {}, {}, all, name).snapshot.character_ids).toEqual([7])
  })

  it('场景、台词、选项和数值变化使用当前草稿的规则，永不拼接跳转目标或初值', () => {
    const rows = [{
      content_type: '选择', branch_condition: group, _effects: [{ variable_id: 2, delta: -5 }],
      _choices: [
        { choice_text: '  递出纸船 ', cond_mode: 'and', cond_items: group.items, target_content_id: 123 },
        { choice_text: '走开', cond_items: [{ variable: '' }] },
        { choice_text: '' },
      ],
    }, { content_id: 123, content_text: '不要透露的结局' }]
    const state = {
      variables, sceneLock: { variable: 'trust', op: '<=', value: 8 },
      effects: [{ variable_id: 2, delta: 99 }], jump: { conditions: { variable: 'stale' } },
    }
    const { snapshot } = buildWritingContext(rows, 0, {}, state, all, name)
    expect(snapshot.constraints).toEqual([
      '进入场景需满足：信任 ≤ 8', '显示本句需满足：信任 ≥ 3 或 期待 ≠ 0', '本句生效后：信任 -5',
      '选项「递出纸船」显示条件：信任 ≥ 3 且 期待 ≠ 0', '选项「走开」',
    ])
    expect(JSON.stringify(snapshot)).not.toContain('结局')
  })

  it('已清空效果不会回填，自动跳转保留条件，关掉参考项时不随请求提交', () => {
    const row = { content_type: '对话', character_id: 1 }
    const state = { variables, effects: [{ variable_id: 2, delta: 3 }], jump: { conditions: group } }
    expect(buildWritingContext([row], 0, {}, state, all, name).snapshot.constraints)
      .toEqual(['本句生效后：信任 +3', '自动跳转条件：信任 ≥ 3 或 期待 ≠ 0'])
    const off = { terms: false, branches: false, characters: false }
    const { snapshot, preview } = buildWritingContext([{ ...row, _effects: [] }], 0, {}, state, off, name)
    expect(snapshot).toMatchObject({ constraints: [], include_terms: false, character_ids: [] })
    expect(preview.constraints).toEqual(['自动跳转条件：信任 ≥ 3 或 期待 ≠ 0'])
  })

  it('超长条件不截断语义，场景限制按字符处理，不拆开增补汉字', () => {
    const row = { content_type: '选择', _choices: [
      { choice_text: '长'.repeat(180) },
      ...Array.from({ length: 11 }, (_, i) => ({ choice_text: '选项' + i })),
    ] }
    const scene = { description: '𠮷'.repeat(801) }
    const { snapshot, preview } = buildWritingContext([row], 0, scene, {}, all, name)
    expect(snapshot.scene_description).toEqual('𠮷'.repeat(800))
    expect(preview.sceneClipped).toBe(true)
    expect(snapshot.constraints).toHaveLength(10)
    expect(snapshot.constraints[0]).toBe('选项「选项0」')
    expect(preview.omittedRules).toBe(2)
  })
})
