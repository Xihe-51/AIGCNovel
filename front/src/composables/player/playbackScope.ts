import request from '@/utils/request'

/** 资源读取、已读与解锁都使用同一版本，避免作者中途发布导致进度落错版本。 */
export function installPlaybackScope(projectId: number, preview: boolean) {
  let version: number | undefined
  const read = request.interceptors.request.use(config => {
    if (!config.url?.startsWith('/project/')) return config
    const progress = /^\/project\/(achievements|music_gallery|meta|reads)\//.test(config.url)
      || /^\/project\/endings\/\d+\/\d+\/unlock$/.test(config.url)
    if (config.method !== 'get' && !progress) return config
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
