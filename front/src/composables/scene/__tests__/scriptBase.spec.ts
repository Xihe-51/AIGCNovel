import { describe, expect, it } from 'vitest'
import { createScriptBase } from '../scriptBase'

describe('场景提交基线', () => {
  it('编辑与撤销不修改基线，台词和选项分开保存', () => {
    const base = createScriptBase()
    const row = { content_id: 1, content_text: '开门', content_type: '选择', branch_condition: { value: 1 } }
    const edge = { path_id: 4, target_content_id: 2, choice_text: '进入', conditions: { value: 5 } }
    base.reset([row], new Map([[1, [edge]]]), {})
    row.branch_condition.value = 2
    edge.conditions.value = 3
    expect(base.get()[1].line.branch_condition.value).toBe(1)
    expect(base.get()[1].choices?.[0].conditions.value).toBe(5)
    expect(base.get()[1].effects).toEqual([])
    base.setChoices(1, [edge])
    expect(base.get()[1].line.branch_condition.value).toBe(1)
    base.setLine(row)
    expect(base.get()[1].choices?.[0].conditions.value).toBe(3)
    expect(base.get()[1].line.branch_condition.value).toBe(2)
  })
  it('合并后采用远端数据，挂起输入和恢复草稿不会冒用新版本', () => {
    const base = createScriptBase()
    base.reset([{ content_id: 1, content_text: '旧' }, { content_id: 2 }], new Map(), {})
    const old = JSON.parse(JSON.stringify(base.get()))
    const latest = [{ content_id: 1, content_text: '新', _merged: true }]
    base.saved(latest, true)
    expect(base.get()[1].line.content_text).toBe('旧')
    base.saved(latest, false)
    expect(base.get()[1].line.content_text).toBe('新')
    expect(base.get()[2]).toBeUndefined()
    base.restore(old)
    expect(base.get()[1].line.content_text).toBe('旧')
  })
})
