import request from '@/utils/request'

/** 仅在播放器存在期间给读取请求标明作品与版本，避免翻到一半混入新发布的内容。 */
export function installPlaybackScope(projectId: number, preview: boolean) {
  let version: number | undefined
  const read = request.interceptors.request.use(config => {
    if (!config.url?.startsWith('/project/')) return config
    if (config.method !== 'get' && !/^\/project\/(achievements|music_gallery|meta)\//.test(config.url)) return config
    config.params = {
      ...config.params,
      play_project: projectId,
      ...(preview ? { release: 1 } : {}),
      ...(version ? { play_version: version } : {}),
    }
    return config
  })
  const pin = request.interceptors.response.use(response => {
    if (response.config.url === `/project/project/${projectId}` && !version) {
      version = response.data?.data?.published_version_id
    }
    return response
  })
  return () => {
    request.interceptors.request.eject(read)
    request.interceptors.response.eject(pin)
  }
}
