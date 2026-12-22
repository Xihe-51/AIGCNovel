<script lang="ts">
export interface HistoryDialogueItem {
	key: number | string
	sceneTitle?: string
	character?: string
	text?: string
	chosen?: boolean
	choiceText?: string
}
</script>

<template>
	<!-- 历史回想浮层：点击遮罩或关闭图标收起 -->
	<div v-if="visible" class="history-dialogue-container" @click.self="emit('close')" @touchstart.stop @touchend.stop>
		<div class="history-dialogue-content" role="dialog" aria-modal="true" :aria-label="t('history.title')">
			<div class="history-header">
				<h3>{{ t('history.title') }}</h3>
				<div v-if="items.length > pageSize" class="history-pager">
					<button type="button" :disabled="!begin" :aria-label="t('history.earlier')" :title="t('history.earlier')"
						@click="changePage(1)"><ChevronLeft :size="18" aria-hidden="true" /></button>
					<span aria-live="polite">{{ begin + 1 }}–{{ end }} / {{ items.length }}</span>
					<button type="button" :disabled="!offset" :aria-label="t('history.newer')" :title="t('history.newer')"
						@click="changePage(-1)"><ChevronRight :size="18" aria-hidden="true" /></button>
				</div>
				<button type="button" class="close-btn" :aria-label="t('common.close')" @click.stop="emit('close')">
					<X :size="18" aria-hidden="true" />
				</button>
			</div>
			<div ref="scrollArea" class="history-scroll-area" tabindex="0" @wheel.stop>
				<div v-for="item in items.slice(begin, end)" :key="item.key" class="history-item">
					<div v-if="item.sceneTitle" class="history-scene">{{ item.sceneTitle }}</div>
					<span v-if="item.character" class="history-character">{{ item.character }}</span>
					<span class="history-text">{{ item.text }}</span>
					<div v-if="item.chosen" class="history-chosen">{{ t('history.choiceLabel') }}{{ item.choiceText }}</div>
				</div>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
import { ChevronLeft, ChevronRight, X } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { playerText } from '@/utils/playerI18n'

const props = withDefaults(
	defineProps<{
		language: string
		visible?: boolean
		items?: HistoryDialogueItem[]
	}>(),
	{
		visible: false,
		items: () => [],
	},
)

const emit = defineEmits<{
	(e: 'close'): void
}>()

const t = (key: string) => playerText(props.language, key)
const pageSize = 60
const offset = ref(0)
const end = computed(() => Math.max(0, props.items.length - offset.value * pageSize))
const begin = computed(() => Math.max(0, end.value - pageSize))
const scrollArea = ref<HTMLElement>()

function changePage(delta: number) {
	offset.value += delta
	nextTick(() => {
		const area = scrollArea.value
		if (area) area.scrollTop = delta >= 0 ? area.scrollHeight : 0
	})
}

watch([() => props.visible, () => props.items.length], ([visible]) => {
	if (!visible) return
	offset.value = 0
	changePage(0)
}, { immediate: true })
</script>

<style scoped>
.history-dialogue-container {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
  padding: 20px;
}

.history-dialogue-content {
  width: 100%;
  max-width: 800px;
  background-color: var(--ui-page-bg, #151b29);
  border-radius: 12px;
  padding: 20px;
  color: var(--ui-dialog-text, white);
  max-height: 80vh;
  max-height: 85dvh;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  position: relative;
}

.history-header {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 15px;
  padding-bottom: 10px;
  border-bottom: 1px solid color-mix(in srgb, currentColor 15%, transparent);
}

.history-header h3 {
  margin: 0;
  font-size: 18px;
}

.history-scroll-area {
  min-height: 0;
  overscroll-behavior: contain;
  max-height: calc(80vh - 80px);
  overflow-y: auto;
  padding-right: 10px;
}

.history-item {
  overflow-wrap: anywhere;
  padding: 13px 4px;
  border-bottom: 1px solid color-mix(in srgb, currentColor 12%, transparent);
}
.history-item:last-child { border: 0; }

.history-character {
  font-weight: bold;
  color: var(--ui-choice-text);
  margin-right: 10px;
}

.history-scene {
  font-size: 12px;
  opacity: .7;
  margin-bottom: 4px;
}

.history-chosen {
  margin-top: 4px;
  font-size: 13px;
  color: var(--ui-choice-text);
}

.history-text {
  line-height: 1.6;
}

.close-btn {
  display: inline-grid;
  place-items: center;
  background: transparent;
  border: 0;
  padding: 6px;
  color: inherit;
  cursor: pointer;
  transition: color 0.2s;
}

.close-btn:hover {
  color: var(--ui-accent);
}
.history-pager {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.history-pager button {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border: 1px solid color-mix(in srgb, currentColor 30%, transparent);
  border-radius: 6px;
  color: inherit;
  background: #ffffff0d;
  cursor: pointer;
}
.history-pager button:disabled { opacity: .45; cursor: default; }

@media (max-width: 520px) {
  .history-pager { order: 1; width: 100%; justify-content: space-between; }
}

@media (max-width: 768px) {
  .history-dialogue-content {
    width: 94vw;
    max-height: 82vh;
  }
}
</style>
