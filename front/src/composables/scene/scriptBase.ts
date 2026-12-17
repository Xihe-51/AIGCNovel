/**
 * 编辑基线只跟随成功的服务器读写。撤销 / 重做会替换行对象，不能把基线存到行上。
 * 台词、选项、数值也能分别保存，回写其中一项时不可把其余草稿一并当作已保存。
 */
type BaseEntry = { line: Record<string, any>; choices?: any[]; effects?: any[] }
export type ScriptBase = Record<number, BaseEntry>

const copy = <T>(value: T): T => JSON.parse(JSON.stringify(value))
const fields = ['content_type', 'content_text', 'character_id', 'avatar_id',
  'voice_url', 'emotion', 'branch_condition', 'order_num']

export function lineBase(line: any) {
  return copy(Object.fromEntries(fields.map(key => [key, line[key]])))
}

export function createScriptBase() {
  let data: ScriptBase = {}
  const setLine = (line: any) => {
    const id = line.content_id
    data[id] = { effects: [], ...data[id], line: lineBase(line) }
  }
  const setChoices = (id: number, choices: any[]) => {
    if (!data[id]) return
    data[id].choices = copy(choices.map(({ path_id, target_content_id, choice_text, image_url, conditions }) =>
      ({ path_id, target_content_id, choice_text, image_url, conditions })))
  }
  const setEffects = (id: number, effects: any[]) => {
    if (data[id]) data[id].effects = effects.map(({ variable_id, delta }) => ({ variable_id, delta }))
  }
  const reset = (rows: any[], groups: Map<number, any[]> | null, effects: Record<string, any[]>) => {
    data = {}
    for (const row of rows) {
      const id = row.content_id
      setLine(row)
      if (groups && (row.content_type === '选择' || groups.has(id))) setChoices(id, groups.get(id) || [])
      if (effects[id]) setEffects(id, effects[id])
    }
  }
  const saved = (rows: any[], pendingEdits: boolean) => {
    const keep = new Set<number>()
    for (const row of rows) {
      const id = row.content_id
      keep.add(id)
      // 保存期间还有输入时，界面暂未采纳的远端改动必须在下次提交时再次比较。
      if (!row._merged || !pendingEdits) setLine(row)
      if (row.choices) setChoices(id, row.choices)
      if (row.effects) setEffects(id, row.effects)
    }
    for (const id of Object.keys(data).map(Number)) if (!keep.has(id)) delete data[id]
  }
  return {
    reset, saved, setLine, setChoices, setEffects,
    get: () => data,
    restore: (base?: ScriptBase) => {
      // 升级前的草稿没有基线，沿用本次读取的版本。
      if (base && typeof base === 'object' && !Array.isArray(base)) data = base
    },
  }
}
