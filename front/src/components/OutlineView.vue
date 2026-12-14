<template>
	<div class="ov-root">
		<div class="ov-head">
			<div class="ov-title">大纲 / 时间线</div>
			<button class="ov-refresh" :disabled="loading" @click="load">
				{{ loading ? '读取中…' : '刷新' }}
			</button>
		</div>

		<div v-if="loading && !outline" class="ov-state">加载中…</div>
		<div v-else-if="!outline" class="ov-state">读取大纲失败</div>
		<div v-else class="ov-body">
			<div class="ov-summary">
				<span>{{ outline.totals.scene_count }} 场景</span>
				<span>{{ outline.totals.node_count }} 节点</span>
				<span>{{ outline.totals.word_count }} 字</span>
				<span>{{ outline.totals.branch_count }} 分支</span>
				<span>{{ outline.totals.ending_count }} 结局</span>
			</div>

			<div v-for="ch in outline.chapters" :key="ch.chapter_id" class="ov-chapter">
				<div class="ov-chapter-head">
					<div class="ov-chapter-title">
						<span class="ov-chapter-name">{{ ch.title }}</span>
						<span class="ov-chapter-count">{{ ch.scenes.length }} 场景</span>
					</div>
					<div v-if="ch.target_words" class="ov-chapter-goal">
						<el-progress
							:percentage="chapterPercent(ch)"
							:stroke-width="6"
							:show-text="false"
							color="#c9553f"
						/>
						<span>{{ chapterWords(ch) }} / {{ ch.target_words }} 字</span>
					</div>
				</div>

				<div v-if="!ch.scenes.length" class="ov-empty">该章节下还没有场景</div>
				<div v-for="s in ch.scenes" :key="s.scene_id" class="ov-scene" @click="emit('select', s.scene_id)">
					<div class="ov-scene-main">
						<div class="ov-scene-title">
							<span class="ov-scene-order">{{ s.order_num }}</span>
							<span class="ov-scene-name">{{ s.title }}</span>
							<span v-if="s.has_background" class="ov-tag">背景</span>
							<span v-if="s.has_music" class="ov-tag music">音乐</span>
						</div>
						<div v-if="s.description" class="ov-scene-desc">{{ s.description }}</div>
					</div>
					<div class="ov-scene-stats">
						<span>{{ s.node_count }} 节点</span>
						<span>{{ s.word_count }} 字</span>
						<span v-if="s.branch_count">{{ s.branch_count }} 分支</span>
						<span v-if="s.ending_count">{{ s.ending_count }} 结局</span>
					</div>
				</div>
			</div>

			<div v-if="outline.ungrouped.length" class="ov-chapter">
				<div class="ov-chapter-head">
					<div class="ov-chapter-title">
						<span class="ov-chapter-name">未分组</span>
						<span class="ov-chapter-count">{{ outline.ungrouped.length }} 场景</span>
					</div>
				</div>
				<div v-for="s in outline.ungrouped" :key="s.scene_id" class="ov-scene" @click="emit('select', s.scene_id)">
					<div class="ov-scene-main">
						<div class="ov-scene-title">
							<span class="ov-scene-order">{{ s.order_num }}</span>
							<span class="ov-scene-name">{{ s.title }}</span>
							<span v-if="s.has_background" class="ov-tag">背景</span>
							<span v-if="s.has_music" class="ov-tag music">音乐</span>
						</div>
						<div v-if="s.description" class="ov-scene-desc">{{ s.description }}</div>
					</div>
					<div class="ov-scene-stats">
						<span>{{ s.node_count }} 节点</span>
						<span>{{ s.word_count }} 字</span>
						<span v-if="s.branch_count">{{ s.branch_count }} 分支</span>
						<span v-if="s.ending_count">{{ s.ending_count }} 结局</span>
					</div>
				</div>
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
	import { ref, onMounted, watch } from 'vue'
	import { getProjectOutline } from '@/api/outline'
	import type { ProjectOutline, OutlineChapter } from '@/api/outline'

	const props = defineProps<{
		projectId: string | number
		refreshKey?: number
	}>()

	const emit = defineEmits<{
		(e: 'select', sceneId: number): void
	}>()

	const outline = ref<ProjectOutline | null>(null)
	const loading = ref(false)

	const load = async () => {
		if (!props.projectId) return
		loading.value = true
		try {
			outline.value = await getProjectOutline(Number(props.projectId))
		} catch (e) {
			console.warn('读取大纲失败:', e)
			outline.value = null
		} finally {
			loading.value = false
		}
	}

	const chapterWords = (ch: OutlineChapter) =>
		ch.scenes.reduce((sum, s) => sum + s.word_count, 0)

	const chapterPercent = (ch: OutlineChapter) => {
		if (!ch.target_words) return 0
		return Math.min(100, Math.round(chapterWords(ch) * 100 / ch.target_words))
	}

	onMounted(load)
	watch(() => props.projectId, load)
	watch(() => props.refreshKey, load)
</script>

<style scoped>
	.ov-root {
		height: 100%;
		display: flex;
		flex-direction: column;
		overflow: hidden;
		background: var(--mk-border-4, #f5f2ea);
	}

	.ov-head {
		flex-shrink: 0;
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 12px 18px;
		border-bottom: 1px solid var(--mk-c-f5dbe4, #f5dbe4);
		background: var(--mk-white-surface, #fff);
	}

	.ov-title {
		font-size: 14px;
		font-weight: 600;
		color: var(--mk-accent-2, #b3462f);
	}

	.ov-refresh {
		border: 1px solid var(--mk-border-2, #e6e2d8);
		background: var(--mk-white-surface, #fff);
		color: var(--mk-accent-2, #b3462f);
		border-radius: 7px;
		padding: 4px 10px;
		font-size: 11px;
		cursor: pointer;
	}

	.ov-refresh:disabled {
		opacity: 0.55;
		cursor: wait;
	}

	.ov-state {
		padding: 40px;
		text-align: center;
		font-size: 13px;
		color: var(--mk-ink-3, #94a0ae);
	}

	.ov-body {
		flex: 1;
		overflow-y: auto;
		padding: 14px 18px 40px;
	}

	.ov-summary {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin-bottom: 14px;
		font-size: 11px;
		color: var(--mk-ink-2, #5d6a7b);
	}

	.ov-summary span {
		background: var(--mk-accent-7, #fbeeeb);
		border: 1px solid var(--mk-border-2, #e6e2d8);
		border-radius: 8px;
		padding: 3px 9px;
	}

	.ov-chapter {
		margin-bottom: 18px;
	}

	.ov-chapter-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		margin-bottom: 8px;
		padding: 0 2px;
	}

	.ov-chapter-title {
		display: flex;
		align-items: center;
		gap: 8px;
		min-width: 0;
	}

	.ov-chapter-name {
		font-size: 14px;
		font-weight: 600;
		color: var(--mk-ink, #2c3542);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}

	.ov-chapter-count {
		flex-shrink: 0;
		font-size: 10px;
		color: var(--mk-ink-3, #94a0ae);
	}

	.ov-chapter-goal {
		width: 240px;
		flex-shrink: 0;
		display: flex;
		flex-direction: column;
		gap: 3px;
		font-size: 10px;
		color: var(--mk-ink-3, #94a0ae);
	}

	.ov-empty {
		font-size: 12px;
		color: var(--mk-ink-3, #94a0ae);
		padding: 8px 4px;
	}

	.ov-scene {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 14px;
		padding: 10px 12px;
		margin-bottom: 6px;
		border: 1px solid var(--mk-border-2, #e6e2d8);
		border-radius: 10px;
		background: var(--mk-white-surface, #fff);
		cursor: pointer;
		transition: border-color 0.15s, box-shadow 0.15s;
	}

	.ov-scene:hover {
		border-color: var(--mk-accent-5, #efc4bb);
		box-shadow: 0 3px 12px var(--mk-c-r200_31_74-a08, rgba(200, 31, 74, 0.08));
	}

	.ov-scene-main {
		min-width: 0;
	}

	.ov-scene-title {
		display: flex;
		align-items: center;
		gap: 6px;
		font-size: 13px;
		color: var(--mk-ink, #2c3542);
	}

	.ov-scene-order {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		min-width: 20px;
		height: 18px;
		border-radius: 5px;
		background: var(--mk-accent-7, #fbeeeb);
		color: var(--mk-accent-2, #b3462f);
		font-size: 10px;
	}

	.ov-scene-name {
		font-weight: 600;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}

	.ov-tag {
		flex-shrink: 0;
		font-size: 9px;
		color: var(--mk-c-7d9cbb, #7d9cbb);
		background: var(--mk-c-eef3ff, #eef3ff);
		border: 1px solid var(--mk-c-d6e2ff, #d6e2ff);
		border-radius: 5px;
		padding: 0 5px;
		line-height: 1.6;
	}

	.ov-tag.music {
		color: var(--mk-sage, #6f9577);
		background: var(--mk-sage-soft, #e7efe4);
		border-color: var(--mk-sage-soft-2, #cfe3d4);
	}

	.ov-scene-desc {
		margin-top: 3px;
		font-size: 11px;
		color: var(--mk-ink-3, #94a0ae);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}

	.ov-scene-stats {
		flex-shrink: 0;
		display: flex;
		gap: 8px;
		font-size: 10px;
		color: var(--mk-ink-2, #5d6a7b);
	}
</style>
