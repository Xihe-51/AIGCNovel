// 一次性工具：把 src 下 CSS/SCSS/Vue<style> 里的颜色字面量换成 CSS 变量，
// 并把夜间色值写进 src/assets/theme.generated.css（只含 html.dark 块，
// 日间完全靠 var() 的 fallback，保证浅色外观零变化）。
//
// 排除：播放器（自带 UI 皮肤体系）、登录页（保持原设计）、base.css / main.css / theme.css / homeVars.scss（手工维护）
import { readFileSync, writeFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, extname } from 'node:path'

const ROOT = new URL('../src/', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')
const OUT_FILE = join(ROOT, 'assets', 'theme.generated.css')

const SKIP = [
	'views/player/',
	'components/player/',
	'src/player/',
	'static/',
	'views/loginView.scss',
	'views/LoginView.vue',
	'views/ExportProject.vue',
	'assets/base.css',
	'assets/main.css',
	'assets/theme.css',
	'assets/theme.generated.css',
	'views/home/homeVars.scss'
]

/** 高频调色板：字面量 → theme.css 里的变量名 */
const PALETTE = {
	'#f7f2e7': 'paper',
	'#fffdf8': 'shell',
	'#f8f3e9': 'shell-2',
	'#f1e9d8': 'card',
	'#e9dfcb': 'card-2',
	'#2c3542': 'ink',
	'#5d6a7b': 'ink-2',
	'#94a0ae': 'ink-3',
	'#a9b4c0': 'ink-4',
	'#c3ccd6': 'ink-5',
	'#c9553f': 'accent',
	'#b3462f': 'accent-2',
	'#d97a66': 'accent-3',
	'#e5a193': 'accent-4',
	'#efc4bb': 'accent-5',
	'#f4d6d0': 'accent-6',
	'#fbeeeb': 'accent-7',
	'#f6e3de': 'accent-soft',
	'#f2d3d0': 'accent-soft-2',
	'#6f9577': 'sage',
	'#e7efe4': 'sage-soft',
	'#cfe3d4': 'sage-soft-2',
	'#b8823a': 'gold',
	'#b88230': 'gold-2',
	'#d9584f': 'danger',
	'#eecdd2': 'sakura',
	'#2f3f57': 'indigo',
	'#3f5a7a': 'indigo-2',
	'#9fb3d1': 'sky',
	'#eef3f8': 'sky-soft',
	'#d8d2c4': 'border',
	'#e6e2d8': 'border-2',
	'#eeeae2': 'border-3',
	'#f5f2ea': 'border-4',
	'#f9efdc': 'warn-soft'
}

/** 调色板夜间色值（与 assets/theme.css 的 html.dark 保持一致） */
const NIGHT_PALETTE = {
	paper: '#0a1020',
	shell: '#111a2e',
	'shell-2': '#0e1628',
	card: '#152036',
	'card-2': '#1b2942',
	ink: '#e8eefc',
	'ink-2': '#a9b8d6',
	'ink-3': '#7d8dab',
	'ink-4': '#65748f',
	'ink-5': '#55637d',
	accent: '#e8705a',
	'accent-2': '#cf5a44',
	'accent-3': '#f08d78',
	'accent-4': '#6b332d',
	'accent-5': '#43231f',
	'accent-6': '#2c1a1e',
	'accent-7': '#1f1620',
	'accent-soft': '#261a21',
	'accent-soft-2': '#2d1c22',
	sage: '#7fb08a',
	'sage-soft': '#18272a',
	'sage-soft-2': '#1f332f',
	gold: '#e0b565',
	'gold-2': '#d4a654',
	danger: '#ef6f66',
	sakura: '#b98fa6',
	indigo: '#c3d2f2',
	'indigo-2': '#9db6e0',
	sky: '#8fb0e0',
	'sky-soft': '#17233a',
	border: '#24324d',
	'border-2': '#1e2a42',
	'border-3': '#1a2439',
	'border-4': '#162033',
	'warn-soft': '#2b2416'
}

/** rgba(R,G,B,a) 三元组 → 调色板变量名 */
const PALETTE_RGB = {
	'44,53,66': 'ink',
	'201,85,63': 'accent',
	'255,253,248': 'shell',
	'217,88,79': 'danger',
	'111,149,119': 'sage',
	'74,122,168': 'indigo-2',
	'238,205,210': 'sakura',
	'159,179,209': 'sky'
}

/** SCSS token → 颜色信息（用于 rgba($w-xxx, a) 与 darken($w-xxx, n%)） */
const TOKEN = {
	accent: { rgb: [201, 85, 63], night: NIGHT_PALETTE.accent },
	ink: { rgb: [44, 53, 66], night: NIGHT_PALETTE.ink },
	sage: { rgb: [111, 149, 119], night: NIGHT_PALETTE.sage },
	gold: { rgb: [184, 130, 58], night: NIGHT_PALETTE.gold },
	indigo: { rgb: [47, 63, 87], night: NIGHT_PALETTE.indigo },
	danger: { rgb: [217, 88, 79], night: NIGHT_PALETTE.danger },
	sakura: { rgb: [238, 205, 210], night: NIGHT_PALETTE.sakura },
	sky: { rgb: [159, 179, 209], night: NIGHT_PALETTE.sky },
	shell: { rgb: [255, 253, 248], night: NIGHT_PALETTE.shell }
}

/** darken($w-xxx, n%) 需要的日间字面量 */
const TOKEN_HEX = { sage: '#6f9577', 'card-2': '#e9dfcb' }

const WHITE = new Set(['#fff', '#ffffff'])
const BLACK = new Set(['#000', '#000000'])
const SURFACE_PROP = /^(background|background-color|background-image|border|border-color|border-top|border-right|border-bottom|border-left|border-top-color|border-right-color|border-bottom-color|border-left-color|box-shadow|outline|outline-color|fill|stroke)$/

/* ---------------- 颜色工具 ---------------- */
const hexToRgb = (hex) => {
	let h = hex.replace('#', '')
	if (h.length === 3) h = h.split('').map((c) => c + c).join('')
	const n = parseInt(h.slice(0, 6), 16)
	return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}
const rgbToHex = ([r, g, b]) =>
	'#' + [r, g, b].map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('')
const rgbToHsl = ([r, g, b]) => {
	r /= 255
	g /= 255
	b /= 255
	const max = Math.max(r, g, b)
	const min = Math.min(r, g, b)
	const l = (max + min) / 2
	const d = max - min
	if (d === 0) return { h: 0, s: 0, l }
	const s = d / (1 - Math.abs(2 * l - 1))
	let h
	if (max === r) h = 60 * (((g - b) / d) % 6)
	else if (max === g) h = 60 * ((b - r) / d + 2)
	else h = 60 * ((r - g) / d + 4)
	if (h < 0) h += 360
	return { h, s, l }
}
const hslToRgb = (h, s, l) => {
	const c = (1 - Math.abs(2 * l - 1)) * s
	const x = c * (1 - Math.abs(((h / 60) % 2) - 1))
	const m = l - c / 2
	let rgb
	if (h < 60) rgb = [c, x, 0]
	else if (h < 120) rgb = [x, c, 0]
	else if (h < 180) rgb = [0, c, x]
	else if (h < 240) rgb = [0, x, c]
	else if (h < 300) rgb = [x, 0, c]
	else rgb = [c, 0, x]
	return rgb.map((v) => (v + m) * 255)
}

/** 长尾颜色的夜间取值：浅底压暗成夜色面，深字提亮成月白，中间调整体上浮 */
const nightSolid = (rgb) => {
	const { h, s, l } = rgbToHsl(rgb)
	const hh = s < 0.08 ? 218 : h
	let ss
	let ll
	if (l >= 0.9) {
		// 很浅的粉彩：压成低饱和的夜色面，避免在深色页面上变成一块艳色
		ss = s < 0.08 ? 0.3 : Math.min(s, 0.32)
		ll = 0.15
	} else if (l >= 0.75) {
		ss = s < 0.08 ? 0.3 : Math.min(s, 0.4)
		ll = 0.21
	} else if (l >= 0.5) {
		ss = s < 0.08 ? 0.3 : Math.min(s, 0.55)
		ll = Math.min(0.78, l + 0.16)
	} else if (l >= 0.3) {
		ss = s < 0.08 ? 0.3 : Math.min(s, 0.5)
		ll = 0.7
	} else {
		ss = s < 0.08 ? 0.3 : Math.min(s, 0.5)
		ll = 0.86
	}
	return hslToRgb(hh, ss, ll).map((v) => Math.round(v))
}

const alphaSlug = (a) => 'a' + String(Math.round(Number(a) * 100)).padStart(2, '0')

/* ---------------- 变量登记 ---------------- */
const generated = new Map() // varName -> nightValue

const registerSolid = (name, nightRgb) => {
	generated.set(name, rgbToHex(nightRgb))
}
const registerAlpha = (name, nightRgb, alpha) => {
	const a = Number(alpha)
	generated.set(name, `rgba(${nightRgb.join(', ')}, ${a})`)
}

/* ---------------- 注释区间（跳过注释里的颜色） ---------------- */
const commentRanges = (text, allowLineComment) => {
	const ranges = []
	for (const m of text.matchAll(/\/\*[\s\S]*?\*\//g)) ranges.push([m.index, m.index + m[0].length])
	if (allowLineComment) {
		for (const m of text.matchAll(/(^|[^:])\/\/[^\n]*/g)) ranges.push([m.index, m.index + m[0].length])
	}
	return ranges
}
const inComment = (ranges, index) => ranges.some(([s, e]) => index >= s && index < e)

/* ---------------- 声明属性识别（只用于白色） ---------------- */
const propOf = (text, index) => {
	let start = index
	while (start > 0 && !';{}'.includes(text[start - 1])) start--
	const head = text.slice(start, index)
	const m = head.match(/([a-zA-Z-]+)\s*:/)
	return m ? m[1].toLowerCase() : ''
}

/** 已经位于 var(--x, 这里) 的 fallback 里：重复运行脚本时不能再套一层 */
const insideVarFallback = (text, index) => {
	let depth = 0
	for (let i = index - 1; i >= 0 && index - i < 400; i--) {
		const ch = text[i]
		if (ch === ')') {
			depth++
		} else if (ch === '(') {
			if (depth > 0) {
				depth--
				continue
			}
			// 未闭合的左括号：如果是 var( 就说明在 fallback 里；否则继续往外层找
			if (/var\s*$/.test(text.slice(Math.max(0, i - 4), i))) return true
		} else if (ch === ';' || ch === '}') {
			return false
		} else if (ch === '{' && text[i - 1] !== '#') {
			return false
		}
	}
	return false
}

/* ---------------- 主流程 ---------------- */
const walk = (dir, out = []) => {
	for (const name of readdirSync(dir)) {
		const full = join(dir, name)
		if (statSync(full).isDirectory()) walk(full, out)
		else if (['.css', '.scss', '.vue'].includes(extname(name))) out.push(full)
	}
	return out
}

let changedFiles = 0
let replaced = 0
const skippedColors = new Map()

const transform = (text, isScss) => {
	const ranges = commentRanges(text, isScss)

	// 单遍扫描：五种写法一次匹配完，避免把上一步生成的 fallback 再改一遍
	const PATTERN =
		/rgba\(\s*\$w-([a-z0-9-]+)\s*,\s*([0-9.]+)\s*\)|darken\(\s*\$w-([a-z0-9-]+)\s*,\s*([0-9.]+)%\s*\)|rgba\(\s*(#[0-9a-fA-F]{3,8})\s*,\s*([0-9.]+)\s*\)|rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9.]+)\s*)?\)|#[0-9a-fA-F]{3,8}\b/g

	return text.replace(
		PATTERN,
		(m, token, tokenAlpha, dToken, dPct, hexInRgba, hexAlpha, r, g, b, a, offset) => {
			if (inComment(ranges, offset)) return m
			if (insideVarFallback(text, offset)) return m

			// 1) rgba($w-token, a)
			if (token !== undefined) {
				const info = TOKEN[token]
				if (!info) return m
				const name = `--mk-${token}-${alphaSlug(tokenAlpha)}`
				registerAlpha(name, hexToRgb(info.night), tokenAlpha)
				replaced++
				return `var(${name}, rgba(${info.rgb.join(', ')}, ${tokenAlpha}))`
			}

			// 2) darken($w-token, n%)
			if (dToken !== undefined) {
				const hex = TOKEN_HEX[dToken]
				if (!hex) return m
				replaced++
				return `var(--mk-${dToken}-deep, #{darken(${hex}, ${dPct}%)})`
			}

			// 3) rgba(#hex, a)
			if (hexInRgba !== undefined) {
				const rgb = hexToRgb(hexInRgba.toLowerCase())
				const name = `--mk-c-${hexInRgba.replace('#', '').toLowerCase()}-${alphaSlug(hexAlpha)}`
				registerAlpha(name, nightSolid(rgb), hexAlpha)
				replaced++
				return `var(${name}, rgba(${rgb.join(', ')}, ${hexAlpha}))`
			}

			// 4) 数字三元组 rgba(r, g, b[, a])
			if (r !== undefined) {
				const key = `${r},${g},${b}`
				if (key === '255,255,255' || key === '0,0,0') return m
				const alpha = a === undefined ? 1 : Number(a)
				const rgb = [Number(r), Number(g), Number(b)]
				const paletteName = PALETTE_RGB[key]
				if (paletteName) {
					if (alpha >= 1) {
						replaced++
						return `var(--mk-${paletteName}, ${rgbToHex(rgb)})`
					}
					const name = `--mk-${paletteName}-${alphaSlug(alpha)}`
					registerAlpha(name, hexToRgb(NIGHT_PALETTE[paletteName]), alpha)
					replaced++
					return `var(${name}, rgba(${rgb.join(', ')}, ${alpha}))`
				}
				if (alpha >= 1) {
					const name = `--mk-c-r${r}_${g}_${b}`
					registerSolid(name, nightSolid(rgb))
					replaced++
					return `var(${name}, ${rgbToHex(rgb)})`
				}
				const name = `--mk-c-r${r}_${g}_${b}-${alphaSlug(alpha)}`
				registerAlpha(name, nightSolid(rgb), alpha)
				replaced++
				return `var(${name}, rgba(${rgb.join(', ')}, ${alpha}))`
			}

			// 5) 裸 hex
			const hex = m.toLowerCase()
			if (BLACK.has(hex)) return m
			if (WHITE.has(hex)) {
				if (!SURFACE_PROP.test(propOf(text, offset))) return m
				replaced++
				return `var(--mk-white-surface, ${hex})`
			}
			const paletteName = PALETTE[hex]
			if (paletteName) {
				replaced++
				return `var(--mk-${paletteName}, ${hex})`
			}
			const name = `--mk-c-${hex.replace('#', '')}`
			registerSolid(name, nightSolid(hexToRgb(hex)))
			replaced++
			return `var(${name}, ${hex})`
		}
	)
}

for (const file of walk(ROOT)) {
	const rel = relative(ROOT, file).replace(/\\/g, '/')
	const key = 'src/' + rel
	if (SKIP.some((p) => key.includes(p))) continue

	const original = readFileSync(file, 'utf8')
	const isVue = extname(file) === '.vue'
	const isScss = extname(file) === '.scss' || isVue

	let next
	if (isVue) {
		next = original.replace(/(<style[^>]*>)([\s\S]*?)(<\/style>)/g, (all, open, body, close) => {
			return open + transform(body, isScss) + close
		})
	} else {
		next = transform(original, isScss)
	}

	if (next !== original) {
		writeFileSync(file, next, 'utf8')
		changedFiles++
	}
}

/* ---------------- 生成夜间变量表（与已有内容合并，可重复运行） ---------------- */
const HEADER = [
	'/* 自动生成：scripts/apply-theme-vars.mjs',
	' * 这里是全站长尾颜色（各面板自己的粉/蓝/橙小色块）的夜间取值。',
	' * 日间不定义这些变量，样式里靠 var(--mk-c-xxx, 原字面量) 的 fallback 保持原样。',
	' * 新增颜色后重跑脚本会增量合并；改了取值算法用 node scripts/apply-theme-vars.mjs --recompute 重算。 */',
	'html.dark {'
]

const writeGenerated = (map) => {
	const lines = [...HEADER]
	for (const name of [...map.keys()].sort()) lines.push(`\t${name}: ${map.get(name)};`)
	lines.push('}')
	writeFileSync(OUT_FILE, lines.join('\n') + '\n', 'utf8')
}

/** 变量名里带着原色值：--mk-c-fdf6f9 / --mk-c-r201_85_63 / -aNN 后缀是透明度 */
const recomputeAll = () => {
	const entries = new Map()
	for (const m of readFileSync(OUT_FILE, 'utf8').matchAll(/^\s*(--[\w-]+):\s*([^;]+);/gm)) {
		entries.set(m[1], m[2].trim())
	}
	const next = new Map()
	for (const [name, oldValue] of entries) {
		const alphaMatch = name.match(/^(.*)-a(\d{2})$/)
		const base = alphaMatch ? alphaMatch[1] : name
		const alpha = alphaMatch ? Number(alphaMatch[2]) / 100 : 1

		let rgb = null
		let algorithmic = false
		const paletteMatch = base.match(/^--mk-([a-z0-9-]+)$/)
		const hexMatch = base.match(/^--mk-c-([0-9a-f]{3,8})$/)
		const tripleMatch = base.match(/^--mk-c-r(\d+)_(\d+)_(\d+)$/)
		if (paletteMatch && NIGHT_PALETTE[paletteMatch[1]]) {
			rgb = hexToRgb(NIGHT_PALETTE[paletteMatch[1]])
		} else if (hexMatch) {
			rgb = hexToRgb('#' + hexMatch[1])
			algorithmic = true
		} else if (tripleMatch) {
			rgb = [Number(tripleMatch[1]), Number(tripleMatch[2]), Number(tripleMatch[3])]
			algorithmic = true
		}
		if (!rgb) {
			next.set(name, oldValue)
			continue
		}
		const night = algorithmic ? nightSolid(rgb) : rgb
		next.set(name, alpha >= 1 ? rgbToHex(night) : `rgba(${night.join(', ')}, ${alpha})`)
	}
	writeGenerated(next)
	console.log(`recomputed     : ${next.size}`)
	console.log(`generated      : ${relative(ROOT, OUT_FILE)}`)
}

if (process.argv.includes('--recompute')) {
	recomputeAll()
	process.exit(0)
}

const merged = new Map()
try {
	for (const m of readFileSync(OUT_FILE, 'utf8').matchAll(/^\s*(--[\w-]+):\s*([^;]+);/gm)) {
		merged.set(m[1], m[2].trim())
	}
} catch {
	// 首次运行还没有这个文件
}
for (const [name, value] of generated) merged.set(name, value)
writeGenerated(merged)

console.log(`changed files : ${changedFiles}`)
console.log(`replacements  : ${replaced}`)
console.log(`night vars    : ${merged.size}`)
console.log(`generated     : ${relative(ROOT, OUT_FILE)}`)
