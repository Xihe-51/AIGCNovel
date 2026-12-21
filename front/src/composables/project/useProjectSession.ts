import { onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import request from '@/utils/request'
import { readCurrentUserId } from '@/utils/currentUser'

/** 不让旧项目窗口在换号后拿新账号的身份自动保存。子组件卸载时仍可写原账号的本地草稿。 */
export function useProjectSession() {
  const router = useRouter()
  const actor = readCurrentUserId()
  let changed = false
  const current = () => !changed && !!actor && actor === readCurrentUserId()
  const onStorage = (event: StorageEvent) => {
    if (changed || (event.key !== 'token' && event.key !== null) || current()) return
    changed = true
    ElMessageBox.close()
    ElMessage.warning('登录账号已变化，请重新打开项目')
    void router.replace('/home')
  }
  window.addEventListener('storage', onStorage)
  const before = request.interceptors.request.use(config => {
    if (/^\/(project|ai)\//.test(config.url || '')) config.isSessionCurrent = current
    return config
  })
  const after = request.interceptors.response.use(response => {
    if (response.config.isSessionCurrent === current && !current()) {
      throw new Error('登录状态已变化，请重新打开项目')
    }
    return response
  })
  onUnmounted(() => {
    window.removeEventListener('storage', onStorage)
    request.interceptors.request.eject(before)
    request.interceptors.response.eject(after)
  })
}
