import request from '@/utils/request'

/** 素材体检：一条素材记录 */
export interface AssetItem {
  kind: string
  kind_label: string
  where: string
  url: string
  status: 'ok' | 'missing' | 'external'
  asset_kind?: 'image' | 'audio' | 'video' | null
  key?: string
  reason?: string
  size?: number
  usage_count?: number
  can_change?: boolean
  scene_id?: number
  character_id?: number
  avatar_id?: number
  content_id?: number
  cg_id?: number
  directive_id?: number
  path_id?: number
  layer_id?: number
}

/** 素材体检：项目引用的市场素材 */
export interface MarketReferenceItem {
  reference_id: number
  resource_id: number
  title: string
  resource_type: string
  file_url: string
  status: 'ok' | 'missing' | 'external'
  reference_count: number
}

export interface AssetCheckResult {
  project_id: number
  title: string
  total: number
  ok_count: number
  external_count: number
  missing_count: number
  healthy: boolean
  missing: AssetItem[]
  items: AssetItem[]
  unreferenced_count?: number
  market_references: MarketReferenceItem[]
  market_missing: MarketReferenceItem[]
}

/**
 * 素材体检：扫描项目内全部素材字段，报告磁盘上缺失的文件与市场素材引用数
 */
export const checkProjectAssets = async (projectId: number): Promise<AssetCheckResult> => {
  const response = await request.get(`/project/assets/check/${projectId}`)
  return response.data.data
}

export interface DuplicateAsset {
  url: string
  key: string
  where: string
  usage_count: number
  can_change?: boolean
}

export interface DuplicateReport {
  total_files: number
  skipped_files: number
  duplicate_count: number
  duplicate_bytes: number
  groups: Array<{ asset_kind: 'image' | 'audio'; size: number; files: DuplicateAsset[] }>
}

export const checkDuplicateAssets = async (projectId: number): Promise<DuplicateReport> => {
  const response = await request.get(`/project/assets/duplicates/${projectId}`, { timeout: 60000 })
  return response.data.data
}

export const relinkProjectAsset = async (
  projectId: number,
  target: Pick<AssetItem, 'url' | 'usage_count'>,
  sourceUrl: string,
  mode: 'missing' | 'duplicate'
): Promise<{ url: string; updated_count: number }> => {
  const response = await request.post(`/project/assets/relink/${projectId}`, {
    mode,
    target_url: target.url,
    source_url: sourceUrl,
    usage_count: target.usage_count,
  }, { timeout: 60000 })
  return response.data.data
}

/** 补传缺失文件，或用新文件替换当前草稿的引用。 */
export const replaceProjectAsset = async (
  projectId: number,
  url: string,
  file: File,
  usageCount?: number
): Promise<{ url: string }> => {
  const formData = new FormData()
  formData.append('url', url)
  formData.append('file', file)
  if (usageCount != null) formData.append('usage_count', String(usageCount))
  const response = await request.post(`/project/assets/replace/${projectId}`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return response.data.data
}

export interface AiAssetItem {
  generation_id: number
  url: string
  prompt: string
  status: 'ok' | 'missing' | 'external'
  created_at: string | null
}

/** 当前用户的 AI 生成历史（image / music / voice） */
export const listAiAssetHistory = async (
  projectId: number,
  kind: 'image' | 'music' | 'voice'
): Promise<AiAssetItem[]> => {
  const response = await request.get(`/project/assets/ai_history/${projectId}`, {
    params: { kind },
  })
  return response.data.data.items || []
}

/** 把 AI 历史文件复制到项目素材位置 */
export const importAiAsset = async (
  projectId: number,
  targetUrl: string,
  sourceUrl: string,
  usageCount?: number
): Promise<{ url: string; source_url: string }> => {
  const response = await request.post(`/project/assets/ai_import/${projectId}`, {
    target_url: targetUrl,
    source_url: sourceUrl,
    usage_count: usageCount,
  })
  return response.data.data
}

/** 市场素材一键入库到项目素材目录 */
export const importMarketAsset = async (
  projectId: number,
  resourceId: number
): Promise<{ url: string; title: string; sub_folder: string }> => {
  const response = await request.post(`/project/assets/market_import/${projectId}`, {
    resource_id: resourceId,
  })
  return response.data.data
}
