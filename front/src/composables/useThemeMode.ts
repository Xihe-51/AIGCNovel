import { computed, readonly, ref } from 'vue'

/**
 * 全站日间 / 夜间主题。
 *
 * 夜间在 <html> 上同时打两个标记：
 * - class="dark"        → Element Plus 官方暗色变量生效
 * - data-mk-theme="night" → 本项目自己的星空夜变量生效
 *
 * 选择结果写入 localStorage，刷新后保持；默认日间（和紙）。
 */
export type MkThemeMode = 'light' | 'night'

const STORAGE_KEY = 'mk-theme'

const mode = ref<MkThemeMode>('light')
/** 每次切换 +1，供 ECharts 这类需要重建才能换色的地方监听 */
const version = ref(0)
let initialized = false

const applyToDom = (next: MkThemeMode) => {
	if (typeof document === 'undefined') return
	const el = document.documentElement
	el.classList.toggle('dark', next === 'night')
	el.dataset.mkTheme = next
}

const readStored = (): MkThemeMode => {
	try {
		return localStorage.getItem(STORAGE_KEY) === 'night' ? 'night' : 'light'
	} catch {
		return 'light'
	}
}

/** 在 app.mount() 之前调用，避免首屏闪烁 */
export const initThemeMode = (): MkThemeMode => {
	if (initialized) return mode.value
	initialized = true
	const next = readStored()
	mode.value = next
	applyToDom(next)
	return next
}

export const useThemeMode = () => {
	initThemeMode()

	const setMode = (next: MkThemeMode) => {
		if (next === mode.value) return
		mode.value = next
		version.value += 1
		applyToDom(next)
		try {
			localStorage.setItem(STORAGE_KEY, next)
		} catch {
			// 无痕模式等场景下写入失败不影响本次会话
		}
	}

	const toggle = () => setMode(mode.value === 'night' ? 'light' : 'night')

	return {
		mode: readonly(mode),
		version: readonly(version),
		isNight: computed(() => mode.value === 'night'),
		setMode,
		toggle
	}
}
