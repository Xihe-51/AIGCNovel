import { formatChoiceTargetLabel } from '@/utils/scene'

export const PAGE_SIZE = 12

/** 仅依赖索引所需的字段，不读取每条台词的演出、译文与配图。 */
export function targetOptions(projectNodes: any[], dialogues: any[], characters: any[]) {
  const names = new Map(characters.map(ch => [ch.character_id, ch.name]))
  const records = new Map<number, any>()
  for (const node of projectNodes) {
    if (node.content_id) records.set(node.content_id, node)
  }
  for (const line of dialogues) {
    const id = line.content_id
    if (!id) continue
    records.set(id, {
      scene_title: records.get(id)?.scene_title || line.scene_title,
      order_num: line.order_num, character_id: line.character_id, content_text: line.content_text,
    })
  }
  return Array.from(records, ([value, line]) => ({
    value,
    label: formatChoiceTargetLabel(line, line.character_id ? names.get(line.character_id) : '旁白'),
  }))
}

/** 结果始终是整个场景的下标，不改变列表，编辑时不会因匹配条件变化而丢焦点。 */
export function scriptMatches(rows: any[], characters: any[], query: string) {
  const text = query.trim().toLowerCase()
  if (!text) return []
  if (/^#\d+$/.test(text)) {
    const index = Number(text.slice(1)) - 1
    return index >= 0 && index < rows.length ? [index] : []
  }
  const names = new Map(characters.map(ch => [ch.character_id, ch.name]))
  const found: number[] = []
  const matches = (s?: string) => s?.toLowerCase().includes(text)
  rows.forEach((row, index) => {
    if (matches(row.content_text) || matches(names.get(row.character_id)) ||
        row._choices?.some((opt: any) => matches(opt.choice_text))) found.push(index)
  })
  return found
}
