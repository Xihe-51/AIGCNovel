import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
// 必须在 element-plus 的 CSS 之后引入：main.css 里的 :root 主题变量要覆盖 Element 默认值
import './assets/main.css'
// 主题变量层（和紙 / 星空夜）：夜间用 html.dark 覆盖上面的 :root 与 Element 暗色默认值
import './assets/theme.css'
import './assets/theme.generated.css'
import './assets/messageBox.css'
import App from './App.vue'
import router from './router'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import TechNavCircle from './components/TechNavCircle.vue'
import { initThemeMode } from './composables/useThemeMode'

// 首屏前落主题标记，避免刷新时闪一下浅色
initThemeMode()

const app = createApp(App)
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

app.use(ElementPlus)
app.use(router)
app.component('TechNavCircle', TechNavCircle)
app.mount('#app')