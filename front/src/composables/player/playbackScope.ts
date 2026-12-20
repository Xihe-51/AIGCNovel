import request from '@/utils/request'

/** 资源读取、已读与解锁都使用同一版本，避免作者中途发布导致进度落错版本。 */
export function installPlaybackScope(projectId: number, preview: boolean) {
  let version: number | undefined
  let mode: 'draft' | 'reader' | undefined
  const initialToken = localStorage.getItem('token')
  const isCurrent = () => localStorage.getItem('token') === initialToken
  const onStorage = (event: StorageEvent) => {
    if ((event.key === 'token' || event.key === null) && !isCurrent()) window.location.reload()
  }
  window.addEventListener('storage', onStorage)
  const read = request.interceptors.request.use(config => {
    if (!config.url?.startsWith('/project/')) return config
    // 与附加 Authorization 的拦截器在同一次回调中检查，避免异步保存使用新账号。
    config.isPlaybackSessionCurrent = isCurrent
    const progress = /^\/project\/(achievements|music_gallery|meta|reads|saves)\//.test(config.url)
      || /^\/project\/endings\/\d+\/\d+\/unlock$/.test(config.url)
    if (config.method !== 'get' && !progress) return config
    config.params = {
      ...config.params,
      play_project: projectId,
      ...(mode ? { play_mode: mode } : {}),
      ...(preview ? { release: 1 } : {}),
      ...(version ? { play_version: version } : {}),
    }
    return config
  })
  const pin = request.interceptors.response.use(response => {
    if (response.config.isPlaybackSessionCurrent && !isCurrent()) {
      return Promise.reject(new Error('登录状态已变化，请重新打开作品'))
    }
    if (response.config.url === `/project/project/${projectId}` && !version) {
      version = response.data?.data?.published_version_id
      mode = response.data?.data?.playback_mode
    }
    return response
  })
  return () => {
    window.removeEventListener('storage', onStorage)
    request.interceptors.request.eject(read)
    request.interceptors.response.eject(pin)
  }
}
