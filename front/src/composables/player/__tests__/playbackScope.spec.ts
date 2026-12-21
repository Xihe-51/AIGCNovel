import { describe, it, expect } from 'vitest'
import type { AxiosAdapter } from 'axios'
import request from '@/utils/request'
import { installPlaybackScope } from '../playbackScope'

const mockResponse = (version?: number): AxiosAdapter => async config => ({
  status: 200,
  statusText: 'OK',
  headers: {},
  config,
  data: { data: { published_version_id: version } },
})

describe('播放器版本选择', () => {
  it('跨标签切换账号后，旧页面不能用新令牌保存进度', async () => {
    localStorage.setItem('token', 'test.' + btoa('{"identity":1}') + '.test')
    const stop = installPlaybackScope(3, false)
    try {
      localStorage.setItem('token', 'test.' + btoa('{"identity":2}') + '.test')
      await expect(request.put('/project/saves/3/0', {}, { adapter: mockResponse() }))
        .rejects.toThrow('登录状态已变化')
      await expect(request.post('/project/reads/3', {}, { adapter: mockResponse() }))
        .rejects.toThrow('登录状态已变化')
    } finally {
      stop()
      localStorage.removeItem('token')
    }
  })

  it('已读和结局解锁绑定起播版本，编辑结局不附带播放参数', async () => {
    localStorage.setItem('token', 'test.' + btoa('{"identity":1}') + '.test')
    const stop = installPlaybackScope(3, true)
    try {
      await request.get('/project/project/3', { adapter: mockResponse(8) })
      for (const path of ['/project/saves/3/0', '/project/reads/3', '/project/endings/3/7/unlock', '/project/music_gallery/3/unlock']) {
        const write = await request.post(path, {}, { adapter: mockResponse() })
        expect(write.config.params).toEqual({ play_project: 3, play_version: 8, release: 1 })
      }
      const draft = await request.post('/project/endings/3', {}, { adapter: mockResponse() })
      expect(draft.config.params).toBeUndefined()
    } finally {
      stop()
      localStorage.removeItem('token')
    }
  })

  it('正式链接先查版本，后续请求固定同一版，退出后不影响编辑器', async () => {
    const stop = installPlaybackScope(3, true)
    try {
      const first = await request.get('/project/project/3', { adapter: mockResponse(8) })
      expect(first.config.params).toEqual({ play_project: 3, release: 1 })
      await request.get('/project/project/3', { adapter: mockResponse(9) })
      const scenes = await request.get('/project/scenes/3', {
        params: { language: 'en' }, adapter: mockResponse(),
      })
      expect(scenes.config.params).toEqual({ language: 'en', play_version: 8, play_project: 3, release: 1 })
      const other = await request.get('/user/profile', { adapter: mockResponse() })
      expect(other.config.params).toBeUndefined()
    } finally {
      stop()
    }
    const editor = await request.get('/project/scenes/3', { adapter: mockResponse() })
    expect(editor.config.params).toBeUndefined()
  })

  it('普通链接保留成员草稿预览，游客由服务端指定已发布版本', async () => {
    const stop = installPlaybackScope(5, false)
    try {
      await request.get('/project/project/5', { adapter: mockResponse() })
      const draft = await request.get('/project/dialogues/6', { adapter: mockResponse() })
      expect(draft.config.params).toEqual({ play_project: 5 })
      await request.get('/project/project/5', { adapter: mockResponse(12) })
      const published = await request.get('/project/dialogues/6', { adapter: mockResponse() })
      expect(published.config.params).toEqual({ play_project: 5, play_version: 12 })
    } finally {
      stop()
    }
  })
})
