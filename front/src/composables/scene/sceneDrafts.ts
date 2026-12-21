import { readCurrentUserId } from '@/utils/currentUser'
import { ElMessage } from 'element-plus'

type Id = string | number
interface Scope { sceneId: () => Id; projectId: () => Id }
interface RecordRef { key: string; raw: string }
const projectPrefix = (user: string, id: Id) => `aigc:scene-draft:${user}:${id}:`

/** 只枚举一次键名，不为每个场景读取、解析整份剧本。 */
export function scenesWithDrafts(projectId: Id): Set<string> {
  const ids = new Set<string>()
  const owner = readCurrentUserId()
  if (!owner || !projectId) return ids
  const prefix = projectPrefix(owner, projectId)
  try {
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith(prefix)) ids.add(key.slice(prefix.length).split(':')[0])
    }
  } catch { /* 浏览器禁止本地存储时，仍可检查已保存的内容。 */ }
  return ids
}

/**
 * 每个编辑窗口写到独立条目。账号在创建编辑器时固定，切换账号后不把旧编辑器内容
 * 写到新账号。只消费本窗口实际写过或作者确认恢复的那一份，清理前复核原文。
 */
export function createSceneDrafts(ctx: Scope, kind: 'script' | 'settings') {
  const owner = readCurrentUserId()
  let active: RecordRef | null = null
  let warned = false
  const prefix = () => owner && ctx.projectId() && ctx.sceneId()
    ? `${projectPrefix(owner, ctx.projectId())}${ctx.sceneId()}:${kind}:` : ''
  const matches = (doc: RecordRef) => {
    try {
      const path = prefix()
      return !!path && doc.key.startsWith(path) && localStorage.getItem(doc.key) === doc.raw
    } catch { return false }
  }

  function latest() {
    active = null
    try {
      const path = prefix()
      if (!path || owner !== readCurrentUserId()) return null
      let result: (RecordRef & { data: any }) | null = null
      for (const key of Object.keys(localStorage)) {
        if (!key.startsWith(path)) continue
        const raw = localStorage.getItem(key)
        if (!raw) continue
        try {
          const data = JSON.parse(raw)
          if (Number.isFinite(data?.at) && (!result || result.data.at < data.at)) result = { key, raw, data }
        } catch { /* 一份损坏的草稿不影响其余窗口。 */ }
      }
      return result
    } catch { return null }
  }

  function save(data: object) {
    const path = prefix()
    if (!path) return false
    try {
      const key = active && matches(active) ? active.key
        : path + (globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`)
      const raw = JSON.stringify({ ...data, at: Date.now() })
      localStorage.setItem(key, raw)
      warned = false
      active = { key, raw }
      return true
    } catch {
      if (!warned) ElMessage.warning('无法在本机备份草稿，请在离开前确认已保存到服务器')
      warned = true
      return false
    }
  }

  function adopt(doc: RecordRef) {
    if (owner !== readCurrentUserId() || !matches(doc)) return false
    active = { key: doc.key, raw: doc.raw }
    return true
  }

  function clear(doc = active) {
    if (doc && matches(doc)) {
      try { localStorage.removeItem(doc.key) } catch { /* 保留本地备份 */ }
    }
    if (doc === active) active = null
  }

  return { latest, save, adopt, clear }
}
