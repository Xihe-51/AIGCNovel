/**
 * 存档只携带回想实际使用的数据。保持 historyDialogues 的顺序和条数，
 * 同一选择的多次经过必须分别记录，不能用已读集合推断路径。
 */
type HistoryRow = Record<string, any>

// 服务端对整个状态限制 512 KiB，给变量、结局、缩略图等留出空间。
const HISTORY_BUDGET = 384 * 1024
const RECENT_LINES = 60

function historyText(row: HistoryRow): HistoryRow {
  const item: HistoryRow = {}
  for (const key of ['content_id', 'character_id', 'content_text', 'scene_id', 'scene_title', 'chosen', 'chosen_path_id']) {
    if (row[key] != null) item[key] = row[key]
  }
  if (row.translations && Object.keys(row.translations).length) item.translations = row.translations
  return item
}

export function packHistory(history: HistoryRow[]): HistoryRow[] {
  const rows = history.map(historyText)
  if (rows.length <= RECENT_LINES || new TextEncoder().encode(JSON.stringify(rows)).length <= HISTORY_BUDGET) {
    return rows
  }

  // 超长路线只折叠较早的普通台词。保留最近的正文、每次具体选择及无编号的旧档。
  return rows.map((row, index) => {
    if (index >= rows.length - RECENT_LINES || !row.content_id || row.chosen) return row
    return { history_ref: row.content_id }
  })
}

export function unpackHistory(
  saved: unknown,
  scenes: any[],
  dialogues: Record<string | number, any[]>,
  unavailable: string,
): HistoryRow[] {
  if (!Array.isArray(saved)) return []
  const rows = saved.filter(row => row && typeof row === 'object' && !Array.isArray(row))
  if (!rows.some(row => row.history_ref != null)) return rows

  const lookup = new Map<number, HistoryRow>()
  for (const scene of scenes) {
    for (const line of dialogues[scene.scene_id] || []) {
      lookup.set(Number(line.content_id), { ...historyText(line), scene_id: scene.scene_id, scene_title: scene.title })
    }
  }
  return rows.map(row => {
    if (row.history_ref == null) return row
    const line = lookup.get(Number(row.history_ref))
    return line ? { ...line } : { content_id: row.history_ref, content_text: unavailable }
  })
}
