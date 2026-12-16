export interface ChoiceCondition {
  variable: string
  op: string
  value: any
}

export interface ChoiceEditorState {
  cond_mode: 'and' | 'or'
  cond_items: ChoiceCondition[]
}

export const emptyCondition = (): ChoiceCondition => ({ variable: '', op: '>=', value: 0 })

const emptyChoiceState = (): ChoiceEditorState => ({
  cond_mode: 'and',
  cond_items: [emptyCondition()],
})

/** 把 branch_paths.conditions（单条件或条件组）转成编辑器结构 */
export const parseChoiceConditions = (raw: any): ChoiceEditorState => {
  if (!raw || typeof raw !== 'object') return emptyChoiceState()
  if (Array.isArray(raw.items)) {
    const items = raw.items
      .filter((c: any) => c && typeof c === 'object')
      .map((c: any) => ({ variable: c.variable || '', op: c.op || '>=', value: c.value ?? 0 }))
    return {
      cond_mode: raw.mode === 'or' ? 'or' : 'and',
      cond_items: items.length ? items : [emptyCondition()],
    }
  }
  if (raw.variable) {
    return { cond_mode: 'and', cond_items: [{ variable: raw.variable, op: raw.op || '>=', value: raw.value ?? 0 }] }
  }
  return emptyChoiceState()
}

export function loadChoices(rows: any[]) {
  return rows.map(b => ({
    path_id: b.path_id,
    choice_text: b.choice_text || '',
    image_url: b.image_url || '',
    translations: b.translations || {},
    target_content_id: b.target_content_id,
    ...parseChoiceConditions(b.conditions),
  }))
}

/** 单独保存和整场保存走同一套校验。未填写完整的分支不能静默过滤。 */
export function encodeChoices(dialogue: any) {
  const seen = new Set<number>()
  if (dialogue._choicesFailed) throw new Error('分支读取失败，请重新载入场景再保存')
  return dialogue._choices.map((item: any) => {
    const text = (item.choice_text || '').trim()
    const target = Number(item.target_content_id)
    if (!text || !target) throw new Error('请为每个选项填写文案和跳转目标')
    if (target === Number(dialogue.content_id)) throw new Error('选项不能跳转到自己')
    if (seen.has(target)) throw new Error('存在重复的跳转目标，请调整后再保存')
    seen.add(target)
    const checks = (item.cond_items || []).filter((c: any) => c?.variable).map((c: any) => {
      if (c.value == null || !Number.isFinite(Number(c.value))) throw new Error('显示条件的比较值必须是数字')
      return { variable: c.variable, op: c.op || '>=', value: Math.trunc(Number(c.value)) }
    })
    return {
      path_id: item.path_id,
      target_content_id: target,
      choice_text: text,
      // 旧本地草稿可能没有这个字段，省略表示保留原图，空字符串才是主动移除。
      image_url: item.image_url,
      translations: item.translations,
      conditions: checks.length ? { mode: item.cond_mode === 'or' ? 'or' : 'and', items: checks } : null,
    }
  })
}
