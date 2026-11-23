import { describe, expect, it } from 'vitest'
import { DEFAULT_AFTER_LOGIN_PATH, buildLoginRedirect, resolvePostLoginPath } from '../redirect'

describe('resolvePostLoginPath', () => {
	it('站内路径原样返回', () => {
		expect(resolvePostLoginPath('/project/12')).toBe('/project/12')
		expect(resolvePostLoginPath('/view/8?scene=2#top')).toBe('/view/8?scene=2#top')
	})

	it('空值退回首页', () => {
		expect(resolvePostLoginPath(undefined)).toBe(DEFAULT_AFTER_LOGIN_PATH)
		expect(resolvePostLoginPath(null)).toBe(DEFAULT_AFTER_LOGIN_PATH)
		expect(resolvePostLoginPath('')).toBe(DEFAULT_AFTER_LOGIN_PATH)
		expect(resolvePostLoginPath('   ')).toBe(DEFAULT_AFTER_LOGIN_PATH)
	})

	it('外链与协议相对地址一律拒绝，避免开放跳转', () => {
		expect(resolvePostLoginPath('https://evil.com')).toBe(DEFAULT_AFTER_LOGIN_PATH)
		expect(resolvePostLoginPath('//evil.com')).toBe(DEFAULT_AFTER_LOGIN_PATH)
		expect(resolvePostLoginPath('evil.com')).toBe(DEFAULT_AFTER_LOGIN_PATH)
	})

	it('登录页自身不再回跳，避免原地打转', () => {
		expect(resolvePostLoginPath('/login')).toBe(DEFAULT_AFTER_LOGIN_PATH)
		expect(resolvePostLoginPath('/login?redirect=/home')).toBe(DEFAULT_AFTER_LOGIN_PATH)
	})

	it('兼容 vue-router 的数组查询参数', () => {
		expect(resolvePostLoginPath(['/store', '/home'])).toBe('/store')
		expect(resolvePostLoginPath([])).toBe(DEFAULT_AFTER_LOGIN_PATH)
	})

	it('裁掉首尾空白', () => {
		expect(resolvePostLoginPath('  /home  ')).toBe('/home')
	})

	it('非字符串值退回首页', () => {
		expect(resolvePostLoginPath(42)).toBe(DEFAULT_AFTER_LOGIN_PATH)
		expect(resolvePostLoginPath(true)).toBe(DEFAULT_AFTER_LOGIN_PATH)
	})
})

describe('buildLoginRedirect', () => {
	it('带上原始路径与查询串', () => {
		expect(buildLoginRedirect('/project/12', '?tab=scene')).toBe(
			'/login?redirect=%2Fproject%2F12%3Ftab%3Dscene'
		)
	})

	it('没有查询串时只编码路径', () => {
		expect(buildLoginRedirect('/individual')).toBe('/login?redirect=%2Findividual')
	})

	it('已在登录页时不再叠加参数', () => {
		expect(buildLoginRedirect('/login')).toBe('/login')
		expect(buildLoginRedirect('/login', '?redirect=%2Fhome')).toBe('/login')
	})

	it('空路径退回登录页', () => {
		expect(buildLoginRedirect('')).toBe('/login')
	})
})
