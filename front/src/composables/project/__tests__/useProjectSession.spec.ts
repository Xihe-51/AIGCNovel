import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { AxiosAdapter } from 'axios'
import { ElMessageBox } from 'element-plus'
import { withSetup } from '@/__tests__/helpers'
import request from '@/utils/request'
import { useProjectSession } from '../useProjectSession'

const replace = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ replace }) }))
vi.mock('element-plus', () => ({ ElMessage: { warning: vi.fn() }, ElMessageBox: { close: vi.fn() } }))

const login = (identity: number) =>
  localStorage.setItem('token', 'test.' + btoa(JSON.stringify({ identity })) + '.test')
const adapter: AxiosAdapter = async config => ({ status: 200, statusText: 'OK', headers: {}, config, data: {} })

describe('创作页账号切换', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    login(1)
  })

  it('已排队的项目保存与生成请求不能借用新账号，卸载后新账号可重新进入项目', async () => {
    const { wrapper } = withSetup(useProjectSession)
    const sent = vi.fn(adapter)
    try {
      const pending = request.put('/project/scenes/7/settings', {}, { adapter: sent })
      login(2)
      await expect(pending).rejects.toThrow('登录状态已变化')
      await expect(request.post('/ai/continue_story', {}, { adapter: sent })).rejects.toThrow('登录状态已变化')
      expect(sent).not.toHaveBeenCalled()
      window.dispatchEvent(new StorageEvent('storage', { key: 'token' }))
      window.dispatchEvent(new StorageEvent('storage', { key: null }))
      expect(ElMessageBox.close).toHaveBeenCalledTimes(1)
      expect(replace).toHaveBeenCalledTimes(1)
      expect(replace).toHaveBeenCalledWith('/home')
    } finally { wrapper.unmount() }
    await request.get('/project/project/7', { adapter: sent })
    expect(sent).toHaveBeenCalledTimes(1)
  })

  it('只响应实际换号，登录状态发生变化后忽略迟到数据', async () => {
    const { wrapper } = withSetup(useProjectSession)
    try {
      window.dispatchEvent(new StorageEvent('storage', { key: 'token' }))
      expect(replace).not.toHaveBeenCalled()
      await expect(request.get('/project/7/members', { adapter: async config => {
        login(2)
        return adapter(config)
      } })).rejects.toThrow('登录状态已变化')
    } finally { wrapper.unmount() }
  })
})
