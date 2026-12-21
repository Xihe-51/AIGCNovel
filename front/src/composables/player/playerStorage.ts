import type { Project } from '@/api/project'
import { readCurrentUserId } from './usePlayerOwnership'

type RecordName = 'progress' | 'playthrough' | 'reads' | 'debugSnapshots'
type PlaybackProject = Pick<Project, 'user_id' | 'role' | 'is_public' | 'playback_mode' | 'published_version_id'>

/** 在同一个域名下托管多份离线包时，目录不同的同编号作品互不覆盖。 */
export function offlineScope(projectId: number) {
  const directory = globalThis.location?.pathname.replace(/[^/]*$/, '') || '/'
  return `aigc:static:v2:${encodeURIComponent(directory)}:${projectId}`
}

/**
 * 在打开播放器时固定身份，不跟随别的标签页登录。旧的 gameProgress_<pid>
 * 没有身份或草稿来源，不能安全地推断归属，故不读取、不删除。
 */
export function createPlayerStorage(projectId: () => number, offline = false) {
  const pid = projectId()
  const user = offline ? '' : readCurrentUserId()
  const actor = user ? `user-${user}` : 'guest'
  let mode: 'draft' | 'reader' | undefined = 'reader'
  const active = () => {
    if (projectId() !== pid || !mode) return false
    if (offline) return true
    try {
      return user ? readCurrentUserId() === user : !localStorage.getItem('token')
    } catch {
      return false
    }
  }
  const configure = (info?: PlaybackProject, release = false) => {
    if (offline) return
    if (!info) {
      mode = undefined
      return
    }
    const member = user && (info.role || String(info.user_id) === user)
    const draft = member && !info.published_version_id && (!release || !info.is_public)
    mode = info.playback_mode ?? (draft ? 'draft' : 'reader')
    if (mode === 'draft' && !user) mode = undefined
  }
  const key = (part: RecordName) => {
    if (!active()) throw new Error('播放器身份已变化，请重新打开作品')
    const prefix = offline ? offlineScope(pid) : `aigc:player:v2:${actor}:${mode}:${pid}`
    return `${prefix}:${part}`
  }
  return { configure, active, key }
}

export type PlayerStorage = ReturnType<typeof createPlayerStorage>
