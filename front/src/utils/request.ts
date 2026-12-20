import axios from "axios"
import { jwtDecode } from "jwt-decode";
import { buildLoginRedirect } from "./redirect"

declare module 'axios' {
  interface InternalAxiosRequestConfig {
    isPlaybackSessionCurrent?: () => boolean
  }
}

// 接口地址由构建时环境变量 VITE_API_BASE_URL 决定（见 front/.env.development / .env.production）。
// 未配置时回落到本机后端，保证开发环境开箱可用；显式配置为空串表示与页面同源（由反向代理转发）。
const ENV_BASE_URL = import.meta.env.VITE_API_BASE_URL
let BASE_URL = ENV_BASE_URL === undefined ? "http://127.0.0.1:8088" : ENV_BASE_URL;
export { BASE_URL }

/** 普通接口超时：30 秒内没响应就判定失败，避免后端卡住时界面一直转圈 */
export const DEFAULT_REQUEST_TIMEOUT = 30 * 1000

/** 长耗时请求超时：文件上传、导出打包、静态发布、AI 同步生成等 */
export const LONG_REQUEST_TIMEOUT = 5 * 60 * 1000

/**
 * 已知的长耗时接口。
 * AI 生成在异步模式下只返回 task_id（后续靠轮询），但同步模式（ASYNC_ENABLED=false）
 * 会一直等到生成结束才响应，所以同样要放宽，否则会被默认超时误杀。
 */
const LONG_RUNNING_PATTERNS = [
  /\/ai\/generate\//,
  /\/ai\/continue_story/,
  /\/ai\/rag\/rebuild\//,
  /\/project\/project\/\d+\/(?:static_)?export/,
  /\/project\/project\/import/,
  /\/project\/publish\/\d+/,
  /\/project\/avatar\/\d+\/cutout/
]

/** 是否属于已知的长耗时接口 */
export const isLongRunningRequest = (url: string): boolean =>
  LONG_RUNNING_PATTERNS.some(pattern => pattern.test(url))

/**
 * 解析单个请求的超时时间。
 * 调用方显式指定（含 0 = 不限制）时以调用方为准；上传文件或长耗时接口放宽到 5 分钟；其余用默认值。
 */
export const resolveRequestTimeout = (config: {
  url?: string
  data?: unknown
  timeout?: number
}): number => {
  const { url = '', data, timeout } = config
  if (timeout !== undefined && timeout !== DEFAULT_REQUEST_TIMEOUT) return timeout
  if (data instanceof FormData || isLongRunningRequest(url)) return LONG_REQUEST_TIMEOUT
  return DEFAULT_REQUEST_TIMEOUT
}

/** 是否为超时错误：浏览器 XHR 适配器报 ECONNABORTED，部分链路报 ETIMEDOUT */
export const isTimeoutError = (error: any): boolean =>
  error?.code === 'ECONNABORTED' || error?.code === 'ETIMEDOUT'

/** 统一超时文案，避免把 axios 的英文原文直接抛给用户 */
export const TIMEOUT_ERROR_MESSAGE = '请求超时，请检查网络后重试'

const request = axios.create({
  baseURL: BASE_URL,
  timeout: DEFAULT_REQUEST_TIMEOUT
})

/**
 * 静态网页发布包：媒体资源已随包导出为相对路径，接口由本地适配层接管。
 * 必须在播放器组件挂载前调用。
 */
let staticMode = false
export const enableStaticMode = () => {
  staticMode = true
  BASE_URL = ''
  request.defaults.baseURL = ''
}

/** 是否具备云端写入能力：静态包恒可写，普通站点必须有登录令牌 */
export const canUseCloudWrites = () => staticMode || !!localStorage.getItem('token')

/** 登录相关接口：未登录时也必须能发出（否则无法换取 token） */
const isAuthApi = (url: string) => url.includes('/user/login') || url.includes('/user/register') ||
  url.includes('/user/forgot_password') || url.includes('/user/reset_password')

/** 写请求（GET/HEAD 之外）：免登录试玩只允许只读，写请求一律不发 */
const isWriteMethod = (method?: string) => {
  const value = String(method || 'get').toLowerCase()
  return value !== 'get' && value !== 'head'
}

// 请求拦截器 - 添加认证信息和用户ID
request.interceptors.request.use(
  config => {
    config.timeout = resolveRequestTimeout(config)
    if (config.isPlaybackSessionCurrent && !config.isPlaybackSessionCurrent()) {
      return Promise.reject(new Error('登录状态已变化，请重新打开作品'))
    }
    const token = staticMode ? null : localStorage.getItem('token');
    if (token) {
      config.headers['Authorization'] = `Bearer ${token}`;

      // 解码 token 获取 user_id
      try {
        const decodedToken = jwtDecode<{ identity?: string }>(token);
        const userId = decodedToken.identity;
        if (userId) {
          config.headers['X-User-Id'] = userId; // 添加用户ID到请求头
        }
      } catch (error) {
        console.error("Token 解码错误:", error);
      }
    } else if (!staticMode && isWriteMethod(config.method) && !isAuthApi(config.url || '')) {
      // 免登录试玩：匿名访客只有只读权限。存档 / 已读 / 成就 / 埋点等写请求
      // 在本地直接拒绝，避免每次翻页都打一次注定 401 的请求。
      // 静态发布包由 staticAdapter 接管（存档写 localStorage），不受此限。
      return Promise.reject(new Error('GUEST_READ_ONLY'))
    }

    return config;
  },
  error => {
    return Promise.reject(error);
  }
);

export default request

// 响应拦截器：token 过期/失效时清理并回登录页，避免页面静默空白
request.interceptors.response.use(
  response => response,
  error => {
    const status = error?.response?.status
    const url: string = error?.config?.url || ''
    // 超时错误没有 response，axios 的英文原文会被 extractErrorMessage 当作兜底文案，
    // 这里换成用户能看懂的中文提示。
    if (isTimeoutError(error)) {
      error.message = TIMEOUT_ERROR_MESSAGE
    }
    // 只有「带着 token 却被拒」才是登录态失效，需要清 token 回登录页；
    // 匿名访客（免登录试玩）本来就没 token，401 直接交给调用方降级处理。
    const token = localStorage.getItem('token')
    const wasCurrent = token && error?.config?.headers?.Authorization === `Bearer ${token}`
    if (status === 401 && !isAuthApi(url) && wasCurrent) {
      localStorage.removeItem('token')
      if (!window.location.pathname.startsWith('/login')) {
        // 带上当前地址，登录后回到用户原本要去的页面
        window.location.href = buildLoginRedirect(
          window.location.pathname,
          window.location.search
        )
      }
    }
    return Promise.reject(error)
  }
);
