import { jwtDecode } from 'jwt-decode'

const TOKEN_KEY = 'token'

/** 从登录令牌解出用户身份，缺失或损坏一律按未登录处理 */
export function readCurrentUserId(): string {
  try {
    const token = globalThis.localStorage?.getItem(TOKEN_KEY)
    if (!token) return ''
    const decoded = jwtDecode<{ identity?: string | number }>(token)
    return decoded?.identity ? String(decoded.identity) : ''
  } catch (e) {
    return ''
  }
}
