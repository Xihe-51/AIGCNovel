import { describe, expect, it } from 'vitest'
import request, {
  DEFAULT_REQUEST_TIMEOUT,
  LONG_REQUEST_TIMEOUT,
  TIMEOUT_ERROR_MESSAGE,
  isLongRunningRequest,
  isTimeoutError,
  resolveRequestTimeout
} from '../request'

describe('axios 实例超时', () => {
  it('默认实例带 30 秒超时，不会无限等待', () => {
    expect(request.defaults.timeout).toBe(DEFAULT_REQUEST_TIMEOUT)
    expect(DEFAULT_REQUEST_TIMEOUT).toBe(30 * 1000)
  })
})

describe('isLongRunningRequest', () => {
  it('导出 / 静态包 / 导入 / 发布 / 抠图 / 检索重建 / AI 生成算长耗时', () => {
    expect(isLongRunningRequest('/project/project/12/export?format=docx')).toBe(true)
    expect(isLongRunningRequest('/project/project/12/static_export')).toBe(true)
    expect(isLongRunningRequest('/project/project/import')).toBe(true)
    expect(isLongRunningRequest('/project/publish/12')).toBe(true)
    expect(isLongRunningRequest('/project/avatar/7/cutout')).toBe(true)
    expect(isLongRunningRequest('/ai/rag/rebuild/12')).toBe(true)
    expect(isLongRunningRequest('/ai/generate/text')).toBe(true)
    expect(isLongRunningRequest('/ai/continue_story')).toBe(true)
  })

  it('普通读写接口仍走默认超时', () => {
    expect(isLongRunningRequest('/project/projects')).toBe(false)
    expect(isLongRunningRequest('/project/project/12')).toBe(false)
    expect(isLongRunningRequest('/project/dialogues')).toBe(false)
    expect(isLongRunningRequest('/ai/task/abc')).toBe(false)
    expect(isLongRunningRequest('')).toBe(false)
  })
})

describe('resolveRequestTimeout', () => {
  it('普通 JSON 接口用默认值', () => {
    expect(resolveRequestTimeout({ url: '/project/projects' })).toBe(DEFAULT_REQUEST_TIMEOUT)
  })

  it('长耗时接口与文件上传放宽到 5 分钟', () => {
    expect(resolveRequestTimeout({ url: '/project/project/3/static_export' })).toBe(
      LONG_REQUEST_TIMEOUT
    )
    expect(resolveRequestTimeout({ url: '/project/upload_avatar', data: new FormData() })).toBe(
      LONG_REQUEST_TIMEOUT
    )
  })

  it('调用方显式指定的超时优先，0 表示不限制', () => {
    expect(resolveRequestTimeout({ url: '/project/projects', timeout: 3000 })).toBe(3000)
    expect(resolveRequestTimeout({ url: '/project/projects', timeout: 0 })).toBe(0)
  })

  it('显式写默认值不算自定义，仍按接口特性升级', () => {
    expect(
      resolveRequestTimeout({ url: '/ai/generate/text', timeout: DEFAULT_REQUEST_TIMEOUT })
    ).toBe(LONG_REQUEST_TIMEOUT)
  })
})

describe('isTimeoutError', () => {
  it('识别浏览器与 node 链路的超时错误码', () => {
    expect(isTimeoutError({ code: 'ECONNABORTED' })).toBe(true)
    expect(isTimeoutError({ code: 'ETIMEDOUT' })).toBe(true)
  })

  it('其他错误与空值不算超时', () => {
    expect(isTimeoutError({ code: 'ERR_NETWORK' })).toBe(false)
    expect(isTimeoutError({ response: { status: 401 } })).toBe(false)
    expect(isTimeoutError(null)).toBe(false)
    expect(isTimeoutError(undefined)).toBe(false)
  })

  it('超时文案是中文可读提示，不暴露 axios 英文原文', () => {
    expect(TIMEOUT_ERROR_MESSAGE).toBe('请求超时，请检查网络后重试')
  })
})
