<template>
	<div class="function-buttons">
		<el-tooltip v-bind="buttonTooltip" :content="t('tooltip.history')">
			<button type="button" :aria-label="t('tooltip.history')" @click.stop="emit('history')" class="func-btn">
				<History :size="16" aria-hidden="true" />
			</button>
		</el-tooltip>

		<el-tooltip v-bind="buttonTooltip" :content="t('tooltip.hideBox')">
			<button type="button" :aria-label="t('tooltip.hideBox')" @click.stop="emit('toggle-box')" class="func-btn">
				<EyeOff :size="16" aria-hidden="true" />
			</button>
		</el-tooltip>

		<el-tooltip v-bind="buttonTooltip" :content="t('tooltip.skip')">
			<button type="button" :aria-label="t('tooltip.skip')" @click.stop="emit('skip')" class="func-btn">
				<FastForward :size="16" aria-hidden="true" />
			</button>
		</el-tooltip>

		<el-tooltip v-bind="buttonTooltip" :content="autoPlay ? t('tooltip.autoOff') : t('tooltip.autoOn')">
			<button type="button" :aria-label="autoPlay ? t('tooltip.autoOff') : t('tooltip.autoOn')" @click.stop="emit('toggle-auto')" class="func-btn">
				<component :is="autoPlay ? Pause : Play" :size="16" aria-hidden="true" />
			</button>
		</el-tooltip>

		<el-tooltip v-bind="buttonTooltip" :content="t('tooltip.restart')">
			<button type="button" :aria-label="t('tooltip.restart')" @click.stop="emit('restart')" class="func-btn">
				<RotateCcw :size="16" aria-hidden="true" />
			</button>
		</el-tooltip>

		<el-tooltip v-bind="buttonTooltip" :content="t('tooltip.saveProgress')">
			<button type="button" :aria-label="t('tooltip.saveProgress')" @click.stop="emit('save')" class="func-btn save-func-btn">
				<Save :size="16" aria-hidden="true" />
			</button>
		</el-tooltip>

		<el-tooltip v-bind="buttonTooltip" :content="t('tooltip.exitGame')">
			<button type="button" :aria-label="t('tooltip.exitGame')" @click.stop="emit('exit')" class="func-btn">
				<LogOut :size="16" aria-hidden="true" />
			</button>
		</el-tooltip>
	</div>
</template>

<script setup lang="ts">
import { History, EyeOff, FastForward, RotateCcw, Save, LogOut, Pause, Play } from '@lucide/vue'
import { playerText } from '@/utils/playerI18n'

// ElTooltip 默认以回车和空格切换提示，会阻止按钮原生点击。
const buttonTooltip = { placement: 'top' as const, triggerKeys: [] }

// 对话框右下角的 7 个功能按钮：只接收展示所需的数据（文案语言 + 自动播放状态），
// 点击一律向父级抛领域事件，自身不持有播放状态、不调用任何播放逻辑。
const props = defineProps<{
	language: string
	autoPlay: boolean
}>()

const emit = defineEmits<{
	(e: 'history'): void
	(e: 'toggle-box'): void
	(e: 'skip'): void
	(e: 'toggle-auto'): void
	(e: 'restart'): void
	(e: 'save'): void
	(e: 'exit'): void
}>()

const t = (key: string) => playerText(props.language, key)
</script>

<style scoped>
/* 功能按钮区域（定位相对最近的 .dialogue-box / .dialogue-end 定位祖先） */
.function-buttons {
  position: absolute;
  bottom: 10px;
  right: 10px;
  display: flex;
  gap: 10px;
  z-index: 4;
}

.func-btn {
  border: none;
  padding: 0;
  width: 30px;
  height: 30px;
  color: #d9584f;
  cursor: pointer;
  transition: all 0.2s;
  background-color: rgba(255, 255, 255, 0.8);
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.func-btn:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }

.func-btn:hover {
  transform: scale(1.1);
  color: #ff6b8b;
}

/* 移动端：触控目标不小于 40px */
@media (max-width: 768px) {
  .func-btn {
    width: 40px;
    height: 40px;
    font-size: 20px;
  }

  .function-buttons {
    gap: 8px;
    flex-wrap: wrap;
  }
}
</style>
