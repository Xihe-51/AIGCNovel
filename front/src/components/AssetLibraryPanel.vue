<template>
	<div class="al-root">
		<div class="al-head">
			<span class="al-title">项目素材</span>
			<span class="al-stats">
				<span class="al-ok">{{ okCount }} 正常</span>
				<span v-if="missingCount" class="al-missing">{{ missingCount }} 缺失</span>
			</span>
			<button type="button" class="al-refresh" :disabled="loading || replacing || !!loadError"
				@click="openRepair(null)"><Files :size="14" aria-hidden="true" />查重</button>
			<button type="button" class="al-refresh" :disabled="loading || replacing" aria-label="刷新素材库" title="刷新素材库"
				@click="load"><RefreshCw :size="14" aria-hidden="true" /></button>
		</div>

		<el-input
			v-model="keyword"
			size="small"
			clearable
			placeholder="搜索素材名称或路径"
			class="al-search"
		/>

		<div class="al-cats">
			<button
				v-for="c in cats"
				:key="c.key"
				type="button"
				:aria-pressed="cat === c.key"
				:class="['al-cat', { 'is-active': cat === c.key }]"
				@click="cat = c.key"
			>
				{{ c.label }}
				<span v-if="c.count" class="al-cat-count">{{ c.count }}</span>
			</button>
		</div>

		<div v-if="loading" class="al-state">加载中…</div>
		<div v-else-if="loadError" class="al-state" role="alert">{{ loadError }}</div>
		<div v-else-if="!filtered.length" class="al-state">没有匹配的素材</div>
		<div v-else class="al-list" :key="cat + page">
			<div
				v-for="(it, i) in pageItems"
				:key="it.url + ':' + i"
				class="al-item"
				:draggable="it.status !== 'missing'"
				@dragstart="onDragStart(it, $event)"
			>
				<div
					:class="['al-thumb', { 'is-clickable': previewable(it) }]"
					:role="previewable(it) ? 'button' : undefined"
					:aria-label="previewable(it) ? '预览 ' + it.where : undefined"
					:tabindex="previewable(it) ? 0 : undefined"
					@click="openPreview(it)"
					@keydown.enter.prevent="openPreview(it)"
					@keydown.space.prevent="openPreview(it)"
				>
					<img
						v-if="previewable(it)"
						:src="fullUrl(it.url)"
						alt=""
						loading="lazy"
						@error="markBroken(it.url)"
					/>
					<span v-else class="al-thumb-text"><template v-if="isImage(it)">缺图</template><component :is="kindIcon(it.kind)" v-else :size="19" aria-hidden="true" /></span>
				</div>

				<div class="al-meta">
					<div class="al-where" :title="it.where">{{ it.where || it.kind_label || it.kind }}</div>
					<div class="al-url" :title="it.url">{{ assetName(it.url) }}</div>
					<div class="al-tags">
							<span :class="['al-status', it.status]">{{ it.reason || statusText(it.status) }}</span>
							<span class="al-kind">{{ it.kind_label || labelOf(it.kind) }}</span>
							<span v-if="it.usage_count && it.usage_count > 1" class="al-usage">
								引用 {{ it.usage_count }} 处
							</span>
						</div>
				</div>

				<div class="al-acts">
						<button
							v-if="assetMedia(it) === 'audio' && it.status !== 'missing'"
							type="button"
							class="al-act"
							@click="toggleAudio(it)"
						>{{ playingUrl === it.url ? '停止' : '试听' }}</button>
						<button v-if="canRepair(it)" type="button" class="al-act is-primary"
							:disabled="replacing" @click="openRepair(it)">从库修复</button>
						<button
							v-if="canReplace(it)"
							type="button"
							class="al-act"
							:disabled="replacing"
							@click="pickReplace(it)"
						>{{ it.status === 'missing' ? '补传' : '替换' }}</button>
						<button
							v-if="canReplace(it)"
							type="button"
							class="al-act"
							:disabled="replacing"
							@click="openAiDialog(it)"
						>AI 历史</button>
						<button type="button" class="al-act" aria-label="复制地址" title="复制地址" @click="copyUrl(it.url)">
							<Copy :size="14" aria-hidden="true" />
						</button>
						<button v-if="it.scene_id" type="button" class="al-act is-primary" aria-label="定位" title="定位到剧本"
							@click="locate(it)"><LocateFixed :size="14" aria-hidden="true" /></button>
					</div>
				</div>
			</div>

			<div v-if="!loading && pageCount > 1" class="al-pager">
				<button type="button" class="al-act" :disabled="page === 1" @click="page--">上一页</button>
				<span>{{ page }} / {{ pageCount }}</span>
				<button type="button" class="al-act" :disabled="page === pageCount" @click="page++">下一页</button>
			</div>

			<AssetRelinkDialog v-if="repairOpen" :key="projectId" :project-id="Number(projectId)"
				:items="items" :target="repairTarget" @updated="onUpdated" @close="repairOpen = false" />
			<input ref="replaceInput" type="file" class="al-file" @change="onReplaceFile" />

			<el-dialog v-model="aiDialogVisible" title="从 AI 历史导入" width="min(540px, 94vw)" append-to-body>
				<div class="ai-dialog-hint">
					选择 AI 素材替换草稿中使用此文件的位置：{{ aiTarget?.where || '' }}
				</div>
				<div v-if="aiLoading" class="al-state">加载中…</div>
				<div v-else-if="!aiItems.length" class="al-state">没有可用的 AI 历史素材</div>
				<div v-else class="ai-grid">
					<button
						v-for="it in aiItems"
						:key="it.generation_id"
						type="button"
						class="ai-card"
						:disabled="it.status !== 'ok' || replacing"
						@click="useAiItem(it)"
					>
						<img
							v-if="aiKind === 'image' && it.status === 'ok'"
							:src="fullUrl(it.url)"
							alt=""
							loading="lazy"
						/>
						<span v-else class="ai-card-icon"><template v-if="aiKind === 'image'">缺图</template><component :is="aiKind === 'voice' ? MicVocal : Music2" v-else :size="19" aria-hidden="true" /></span>
						<span class="ai-card-prompt">{{ it.prompt || it.url }}</span>
						<span class="ai-card-status">{{ it.status === 'ok' ? '使用' : '文件已丢失' }}</span>
					</button>
				</div>
			</el-dialog>

			<el-dialog
				v-model="previewVisible"
				:title="previewTitle"
				width="min(720px, 94vw)"
				append-to-body
				class="al-preview-dialog"
			>
				<img v-if="previewUrl" :src="fullUrl(previewUrl)" class="al-preview-img" alt="" />
			</el-dialog>
		</div>
</template>

<script setup lang="ts">
	import { Copy, Files, LocateFixed, MicVocal, Music2, RefreshCw, Sparkles, Store } from '@lucide/vue'
	import AssetRelinkDialog from './AssetRelinkDialog.vue'
	import { useAssetRefresh } from '@/composables/project/useAssetRefresh'
	import { assetName, assetMedia, assetKey, assetUrl as fullUrl } from '@/utils/assetLibrary'
	import { confirmAction } from '@/utils/confirm'
	import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
	import { ElMessage } from 'element-plus'
	import { checkProjectAssets, replaceProjectAsset, listAiAssetHistory, importAiAsset } from '@/api/asset'
	import type { AssetItem, AiAssetItem } from '@/api/asset'
	import { formatErrorMessage } from '@/utils/errorMessage'

	const props = defineProps<{
		projectId: string | number
		initialMissing?: boolean
	}>()

	const emit = defineEmits<{
		(e: 'locate', sceneId: number, contentId: number | null): void
	}>()

	const loading = ref(false)
	const loadError = ref('')
	const refreshEditors = useAssetRefresh()
	const repairOpen = ref(false)
	const repairTarget = ref<AssetItem | null>(null)
	const items = ref<AssetItem[]>([])
	const keyword = ref('')
	const cat = ref(props.initialMissing ? 'missing' : 'all')
	const brokenUrls = ref<string[]>([])

	const KIND_LABELS: Record<string, string> = {
		background: '背景',
		avatar: '立绘',
		music: '音乐',
		voice: '配音',
		cg: 'CG',
		cover: '封面',
		choice: '选项配图',
		unreferenced: '未引用',
		missing: '缺失',
		directive: '演出素材',
		market: '市场素材'
	}

	const labelOf = (kind: string) => KIND_LABELS[kind] || kind
	const statusText = (s: string) => s === 'missing' ? '缺失' : (s === 'external' ? '外链' : '正常')
	const kindIcon = (kind: string) => kind === 'music' ? Music2 : kind === 'voice' ? MicVocal : kind === 'market' ? Store : Sparkles
	const isBroken = (url: string) => brokenUrls.value.includes(url)
	const markBroken = (url: string) => {
		if (!brokenUrls.value.includes(url)) brokenUrls.value.push(url)
	}

	const isImage = (it: AssetItem) => assetMedia(it) === 'image'
	const previewable = (it: AssetItem) => it.status !== 'missing' && isImage(it) && !isBroken(it.url)

	// ---- 图片大图预览 ----
	const previewVisible = ref(false)
	const previewUrl = ref('')
	const previewTitle = ref('')
	const openPreview = (it: AssetItem) => {
		if (!previewable(it)) return
		previewUrl.value = it.url
		previewTitle.value = it.where || it.kind_label || '素材预览'
		previewVisible.value = true
	}

	// ---- 音频试听：同一时间只播一条 ----
	const playingUrl = ref('')
	let audioEl: HTMLAudioElement | null = null
	const stopAudio = () => {
		if (audioEl) {
			audioEl.pause()
			audioEl.onended = null
			audioEl.onerror = null
			audioEl = null
		}
		playingUrl.value = ''
	}
	const toggleAudio = (it: AssetItem) => {
		if (playingUrl.value === it.url) {
			stopAudio()
			return
		}
		stopAudio()
		const audio = new Audio(fullUrl(it.url))
		audioEl = audio
		playingUrl.value = it.url
		audio.onended = () => { if (playingUrl.value === it.url) stopAudio() }
		audio.onerror = () => {
			if (playingUrl.value !== it.url) return
			stopAudio()
			ElMessage.error('音频无法播放，文件可能已丢失')
		}
		audio.play().catch(() => {
			if (playingUrl.value !== it.url) return
			stopAudio()
			ElMessage.error('音频无法播放，文件可能已丢失')
		})
	}
	onUnmounted(stopAudio)

	// 补传或替换草稿只针对项目目录中的引用。
	const replaceInput = ref<HTMLInputElement | null>(null)
	const pendingReplace = ref<AssetItem | null>(null)
	const replacing = ref(false)

	const editable = (it: AssetItem) => it.can_change !== false && it.kind !== 'market' && it.kind !== 'unreferenced' &&
		it.status !== 'external' && ['image', 'audio'].includes(assetMedia(it) || '')
	const canReplace = (it: AssetItem) => editable(it) && assetKey(it).startsWith('/static/project/')
	const canRepair = (it: AssetItem) => editable(it) && it.status === 'missing' && assetKey(it).startsWith('/static/')
	const confirmShared = (item: AssetItem) => (item.usage_count || 0) <= 1 ||
		confirmAction(`将更新草稿中引用「${assetName(item.url)}」的 ${item.usage_count} 个位置。`,
			{ title: '替换多处引用', confirmButtonText: '继续替换' })

	const openRepair = (item: AssetItem | null) => {
		stopAudio()
		repairTarget.value = item
		repairOpen.value = true
	}
	const onUpdated = async () => {
		stopAudio()
		repairOpen.value = false
		aiDialogVisible.value = false
		refreshEditors()
		await load()
	}

	const pickReplace = (it: AssetItem) => {
		pendingReplace.value = it
		if (replaceInput.value) {
			replaceInput.value.accept = isImage(it) ? 'image/*' : 'audio/*'
			replaceInput.value.value = ''
			replaceInput.value.click()
		}
	}

	const onReplaceFile = async (e: Event) => {
		const input = e.target as HTMLInputElement
		const file = input.files?.[0]
		const item = pendingReplace.value
		pendingReplace.value = null
		if (!file || !item || replacing.value) return
		if (!file.size) return ElMessage.warning('不能上传空文件')
		const project = Number(props.projectId)
		replacing.value = true
		try {
			if (!await confirmShared(item) || project !== Number(props.projectId)) return
			await replaceProjectAsset(project, item.url, file, item.usage_count)
			if (project !== Number(props.projectId)) return
			ElMessage.success(item.status === 'missing' ? '素材已补传' : '素材已替换')
			await onUpdated()
		} catch (err: any) {
			ElMessage.error(formatErrorMessage('替换失败', err))
		} finally {
			replacing.value = false
		}
	}

	// ---- 从 AI 历史导入 ----
	const aiDialogVisible = ref(false)
	const aiLoading = ref(false)
	const aiItems = ref<AiAssetItem[]>([])
	const aiTarget = ref<AssetItem | null>(null)
	const aiKind = ref<'image' | 'music' | 'voice'>('image')
	let aiRequest = 0

	const aiKindOf = (it: AssetItem): 'image' | 'music' | 'voice' => {
		if (isImage(it)) return 'image'
		if (it.kind === 'voice') return 'voice'
		return 'music'
	}

	const openAiDialog = async (it: AssetItem) => {
		const request = ++aiRequest
		aiTarget.value = it
		aiKind.value = aiKindOf(it)
		aiItems.value = []
		aiDialogVisible.value = true
		aiLoading.value = true
		try {
			const rows = await listAiAssetHistory(Number(props.projectId), aiKind.value)
			if (request === aiRequest) aiItems.value = rows
		} catch (e: any) {
			if (request === aiRequest) ElMessage.error(formatErrorMessage('读取 AI 历史失败', e))
		} finally {
			if (request === aiRequest) aiLoading.value = false
		}
	}

	const useAiItem = async (it: AiAssetItem) => {
		const target = aiTarget.value
		if (!target || it.status !== 'ok' || replacing.value) return
		const project = Number(props.projectId)
		replacing.value = true
		try {
			if (!await confirmShared(target) || project !== Number(props.projectId)) return
			await importAiAsset(project, target.url, it.url, target.usage_count)
			if (project !== Number(props.projectId)) return
			ElMessage.success('已从 AI 历史导入')
			await onUpdated()
		} catch (e: any) {
			ElMessage.error(formatErrorMessage('导入失败', e))
		} finally {
			replacing.value = false
		}
	}

	const allItems = computed(() => items.value.filter(it => !!it.url))
	const okCount = computed(() => allItems.value.filter(it => it.status === 'ok').length)
	const missingCount = computed(() => allItems.value.filter(it => it.status === 'missing').length)

	const cats = computed(() => {
		const order = ['all', 'missing', 'background', 'avatar', 'music', 'voice', 'cg', 'cover', 'choice', 'directive', 'market', 'unreferenced']
		return order.map(key => ({
			key,
			label: key === 'all' ? '全部' : labelOf(key),
			count: key === 'all'
				? allItems.value.length
				: key === 'missing' ? missingCount.value : allItems.value.filter(it => it.kind === key).length
		})).filter(c => c.key === 'all' || c.count > 0)
	})

	const filtered = computed(() => {
		const kw = keyword.value.trim().toLowerCase()
		return allItems.value.filter(it => {
			if (cat.value === 'missing' ? it.status !== 'missing' : cat.value !== 'all' && it.kind !== cat.value) return false
			if (!kw) return true
			return String(it.where || '').toLowerCase().includes(kw)
				|| String(it.url || '').toLowerCase().includes(kw)
				|| assetName(it.url).toLowerCase().includes(kw)
		})
	})

	const page = ref(1)
	const pageSize = 36
	const pageCount = computed(() => Math.ceil(filtered.value.length / pageSize))
	const pageItems = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
	watch([cat, keyword, items], () => { page.value = 1 })
	let generation = 0
	const load = async () => {
		const request = ++generation
		stopAudio()
		loadError.value = ''
		if (!props.projectId) {
			items.value = []
			loading.value = false
			return
		}
		loading.value = true
		try {
			const res = await checkProjectAssets(Number(props.projectId))
			if (generation !== request) return
			const list: AssetItem[] = [...(res.items || [])]
			for (const m of res.market_references || []) {
				list.push({
					kind: 'market',
					kind_label: '市场素材',
					where: m.title,
					url: m.file_url,
					status: m.status
				})
			}
			items.value = list
			brokenUrls.value = []
			if (!cats.value.some(c => c.key === cat.value)) cat.value = 'all'
		} catch (e) {
			if (generation !== request) return
			loadError.value = formatErrorMessage('加载素材库失败', e)
			items.value = []
		} finally {
			if (generation === request) loading.value = false
		}
	}

	// 拖到场景设置里的背景/音乐槽位即可直接使用
	const onDragStart = (it: AssetItem, e: DragEvent) => {
		if (!e.dataTransfer || it.status === 'missing') return
		const assetKind = it.asset_kind || (isImage(it) ? 'image' : 'audio')
		e.dataTransfer.setData('application/x-aigc-asset', JSON.stringify({
			url: it.url,
			kind: it.kind,
			asset_kind: assetKind,
			label: it.kind_label
		}))
		e.dataTransfer.setData('text/plain', it.url)
		e.dataTransfer.effectAllowed = 'copy'
	}

	const copyUrl = async (url: string) => {
		const full = fullUrl(url)
		try {
			await navigator.clipboard.writeText(full)
			ElMessage.success('地址已复制')
		} catch (e) {
			ElMessage.warning('复制失败，请手动选择地址')
		}
	}

	const locate = (it: AssetItem) => {
		if (it.scene_id) emit('locate', Number(it.scene_id), it.content_id ?? null)
	}

	onMounted(load)
	watch(() => props.projectId, () => {
		aiRequest++
		pendingReplace.value = aiTarget.value = repairTarget.value = null
		repairOpen.value = aiDialogVisible.value = previewVisible.value = false
		items.value = []
		aiItems.value = []
		keyword.value = ''
		cat.value = props.initialMissing ? 'missing' : 'all'
		void load()
	})
</script>

<style scoped lang="scss" src="./assetLibraryPanel.scss"></style>
