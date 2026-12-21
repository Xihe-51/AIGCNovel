/**
 * 静态网页播放器的 Element Plus 按需注册。
 *
 * 播放器只用到少量组件，不能像主站那样 app.use(ElementPlus) 全量注册，
 * 否则静态包会白白多下载约 1MB 的未使用组件。
 * 样式仍使用 element-plus/dist/index.css，避免按需样式带来的视觉差异。
 */
import type { App } from 'vue'
import {
  ElButton,
  ElDialog,
  ElIcon,
  ElOption,
  ElSelect,
  ElSlider,
  ElSwitch,
  ElTag,
  ElTooltip,
} from 'element-plus'

const COMPONENTS = {
  ElButton,
  ElDialog,
  ElIcon,
  ElOption,
  ElSelect,
  ElSlider,
  ElSwitch,
  ElTag,
  ElTooltip,
}

/** 只注册播放器使用的 Element Plus 组件，图标由各面板按需导入。 */
export function registerPlayerElementPlus(app: App): void {
  for (const [name, component] of Object.entries(COMPONENTS)) {
    app.component(name, component)
  }
}
