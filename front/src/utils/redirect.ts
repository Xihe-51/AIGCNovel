export const DEFAULT_AFTER_LOGIN_PATH = '/home'

const LOGIN_PATH_PREFIX = '/login'

/** 判断是否为站内路径：必须以单个 `/` 开头，排除 `//evil.com` 这类开放跳转。 */
const isInternalPath = (value: string): boolean =>
	value.startsWith('/') && !value.startsWith('//')

/** 登录页自身不参与回跳，否则会登录后原地打转。 */
const isLoginPath = (value: string): boolean =>
	value === LOGIN_PATH_PREFIX ||
	value.startsWith(`${LOGIN_PATH_PREFIX}?`) ||
	value.startsWith(`${LOGIN_PATH_PREFIX}/`)

/**
 * 从 `?redirect=` 解析登录后的落地路径。
 * 非法值（空、外链、登录页自身）一律回落到首页，避免开放跳转与死循环。
 */
export function resolvePostLoginPath(raw: unknown): string {
	const value = Array.isArray(raw) ? raw[0] : raw
	if (typeof value !== 'string') return DEFAULT_AFTER_LOGIN_PATH
	const target = value.trim()
	if (!target || !isInternalPath(target) || isLoginPath(target)) {
		return DEFAULT_AFTER_LOGIN_PATH
	}
	return target
}

/**
 * 生成带 `redirect` 的登录页地址，供 401 拦截跳转使用；
 * 已处于登录页时不再叠加参数。
 */
export function buildLoginRedirect(pathname: string, search = ''): string {
	if (!pathname || isLoginPath(pathname)) return LOGIN_PATH_PREFIX
	return `${LOGIN_PATH_PREFIX}?redirect=${encodeURIComponent(`${pathname}${search}`)}`
}
