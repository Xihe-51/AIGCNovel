<template>
	<el-dialog
		v-model="visibleModel"
		:title="t('save.title')"
		width="min(640px, 94vw)"
		align-center
		class="save-dialog"
	>
		<div v-for="s in slotDefs" :key="s.slot" class="save-slot"
			:class="{ 'is-filled': !!saveMap[s.slot] }" :aria-busy="blocked(s.slot)">
			<div class="save-slot-thumb">
				<img
					v-if="saveMap[s.slot]?.thumbnail_url"
					:src="thumbSrc(saveMap[s.slot].thumbnail_url)"
					alt=""
					loading="lazy"
				/>
				<span v-else class="save-slot-thumb-empty" :title="t('save.noImage')">
					<Bookmark v-if="saveMap[s.slot]" :size="22" aria-hidden="true" />
					<BookmarkPlus v-else :size="22" aria-hidden="true" />
				</span>
				<span v-if="saveSlotTitle(saveMap[s.slot])" class="save-slot-thumb-title">
					{{ saveSlotTitle(saveMap[s.slot]) }}
				</span>
			</div>
			<div class="save-slot-info">
				<div class="save-slot-title">
					{{ s.label }}
					<LoaderCircle v-if="blocked(s.slot)" class="save-spinner" :size="14" aria-hidden="true" />
				</div>
				<div class="save-slot-summary" :title="saveMap[s.slot]?.summary">
					{{ saveMap[s.slot]?.summary || (busy ? '…' : t('save.emptySlot')) }}
				</div>
				<div v-if="saveMap[s.slot]?.updated_at" class="save-slot-time">
					{{ formatSaveTime(saveMap[s.slot].updated_at) }}
				</div>
			</div>
			<div class="save-slot-actions">
				<button type="button" :disabled="blocked(s.slot)" @click="emit('save', s.slot)">{{ t('save.save') }}</button>
				<button type="button" class="save-read" :disabled="blocked(s.slot) || !saveMap[s.slot]"
					@click="emit('load', s.slot)">{{ t('save.load') }}</button>
				<button type="button" class="save-delete" :aria-label="t('save.delete') + ' ' + s.label"
					:title="t('save.delete')" :disabled="blocked(s.slot) || !saveMap[s.slot]" @click="emit('delete', s.slot)">
					<Trash2 :size="16" aria-hidden="true" />
				</button>
			</div>
		</div>
	</el-dialog>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Bookmark, BookmarkPlus, LoaderCircle, Trash2 } from '@lucide/vue'
import { BASE_URL } from '@/utils/request'
import { playerText } from '@/utils/playerI18n'

const props = defineProps<{
	visible: boolean
	language: string
	saves: any[]
	busy?: boolean
	pendingSlots?: ReadonlySet<number>
	sceneTitleOf: (sceneId: number) => string
}>()

const emit = defineEmits<{
	(e: 'update:visible', value: boolean): void
	(e: 'save', slot: number): void
	(e: 'load', slot: number): void
	(e: 'delete', slot: number): void
}>()

const visibleModel = computed({
	get: () => props.visible,
	set: (value: boolean) => emit('update:visible', value),
})

const blocked = (slot: number) => Boolean(props.busy || props.pendingSlots?.has(slot))

const t = (key: string, params?: Record<string, string | number>) =>
	playerText(props.language, key, params)

const slotDefs = computed(() => [
	{ slot: 0, label: t('save.slotAuto') },
	{ slot: 1, label: t('save.slotN', { n: 1 }) },
	{ slot: 2, label: t('save.slotN', { n: 2 }) },
	{ slot: 3, label: t('save.slotN', { n: 3 }) },
])

const saveMap = computed(() => {
	const map: Record<number, any> = {}
	for (const s of props.saves) map[s.slot] = s
	return map
})

const formatSaveTime = (iso: string) => {
	try {
		return new Date(iso).toLocaleString()
	} catch (e) {
		return iso
	}
}

// 存档列表里的场景名：新存档带 scene_id 可实时切换语言，老存档回退已存标题
const saveSlotTitle = (slot: any) => {
	if (!slot) return ''
	return (slot.scene_id ? props.sceneTitleOf(slot.scene_id) : '') || slot.scene_title || ''
}

// 本地静态地址补 BASE_URL，外链直接使用
const thumbSrc = (url: string) => {
	if (!url) return ''
	return /^http/i.test(url) ? url : BASE_URL + url
}
</script>

<style scoped>
:global(.el-dialog.save-dialog) {
  --el-dialog-bg-color: var(--ui-bubble-bg, #fff);
  --el-dialog-border-radius: 16px;
  --el-dialog-padding-primary: clamp(14px, 3.4vw, 24px);
  --el-text-color-primary: var(--ui-dialog-text, #333);
  --el-color-primary: var(--ui-choice-text, #b3244a);
  max-height: 92vh;
  max-height: 92dvh;
  overflow-y: auto;
}
.save-slot {
  display: grid;
  grid-template-columns: 94px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border: 1px solid color-mix(in srgb, var(--ui-dialog-text) 14%, transparent);
  border-radius: 11px;
  color: var(--ui-dialog-text);
  background: var(--ui-page-bg);
}
.save-slot + .save-slot { margin-top: 10px; }
.save-slot-thumb {
  display: grid;
  place-items: center;
  height: 62px;
  position: relative;
  overflow: hidden;
  border-radius: 7px;
  color: var(--ui-choice-text);
  background: var(--ui-choice-bg);
}
.save-slot-thumb img {
  position: absolute;
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.save-slot-thumb-empty { display: flex; opacity: .7; }
.save-slot-thumb-title {
  position: absolute;
  inset: auto 0 0;
  padding: 8px 6px 3px;
  font-size: 11px;
  color: #fff;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  background: linear-gradient(transparent, rgba(0, 0, 0, .7));
}
.save-slot-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: var(--ui-choice-text);
  font-size: 14px;
}
.save-slot-summary {
  font-size: 13px;
  line-height: 1.45;
  margin-top: 3px;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.save-slot-time { font-size: 11px; margin-top: 3px; opacity: .72; }
.save-slot-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
.save-slot-actions button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid color-mix(in srgb, currentColor 25%, transparent);
  background: var(--ui-bubble-bg);
  color: inherit;
  font: inherit;
  font-size: 13px;
  border-radius: 7px;
  min-height: 34px;
  padding: 4px 11px;
  cursor: pointer;
}
.save-slot-actions button:not(:disabled):is(:hover, :focus-visible) { border-color: currentColor; }
.save-slot-actions button:disabled { opacity: .4; cursor: default; }
.save-slot-actions .save-read:not(:disabled) {
  color: var(--ui-choice-text);
  background: var(--ui-choice-bg);
  font-weight: 600;
}
.save-slot-actions .save-delete { padding: 4px 9px; }
.save-slot-actions .save-delete:not(:disabled):hover { color: var(--ui-choice-text); }
@media (prefers-reduced-motion: no-preference) {
  .save-spinner { animation: turn 1s linear infinite; }
}
@keyframes turn { to { transform: rotate(360deg); } }
@media (max-width: 560px) {
  .save-slot { grid-template-columns: 72px minmax(0, 1fr); gap: 10px; }
  .save-slot-thumb { height: 54px; }
  .save-slot-actions { grid-column: 1 / -1; }
  .save-slot-actions button { flex: 1; min-height: 38px; }
  .save-slot-actions .save-delete { flex: 0 0 42px; }
}
</style>
