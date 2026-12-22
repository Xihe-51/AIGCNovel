import type { AssetItem } from '@/api/asset'
import { BASE_URL } from '@/utils/request'

export function assetUrl(url: string) {
  if (!url || /^(?:https?:|data:|blob:|\/\/)/i.test(url)) return url
  return BASE_URL.replace(/\/$/, '') + '/' + url.replace(/^\.?\//, '')
}

export function assetName(url: string) {
  const filename = url.split(/[?#]/, 1)[0].split('/').pop() || url
  try {
    return decodeURIComponent(filename)
  } catch {
    return filename
  }
}

export function assetSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`
}

export function assetMedia(item: AssetItem) {
  if (item.asset_kind) return item.asset_kind
  if (/\.(png|jpe?g|webp|gif|bmp|avif)([?#]|$)/i.test(item.url)) return 'image'
  if (/\.(mp3|wav|ogg|flac|m4a|aac|opus)([?#]|$)/i.test(item.url)) return 'audio'
  if (['avatar', 'background', 'cg', 'choice', 'cover'].includes(item.kind)) return 'image'
  if (['voice', 'music'].includes(item.kind)) return 'audio'
  return null
}

export const assetKey = (item: AssetItem) => item.key || item.url.split(/[?#]/, 1)[0]

export function repairSources(projectId: number, target: AssetItem, items: AssetItem[]) {
  const media = assetMedia(target)
  if (media !== 'image' && media !== 'audio') return []
  const files = new Map<string, AssetItem>()
  for (const row of items) {
    const key = assetKey(row)
    if (row.status !== 'ok' || row.kind === 'market' || assetMedia(row) !== media
        || !key.startsWith(`/static/project/${projectId}/`) || key === assetKey(target) || files.has(key)) continue
    files.set(key, row)
  }
  return [...files.values()].sort((a, b) => (b.usage_count || 0) - (a.usage_count || 0))
}
