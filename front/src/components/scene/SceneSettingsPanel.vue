<template>
	<el-form :model="scene" size="small" class="scene-form">
		<section v-if="conflicts.length" ref="conflictPanel" class="settings-conflicts" aria-label="场景设置冲突">
			<div class="conflict-heading" role="status">
				<GitCompareArrows :size="16" aria-hidden="true" />有 {{ conflicts.length }} 项设置需要确认
			</div>
			<p>其他窗口也改了这些设置。自动保存已暂停，全部确认后恢复。</p>
			<div v-for="item in conflicts" :key="item.key" class="conflict-item" role="group"
				:aria-label="fieldNames[item.key]">
				<strong>{{ fieldNames[item.key] }}</strong>
				<dl>
					<dt>我的修改</dt><dd>{{ describeSetting(item.key, item.local) }}</dd>
					<dt>服务器</dt><dd>{{ describeSetting(item.key, item.remote) }}</dd>
				</dl>
				<div class="conflict-actions">
					<button type="button" @click="emit('resolve-conflict', item.key, 'remote')">采用服务器版本</button>
					<button type="button" @click="emit('resolve-conflict', item.key, 'local')">保留我的修改</button>
				</div>
			</div>
		</section>
		<div class="field-block">
			<div class="field-label">场景标题</div>
			<el-input v-model="scene.title" placeholder="例如：雨夜相遇" />
		</div>

		<div class="field-block">
			<div class="field-label">场景描述</div>
			<el-input
				v-model="scene.description"
				type="textarea"
				placeholder="一句话说明这个场景要发生什么"
				:rows="3"
				resize="none"
			/>
		</div>

		<div class="field-block">
			<div class="field-label">场景标题 / 描述译文</div>
			<div class="dlg-translation-bar">
				<el-button
					size="small"
					plain
					:disabled="!scene.scene_id"
					title="翻译场景标题与描述"
					@click="emit('open-scene-translation')"
				>
					场景译文
					<span v-if="sceneTranslationCount" class="dlg-translation-count">{{ sceneTranslationCount }}</span>
				</el-button>
				<span
					v-for="lang in translatedSceneLanguages"
					:key="lang.code"
					class="dlg-translation-tag"
				>{{ lang.label }}</span>
			</div>
		</div>

		<div class="field-block">
			<div class="field-label">播放条件（剧情锁）</div>
			<div class="scene-lock">
				<div v-if="sceneLockItems.length > 1" class="scene-lock-mode">
					<span class="scene-lock-mode-label">条件关系</span>
					<el-radio-group
						:model-value="sceneLockMode"
						size="small"
						@update:model-value="emit('update:sceneLockMode', $event)"
					>
						<el-radio-button value="and">全部满足</el-radio-button>
						<el-radio-button value="or">任一满足</el-radio-button>
					</el-radio-group>
				</div>
				<div
					v-for="(c, ci) in sceneLockItems"
					:key="ci"
					class="scene-lock-row"
				>
					<el-select
						v-model="c.variable"
						size="small"
						clearable
						placeholder="变量"
						class="condition-var"
					>
						<el-option
							v-for="v in variables"
							:key="v.variable_id"
							:label="v.label"
							:value="v.name"
						></el-option>
					</el-select>
					<el-select
						v-model="c.op"
						size="small"
						class="condition-op"
						:disabled="!c.variable"
					>
						<el-option label="≥" value=">=" />
						<el-option label=">" value=">" />
						<el-option label="≤" value="<=" />
						<el-option label="<" value="<" />
						<el-option label="=" value="==" />
						<el-option label="≠" value="!=" />
					</el-select>
					<el-input-number
						v-model="c.value"
						size="small"
						:step="1"
						:disabled="!c.variable"
						class="condition-value"
					/>
					<el-button
						size="small"
						type="danger"
						plain
						:icon="Trash2"
						aria-label="删除场景条件"
						@click="emit('remove-lock-condition', ci)"
					/>
				</div>
				<div class="scene-lock-actions">
					<el-button size="small" :icon="Plus" @click="emit('add-lock-condition')">添加条件</el-button>
					<span class="condition-tip">条件不满足时，顺序播放会跳过该场景</span>
				</div>
			</div>
		</div>

		<div class="field-block">
			<div class="field-label">
				背景图片
				<button type="button" class="field-asset-btn" @click="emit('open-asset-picker', 'image')">素材库</button>
			</div>
			<div
				class="scene-drop-zone"
				:class="{ 'is-drop-over': dragOverBg }"
				@dragover.prevent="emit('update:dragOverBg', true)"
				@dragleave="emit('update:dragOverBg', false)"
				@drop.prevent="emit('background-drop', $event)"
			>
				<div v-if="scene.background_url" class="bg-card">
					<img v-if="!settingsBgFailed" :src="baseUrl + scene.background_url" alt="背景预览" @error="emit('update:settingsBgFailed', true)" />
					<div v-else class="bg-card-missing">图片文件已丢失</div>
					<el-upload
						class="bg-card-upload"
						action="#"
						:http-request="uploadBackground"
						accept="image/*"
						:show-file-list="false">
						<button type="button" class="bg-card-btn">更换</button>
					</el-upload>
				</div>
				<el-upload
					v-else
					class="bg-empty-upload"
					action="#"
					:http-request="uploadBackground"
					accept="image/*"
					:show-file-list="false">
					<button type="button" class="bg-empty">
						<span class="bg-empty-icon"><ImagePlus :size="17" aria-hidden="true" /></span>
						<span>上传背景图</span>
					</button>
				</el-upload>
			</div>
		</div>

		<div class="field-block">
			<div class="field-label">
				背景音乐
				<button type="button" class="field-asset-btn" @click="emit('open-asset-picker', 'audio')">素材库</button>
			</div>
			<div
				class="scene-drop-zone"
				:class="{ 'is-drop-over': dragOverMusic }"
				@dragover.prevent="emit('update:dragOverMusic', true)"
				@dragleave="emit('update:dragOverMusic', false)"
				@drop.prevent="emit('music-drop', $event)"
			>
				<div v-if="scene.music_url" class="music-card">
					<button type="button" class="music-play" :aria-label="musicPlaying ? '暂停音乐' : '播放音乐'" @click="emit('toggle-music')">
						<component :is="musicPlaying ? Pause : Play" :size="15" aria-hidden="true" />
					</button>
					<div class="music-main">
						<input
							class="music-progress"
							type="range"
							min="0"
							:max="musicDuration || 0"
							step="0.1"
							:value="musicProgress"
							@input="emit('seek-music', $event)"
						/>
						<div class="music-time">{{ formatClock(musicProgress) }} / {{ formatClock(musicDuration) }}</div>
					</div>
					<el-upload
						class="music-replace"
						action="#"
						:http-request="uploadMusic"
						accept="audio/*"
						:show-file-list="false">
						<button type="button" class="music-link">更换</button>
					</el-upload>
					<audio
						ref="settingsAudio"
						:src="baseUrl + scene.music_url"
						loop
						preload="metadata"
						@timeupdate="emit('music-time')"
						@loadedmetadata="emit('music-meta')"
						@ended="emit('music-ended')">
					</audio>
				</div>
				<el-upload
					v-else
					class="bg-empty-upload"
					action="#"
					:http-request="uploadMusic"
					accept="audio/*"
					:show-file-list="false">
					<button type="button" class="bg-empty">
						<span class="bg-empty-icon"><Music2 :size="17" aria-hidden="true" /></span>
						<span>上传背景音乐</span>
					</button>
				</el-upload>
			</div>
		</div>

		<button v-if="conflicts.length" type="button" class="save-scene-btn"
			@click="conflictPanel?.scrollIntoView({ block: 'nearest' })">查看待确认设置</button>
		<button v-else type="button" class="save-scene-btn" :disabled="sceneSaving || !sceneReady" @click="emit('save')">
			{{ sceneSaving ? '保存中…' : '保存场景设置' }}
		</button>
		<div v-if="!conflicts.length" :class="['scene-save-state', { 'is-dirty': sceneDirty }]">
			{{ !sceneReady ? '场景设置加载中…' : (sceneSaving ? '正在保存场景设置…' : (sceneDirty ? '场景设置有未保存改动，离开会自动保存' : '场景设置已保存')) }}
		</div>
	</el-form>
</template>

<script setup>
import { GitCompareArrows, ImagePlus, Music2, Pause, Play, Plus, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { formatClock } from '@/composables/scene/useSceneAudio'
import { describeSceneLock } from '@/composables/scene/useSceneLock'

const props = defineProps({
	scene: { type: Object, required: true },
	conflicts: { type: Array, default: () => [] },
	variables: { type: Array, default: () => [] },
	baseUrl: { type: String, default: '' },
	sceneLockMode: { type: String, default: 'and' },
	sceneLockItems: { type: Array, default: () => [] },
	sceneTranslationCount: { type: Number, default: 0 },
	translatedSceneLanguages: { type: Array, default: () => [] },
	dragOverBg: { type: Boolean, default: false },
	dragOverMusic: { type: Boolean, default: false },
	settingsBgFailed: { type: Boolean, default: false },
	musicPlaying: { type: Boolean, default: false },
	musicProgress: { type: Number, default: 0 },
	musicDuration: { type: Number, default: 0 },
	sceneSaving: { type: Boolean, default: false },
	sceneReady: { type: Boolean, default: false },
	sceneDirty: { type: Boolean, default: false }
})

const emit = defineEmits([
	'resolve-conflict',
	'update:sceneLockMode',
	'update:dragOverBg',
	'update:dragOverMusic',
	'update:settingsBgFailed',
	'open-scene-translation',
	'add-lock-condition',
	'remove-lock-condition',
	'open-asset-picker',
	'background-drop',
	'music-drop',
	'background-upload',
	'music-upload',
	'toggle-music',
	'seek-music',
	'music-time',
	'music-meta',
	'music-ended',
	'save'
])

const settingsAudio = ref(null)
const conflictPanel = ref(null)
const fieldNames = {
	title: '场景标题', description: '场景描述', background_url: '背景图', music_url: '背景音乐', lock: '剧情锁',
}
const labels = computed(() => new Map(props.variables.map(v => [v.name, v.label || v.name])))
const describeSetting = (key, value) => key === 'lock'
	? describeSceneLock(value, labels.value) || '无条件'
	: value || '（空）'

const uploadBackground = (options) => new Promise((resolve, reject) => {
	emit('background-upload', { ...options, onSuccess: resolve, onError: reject })
})

const uploadMusic = (options) => new Promise((resolve, reject) => {
	emit('music-upload', { ...options, onSuccess: resolve, onError: reject })
})

defineExpose({ settingsAudio })
</script>

<style scoped src="./sceneSettingsPanel.css"></style>
