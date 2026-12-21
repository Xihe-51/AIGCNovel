<template>
	<el-dialog
		v-model="visible"
		title="导入小说 / 文本剧本"
		width="780px"
		append-to-body
		class="compiler-dialog"
		@closed="resetAll"
	>
		<div class="cp-intro">
			支持 TXT / Markdown。编译器会识别章节、场景、对白与旁白，把内容追加到当前项目，并保留源文件行号与诊断信息。
		</div>

		<div class="cp-toolbar">
			<button type="button" class="cp-file-btn" :disabled="applying" @click="pickFile">选择文件</button>
			<input ref="fileInput" type="file" accept=".txt,.md,.markdown,.text" class="cp-file-input" @change="onFileChange" />
			<button type="button" class="cp-file-btn is-ghost" :disabled="applying" @click="toggleHistory">
				历史导入{{ historyList.length ? '（' + historyList.length + '）' : '' }}
			</button>
			<span class="cp-filename">{{ filename || '未选择文件，可直接粘贴文本' }}<template v-if="filename && detectedEncoding"> · {{ detectedEncoding.toUpperCase() }}</template></span>
			<span class="cp-count">{{ text.length }} 字</span>
		</div>

		<el-input
			v-model="text"
			type="textarea"
			:rows="10"
			:disabled="applying"
			resize="vertical"
			placeholder="粘贴小说或剧本正文，例如：&#10;# 第一章 雨夜&#10;雨下得很大。&#10;【李暮尘】王医生，我真的没病。&#10;王医生：你在精神病院里说自己没病，你看我信吗？"
			@input="onTextChanged"
		/>

		<div class="cp-options">
			<el-checkbox v-model="createChapters">按标题创建章节分组</el-checkbox>
			<el-checkbox v-model="createCharacters">自动创建缺失角色占位</el-checkbox>
			<span class="cp-option-note">不会自动创建分支或变量，只给建议</span>
		</div>

		<div class="cp-actions">
			<el-button :loading="previewing" :disabled="!text.trim() || applying" @click="runPreview">解析预览</el-button>
			<el-button type="primary" :loading="applying" :disabled="!text.trim() || previewing || !preview" @click="runApply">
				写入项目
			</el-button>
			<span v-if="applied" class="cp-applied">已写入 {{ applied.created.scenes }} 个场景 / {{ applied.created.nodes }} 条内容</span>
		</div>

		<div v-if="historyOpen" class="cp-history">
			<div class="cp-history-head">
				最近导入记录
				<span v-if="historyLoading" class="cp-history-loading">加载中…</span>
			</div>
			<div v-if="!historyLoading && !historyList.length" class="cp-note">暂无导入记录。</div>
			<div
				v-for="item in historyList"
				:key="item.source_id"
				:class="['cp-history-item', { 'is-active': historyDetail?.source_id === item.source_id }]"
				@click="loadHistory(item)"
			>
				<span class="cp-history-name">{{ item.filename || '未命名文件' }}</span>
				<span class="cp-history-meta">{{ formatTime(item.created_at) }} · {{ item.diagnostic_count }} 条诊断</span>
			</div>

			<div v-if="historyDetail" class="cp-history-detail">
				<div class="cp-history-detail-head">
					<span class="cp-history-detail-title">{{ historyDetail.filename || '未命名文件' }}</span>
					<span class="cp-history-meta">
						{{ formatTime(historyDetail.created_at) }}
						<template v-if="historyDetail.compile.stats"> · {{ historyDetail.compile.stats.node_count }} 条内容 / {{ historyDetail.compile.stats.scene_count }} 个场景</template>
					</span>
				</div>
				<div class="cp-history-actions">
					<button type="button" class="cp-file-btn" @click="useHistorySource">载入原文</button>
					<button type="button" class="cp-file-btn" :disabled="!historyNodes.length" @click="locateHistoryFirst">定位首条内容</button>
				</div>

				<section v-if="historyDiagnostics.length" class="cp-section">
					<h4 class="cp-section-title">当时的编译诊断（{{ historyDiagnostics.length }}）</h4>
					<div
						v-for="(d, i) in historyDiagnostics"
						:key="i"
						:class="['cp-diagnostic', 'is-' + d.level]"
					>
						<span class="cp-diag-tag">{{ levelLabel(d.level) }}</span>
						<span v-if="d.line" class="cp-diag-line">L{{ d.line }}</span>
						<span class="cp-diag-text">{{ d.message }}</span>
					</div>
				</section>

				<section v-if="historyNodes.length" class="cp-section">
					<h4 class="cp-section-title">导入节点（点击定位）</h4>
					<div
						v-for="node in historyNodes.slice(0, 40)"
						:key="node.content_id"
						class="cp-history-node"
						@click="emitLocate(node.scene_id, node.content_id)"
					>
						<span class="cp-diag-line">L{{ node.line }}</span>
						<span class="cp-node-kind">{{ node.content_type }}</span>
						<span class="cp-node-text">{{ node.speaker ? node.speaker + '：' : '' }}{{ node.text }}</span>
					</div>
					<div v-if="historyNodes.length > 40" class="cp-note">仅展示前 40 条，共 {{ historyNodes.length }} 条。</div>
				</section>
			</div>
		</div>

		<div v-if="preview || applied" class="cp-result">
			<div class="cp-stats">
				<div v-for="card in statCards" :key="card.label" class="cp-stat">
					<span class="cp-stat-num">{{ card.value }}</span>
					<span class="cp-stat-label">{{ card.label }}</span>
				</div>
			</div>

			<div v-if="regressionSummary" class="cp-regression">
				编译后回归：节点覆盖 {{ regressionSummary.node_pct }}%，结局 {{ regressionSummary.ending_reached }}/{{ regressionSummary.ending_total }}，死路 {{ regressionSummary.dead_end_count }}
			</div>

			<section v-if="diagnostics.length" class="cp-section">
				<h4 class="cp-section-title">编译诊断（{{ diagnostics.length }}）</h4>
				<div
					v-for="(d, i) in diagnostics"
					:key="i"
					:class="['cp-diagnostic', 'is-' + d.level]"
				>
					<span class="cp-diag-tag">{{ levelLabel(d.level) }}</span>
					<span v-if="d.line" class="cp-diag-line">L{{ d.line }}</span>
					<span class="cp-diag-text">{{ d.message }}</span>
				</div>
			</section>

			<section v-if="branchSuggestions.length || variableSuggestions.length" class="cp-section">
				<h4 class="cp-section-title">互动化建议（默认不写入）</h4>
				<div v-for="(b, i) in branchSuggestions" :key="'b' + i" class="cp-suggestion">
					<span class="cp-sug-tag">分支</span>
					<span class="cp-diag-line">L{{ b.line }}</span>
					<span>{{ b.scene_title }}：{{ b.preview }}</span>
				</div>
				<div v-for="(v, i) in variableSuggestions" :key="'v' + i" class="cp-suggestion">
					<span class="cp-sug-tag is-var">变量</span>
					<span class="cp-diag-line">L{{ v.line }}</span>
					<span>建议「{{ v.name }}」：{{ v.reason }}</span>
				</div>
			</section>

			<section class="cp-section">
				<h4 class="cp-section-title">
					结构预览
					<template v-if="applied">（已写入，可定位首条内容）</template>
				</h4>
				<div v-for="(chapter, ci) in chapters" :key="ci" class="cp-chapter">
					<div class="cp-chapter-head">
						<span class="cp-chapter-title">{{ chapter.title }}</span>
						<span class="cp-chapter-meta">{{ chapter.scene_count }} 场景 / {{ chapter.node_count }} 条</span>
					</div>
					<div v-for="(scene, si) in chapter.scenes" :key="si" class="cp-scene">
						<div class="cp-scene-head">
							<span class="cp-scene-title">{{ scene.title }}</span>
							<span class="cp-scene-meta">
								<template v-if="scene.line">L{{ scene.line }} · </template>{{ scene.node_count }} 条
							</span>
						</div>
						<div v-for="(node, ni) in scene.preview" :key="ni" class="cp-node">
							<span class="cp-node-kind">{{ compileNodeKindLabel(node.kind) }}</span>
							<span v-if="node.speaker" class="cp-node-speaker">{{ node.speaker }}</span>
							<span class="cp-node-text">{{ node.text }}</span>
							<span v-if="node.labels?.length" class="cp-node-labels">#{{ node.labels.join(' #') }}</span>
							<span v-if="node.has_jump" class="cp-node-labels"><CornerDownRight :size="13" aria-hidden="true" /> 跳转</span>
						</div>
						<div v-if="scene.node_count > scene.preview.length" class="cp-node-more">
							还有 {{ scene.node_count - scene.preview.length }} 条未展示…
						</div>
					</div>
				</div>
				<div v-if="structureTruncated" class="cp-note">结构预览已截断（最多展示 40 章 / 每章 20 个场景）；写入时会处理全部内容。</div>
			</section>
		</div>

		<template #footer>
			<el-button @click="visible = false">关闭</el-button>
			<el-button v-if="applied && applied.first" type="primary" plain @click="locateFirst">定位首条导入内容</el-button>
		</template>
	</el-dialog>
</template>

<script setup lang="ts">
	import { CornerDownRight } from '@lucide/vue'
	import { computed, ref, watch } from 'vue'
	import { ElMessage } from 'element-plus'
	import { confirmAction } from '@/utils/confirm'
	import {
		applyStoryCompile,
		getCompileSource,
		listCompileSources,
		previewStoryCompile,
		type CompileApplied,
		type CompilePreview,
		type CompileSourceDetail,
		type CompileSourceSummary,
	} from '@/api/storyCompiler'
	import { getStoryRegression, type RegressionSummary } from '@/api/patrol'
	import { decodeTextBuffer } from '@/utils/textEncoding'
	import {
		buildCompileStatCards,
		compileNodeKindLabel,
		detectCompileFormat,
		diagnosticLevelLabel,
		formatCompileTime,
	} from '@/utils/storyCompiler'
	import { formatErrorMessage } from '@/utils/errorMessage'

	const props = defineProps<{
		modelValue: boolean
		projectId: string | number
	}>()

	const emit = defineEmits<{
		(e: 'update:modelValue', value: boolean): void
		(e: 'applied', payload: { sceneId: number; contentId: number | null }): void
		(e: 'locate', payload: { sceneId: number; contentId: number | null }): void
	}>()

	const visible = computed({
		get: () => props.modelValue,
		set: (value: boolean) => emit('update:modelValue', value),
	})

	const fileInput = ref<HTMLInputElement | null>(null)
	const filename = ref('')
	const detectedEncoding = ref('')
	const text = ref('')
	const createChapters = ref(true)
	const createCharacters = ref(true)

	const previewing = ref(false)
	const applying = ref(false)
	let previewSeq = 0
	const preview = ref<CompilePreview | null>(null)
	const applied = ref<CompileApplied | null>(null)
	const regressionSummary = ref<RegressionSummary | null>(null)

	// 历史导入：重新打开过去的编译诊断与 source map
	const historyOpen = ref(false)
	const historyLoading = ref(false)
	const historyList = ref<CompileSourceSummary[]>([])
	const historyDetail = ref<CompileSourceDetail | null>(null)
	let historySeq = 0

	const current = computed(() => applied.value || preview.value)
	const diagnostics = computed(() => current.value?.diagnostics || [])
	const branchSuggestions = computed(() => current.value?.branch_suggestions || [])
	const variableSuggestions = computed(() => current.value?.variable_suggestions || [])
	const chapters = computed(() => preview.value?.structure.chapters ?? [])
	const structureTruncated = computed(() => preview.value?.structure.truncated ?? false)

	const statCards = computed(() => buildCompileStatCards(current.value?.stats))

	const levelLabel = diagnosticLevelLabel

	const pickFile = () => fileInput.value?.click()

	const onFileChange = async (event: Event) => {
		const input = event.target as HTMLInputElement
		const file = input.files?.[0]
		if (!file) return
		if (file.size > 5 * 1024 * 1024) {
			ElMessage.warning('文件超过 5MB，请拆分后再导入')
			return
		}
		try {
			const buffer = await file.arrayBuffer()
			const decoded = decodeTextBuffer(buffer)
			text.value = decoded.text
			detectedEncoding.value = decoded.encoding
			filename.value = file.name
			preview.value = null
			applied.value = null
			regressionSummary.value = null
			if (decoded.encoding !== 'utf-8') {
				ElMessage.info(`检测到 ${decoded.encoding.toUpperCase()} 编码，已自动转换`)
			}
		} catch (e) {
			ElMessage.error('读取文件失败')
		}
		input.value = ''
	}

	const onTextChanged = () => {
		previewSeq += 1
		previewing.value = false
		preview.value = null
		applied.value = null
		regressionSummary.value = null
	}

	const buildPayload = () => ({
		text: text.value,
		filename: filename.value || undefined,
		format: detectCompileFormat(filename.value),
		create_characters: createCharacters.value,
		create_chapters: createChapters.value,
	})

	const runPreview = async () => {
		if (!text.value.trim() || previewing.value) return
		previewing.value = true
		applied.value = null
		const seq = ++previewSeq
		const snapshot = text.value
		try {
			const result = await previewStoryCompile(Number(props.projectId), buildPayload())
			// 文本在请求期间被修改时丢弃旧结果，避免预览与输入不一致
			if (seq !== previewSeq || snapshot !== text.value) return
			preview.value = result
		} catch (e: any) {
			if (seq !== previewSeq) return
			preview.value = null
			ElMessage.error(formatErrorMessage('解析失败', e))
		} finally {
			if (seq === previewSeq) previewing.value = false
		}
	}

	const runApply = async () => {
		if (!text.value.trim() || applying.value) return
		const stats = preview.value?.stats
		if (!stats) {
			ElMessage.warning('请先解析预览，确认结构后再写入')
			return
		}
		const confirmed = await confirmAction(
			`将向项目追加 ${stats.scene_count} 个场景、${stats.node_count} 条内容` +
			(createCharacters.value && stats.character_unknown ? `，并创建 ${stats.character_unknown} 个角色占位` : '') +
			'。写入后可在创作页继续编辑。',
			{ title: '写入项目', confirmButtonText: '写入' }
		)
		if (!confirmed) return
		applying.value = true
		try {
			const result = await applyStoryCompile(Number(props.projectId), buildPayload())
			// 即使弹窗在写入期间被关闭，也要通知父级刷新场景列表
			emit('applied', {
				sceneId: result.first?.scene_id || 0,
				contentId: result.first?.content_id ?? null,
			})
			if (props.modelValue) {
				applied.value = result
				ElMessage.success(`已写入 ${result.created.scenes} 个场景、${result.created.nodes} 条内容`)
				runRegression()
			}
		} catch (e: any) {
			if (e === 'cancel' || e === 'close') return
			ElMessage.error(formatErrorMessage('写入失败', e))
		} finally {
			applying.value = false
		}
	}

	const runRegression = async () => {
		try {
			const result = await getStoryRegression(Number(props.projectId))
			regressionSummary.value = result.summary
		} catch (e) {
			regressionSummary.value = null
		}
	}

	// ---- 历史导入 ----
	const formatTime = formatCompileTime

	const loadHistoryList = async () => {
		if (!props.projectId || historyLoading.value) return
		historyLoading.value = true
		try {
			historyList.value = await listCompileSources(Number(props.projectId))
		} catch (e) {
			historyList.value = []
		} finally {
			historyLoading.value = false
		}
	}

	const toggleHistory = () => {
		historyOpen.value = !historyOpen.value
		if (historyOpen.value) loadHistoryList()
	}

	const loadHistory = async (item: CompileSourceSummary) => {
		const seq = ++historySeq
		try {
			const detail = await getCompileSource(item.source_id)
			if (seq !== historySeq) return
			historyDetail.value = detail
			historyOpen.value = true
		} catch (e: any) {
			if (seq !== historySeq) return
			ElMessage.error(formatErrorMessage('读取历史编译失败', e))
		}
	}

	const historyDiagnostics = computed(() => historyDetail.value?.compile.diagnostics || [])
	const historyNodes = computed(() => historyDetail.value?.compile.source_map?.nodes || [])

	const useHistorySource = () => {
		if (!historyDetail.value) return
		text.value = historyDetail.value.content || ''
		filename.value = historyDetail.value.filename || ''
		preview.value = null
		applied.value = null
		regressionSummary.value = null
		ElMessage.success('已载入历史原文，可重新解析预览')
	}

	const emitLocate = (sceneId?: number | null, contentId?: number | null) => {
		if (!sceneId) return
		emit('locate', { sceneId: Number(sceneId), contentId: contentId ?? null })
		visible.value = false
	}

	const locateHistoryFirst = () => {
		const first = historyNodes.value[0]
		if (!first) return
		emitLocate(first.scene_id, first.content_id)
	}

	watch(
		() => props.modelValue,
		(open) => {
			if (open) {
				historyDetail.value = null
				loadHistoryList()
			} else {
				historyOpen.value = false
			}
		}
	)

	const locateFirst = () => {
		if (!applied.value?.first) return
		emit('applied', {
			sceneId: applied.value.first.scene_id,
			contentId: applied.value.first.content_id,
		})
		visible.value = false
	}

	const resetAll = () => {
		previewSeq += 1
		historySeq += 1
		filename.value = ''
		text.value = ''
		preview.value = null
		applied.value = null
		regressionSummary.value = null
		historyOpen.value = false
		historyDetail.value = null
		previewing.value = false
		applying.value = false
	}
</script>

<style scoped lang="scss" src="./storyCompilerDialog.scss"></style>
