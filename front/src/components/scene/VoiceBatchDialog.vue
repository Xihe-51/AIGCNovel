<template>
	<el-dialog
		v-model="visibleModel"
		title="批量配音"
		width="min(460px, 94vw)"
		append-to-body
		:close-on-click-modal="!running"
		:close-on-press-escape="!running"
		:show-close="!running"
	>
		<div class="voice-batch-hint" aria-live="polite">
			已选 {{ selectedCount }} 条，按当前筛选将处理 <b>{{ preview.queue.length }} 条</b>。
			选择节点和空白台词会自动跳过。
		</div>
		<div class="voice-batch-row">
			<span class="voice-batch-label">音色</span>
			<el-select v-model="voice" size="small" class="voice-batch-select" :disabled="running">
				<el-option
					v-for="v in voiceOptions"
					:key="v.value"
					:label="v.label"
					:value="v.value"
				/>
			</el-select>
		</div>
		<div class="voice-batch-row">
			<span class="voice-batch-label">情绪</span>
			<el-select v-model="emotionFilter" size="small" class="voice-batch-select" :disabled="running">
				<el-option label="全部情绪" value="all" />
				<el-option label="仅未标注情绪" value="none" />
				<el-option v-for="e in emotionOptions" :key="e" :label="`仅 ${e}`" :value="e" />
			</el-select>
		</div>
		<fieldset class="batch-scope" :disabled="running">
			<legend>配音范围</legend>
			<label class="voice-batch-check">
				<input v-model="scope" type="radio" value="missing" name="batch-scope" />
				仅补未配音 <b>{{ preview.missing }} 条</b>
			</label>
			<label class="voice-batch-check">
				<input v-model="scope" type="radio" value="review" name="batch-scope" />
				补未配音，并重配待校对的 {{ preview.review }} 条
				<b>{{ preview.missing + preview.review }} 条</b>
			</label>
			<label class="voice-batch-check">
				<input v-model="scope" type="radio" value="all" name="batch-scope" />
				全部生成，覆盖已有配音 <b>{{ preview.missing + preview.review + preview.voiced }} 条</b>
			</label>
			<div v-if="scope === 'review'" class="batch-note">保留其余 {{ preview.voiced }} 条已有配音。</div>
			<div v-if="scope === 'all'" class="batch-note">将替换 {{ preview.voiced + preview.review }} 条已有配音。</div>
		</fieldset>
		<div class="voice-batch-checks">
			<label class="voice-batch-check">
				<input v-model="useCharacter" type="checkbox" :disabled="running" />
				<span>优先使用角色默认音色（角色未设置时用上面的音色）</span>
			</label>
			<label class="voice-batch-check">
				<input v-model="useEmotion" type="checkbox" :disabled="running" />
				<span>按台词情绪调整语速/音调（生气更快、低声更慢、哭腔更轻）</span>
			</label>
			<label class="voice-batch-check">
				<input v-model="autoTag" type="checkbox" :disabled="running" />
				<span>未标注情绪的台词先自动识别（规则推断，仅补全空白）</span>
			</label>
		</div>
		<div v-if="running" class="voice-batch-progress">
			正在生成 {{ done }} / {{ total }}
			<div class="voice-batch-bar">
				<div class="voice-batch-bar-fill" :style="{ width: percent + '%' }"></div>
			</div>
			<div class="voice-batch-current">{{ current }}</div>
		</div>
		<div v-if="errors.length" class="voice-batch-errors" role="alert">
			请核对以下 {{ errors.length }} 条台词
			<div v-for="(error, i) in errors" :key="i">{{ error }}</div>
		</div>
		<template #footer>
			<el-button :disabled="running" @click="visibleModel = false">关闭</el-button>
			<el-button type="primary" :loading="running" :disabled="running || !preview.queue.length" @click="startRun">
				{{ running ? '生成中…' : '开始生成' }}
			</el-button>
		</template>
	</el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { planVoiceBatch, type VoiceBatchRequest } from '@/composables/scene/useSceneVoiceBatch'

interface BatchItem {
	index: number
	dialogue: any
}

const props = defineProps<{
	visible: boolean
	items: BatchItem[]
	selectedCount: number
	emotionOptions: string[]
	running: boolean
	done: number
	total: number
	current: string
	errors: string[]
}>()

const emit = defineEmits<{
	(e: 'update:visible', value: boolean): void
	(e: 'run', payload: VoiceBatchRequest): void
}>()

const visibleModel = computed({
	get: () => props.visible,
	set: (value: boolean) => emit('update:visible', value),
})

const voiceOptions = [
	{ value: 'BV001_streaming', label: '通用女声 · 童声偏亮' },
	{ value: 'BV002_streaming', label: '通用男声 · 沉稳' },
	{ value: 'BV700_streaming', label: '通用女声 · 知性' },
	{ value: 'BV705_streaming', label: '通用女声 · 活泼' },
	{ value: 'BV701_streaming', label: '通用男声 · 磁性' },
]

const voice = ref('BV001_streaming')
const scope = ref<'missing' | 'review' | 'all'>('missing')
watch(() => props.visible, visible => {
	if (visible) scope.value = 'missing'
})
const useCharacter = ref(true)
const useEmotion = ref(true)
const autoTag = ref(true)
const emotionFilter = ref('all')

const filter = computed(() => ({
	emotionFilter: emotionFilter.value,
	overwrite: scope.value === 'all',
	includeReview: scope.value === 'review',
}))
const plan = computed(() => planVoiceBatch(props.items, filter.value, props.emotionOptions))
// 逐条回填会改变可配音数量，执行期间固定显示提交时的范围。
const submitted = shallowRef<ReturnType<typeof planVoiceBatch>>()
const preview = computed(() => props.running && submitted.value ? submitted.value : plan.value)

const percent = computed(() =>
	props.total ? Math.round(props.done * 100 / props.total) : 0
)

const startRun = () => {
	if (props.running || !plan.value.queue.length) return
	submitted.value = plan.value
	emit('run', {
		...filter.value,
		voice: voice.value,
		useCharacter: useCharacter.value,
		useEmotion: useEmotion.value,
		autoTag: autoTag.value,
		queue: plan.value.queue,
	})
}
</script>

<style src="./voiceDialog.css"></style>

<style scoped>
.batch-scope, .voice-batch-checks {
	display: grid;
	gap: 8px;
}
.batch-scope {
	border: 1px solid var(--mk-border, #d8d2c4);
	border-radius: 8px;
	margin: 12px 0;
	padding: 8px 12px 12px;
}
.batch-scope legend {
	font-size: 12px;
	padding: 0 5px;
}
.batch-scope b {
	margin-left: auto;
	white-space: nowrap;
}
.batch-note, .voice-batch-hint b {
	color: var(--mk-accent-2, #b3462f);
	font-size: 12px;
}
</style>
