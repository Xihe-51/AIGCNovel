<template>
	<el-dialog
		v-model="visible"
		title="发布向导"
		width="620px"
		append-to-body
		class="publish-wizard"
		@open="onOpen"
	>
		<div v-if="loading" class="pw-state">正在检查作品…</div>
		<div v-else-if="!check" class="pw-state">读取发布检查失败</div>
		<template v-else>
			<div class="pw-head">
				<div class="pw-title">{{ check.title }}</div>
				<div :class="['pw-badge', check.is_public ? 'is-public' : 'is-private']">
					{{ check.is_public ? '已公开' : '未公开' }}
				</div>
			</div>

			<div class="pw-stats">
				<span>{{ check.stats.scene_count }} 场景</span>
				<span>{{ check.stats.node_count }} 节点</span>
				<span>{{ check.stats.branch_count }} 分支</span>
				<span>{{ check.stats.ending_count }} 结局</span>
				<span :class="{ 'is-danger': check.stats.missing_assets > 0 }">
					缺失素材 {{ check.stats.missing_assets }}
				</span>
				<span>可达率 {{ Math.round((check.stats.coverage || 0) * 100) }}%</span>
			</div>

			<div :class="['pw-verdict', check.ready ? 'is-ok' : 'is-blocked']">
				<template v-if="check.ready && check.issues.some(isReview)">结构检查通过。改稿后仍有内容待校对，建议先核对再发布。</template>
				<template v-else-if="check.ready">结构检查通过，可以发布。</template>
				<template v-else-if="missingVariables">剧情条件引用了不存在的变量。请修复并重新检查后再发布。</template>
				<template v-else>还有 {{ check.error_count }} 个错误，修复后再发布更稳妥。</template>
			</div>

			<div v-if="check.issues.length" class="pw-issues">
				<div
					v-for="(it, idx) in check.issues"
					:key="idx"
					:class="['pw-issue', it.level]"
				>
					<span class="pw-issue-tag">{{ it.level === 'error' ? '错误' : '提醒' }}</span>
					<div class="pw-issue-text">
						{{ it.message }}
						<button
							v-if="it.code === 'UNKNOWN_VARIABLE' && it.detail?.scene_id && it.detail?.content_id"
							type="button" class="pw-btn ghost" :disabled="saving"
							@click="locate(it.detail.scene_id, it.detail.content_id)"
						>定位台词</button>
						<details v-if="isReview(it) && it.detail?.items?.length" class="pw-review-items">
							<summary>定位待校对台词{{ it.detail.count > it.detail.items.length ? '（前 ' + it.detail.items.length + ' 条）' : '' }}</summary>
							<button
								v-for="item in it.detail.items" :key="item.content_id"
								type="button" :disabled="saving"
								@click="locate(item.scene_id, item.content_id)"
							>
								{{ item.scene_title || '场景 ' + item.scene_id }} · 第 {{ item.order_num }} 条
								{{ item.languages?.map(translationLabel).join('、') }}
							</button>
						</details>
					</div>
				</div>
			</div>
			<div v-else class="pw-issues-empty">没有发现问题。</div>

			<div v-if="check.is_public" class="pw-share">
				<div class="pw-share-label">分享链接</div>
				<div class="pw-share-row">
					<input class="pw-share-input" :value="shareLink" readonly @focus="selectLink" />
					<button type="button" class="pw-share-btn" @click="copyLink">复制</button>
					<button type="button" class="pw-share-btn ghost" @click="openLink">打开</button>
				</div>
				<div class="pw-share-tip">分享链接只展示已发布版本。再次发布前，草稿修改仅对创作成员可见。取消公开后链接失效。</div>
			</div>

			<!-- 发布记录 / 版本更新 -->
			<div class="pw-release">
				<div class="pw-release-head">
					<span class="pw-release-title">发布记录</span>
					<span class="pw-release-count">{{ releases.length }} 个版本</span>
				</div>
				<div class="pw-release-form">
					<input
						v-model="releaseNotes"
						class="pw-release-input"
						maxlength="500"
						placeholder="更新说明（可选）：例如「新增结局 · 修正错别字」"
					/>
					<button
						type="button"
						class="pw-btn primary"
						:disabled="saving || loading || !check || missingVariables"
						@click="publish('version')"
					>{{ saving ? '处理中…' : '发布新版本' }}</button>
				</div>
				<div v-if="releasesLoading" class="pw-release-empty">加载发布记录…</div>
				<div v-else-if="!releases.length" class="pw-release-empty">
					还没有发布记录。首次发布作品后会记录 v1。
				</div>
				<div v-else class="pw-release-list">
					<div v-for="r in releases" :key="r.release_id" class="pw-release-item">
						<div class="pw-release-row">
							<span class="pw-release-no">v{{ r.release_no }}</span>
							<span v-if="r.is_latest" class="pw-release-latest">最新</span>
							<span class="pw-release-time">{{ formatReleaseTime(r.created_at) }}</span>
							<span class="pw-release-stats">
								{{ r.stats.scene_count }} 场景 · {{ r.stats.content_count }} 节点 · {{ r.stats.branch_count }} 分支
							</span>
							<button
								type="button"
								class="pw-release-rollback"
								:disabled="saving"
								@click="rollbackRelease(r)"
							>回滚</button>
						</div>
						<div class="pw-release-notes">{{ r.notes || '无更新说明' }}</div>
					</div>
				</div>
			</div>
		</template>

		<template #footer>
			<button type="button" class="pw-btn ghost" :disabled="loading || saving" @click="loadCheck">
				{{ loading ? '检查中…' : '重新检查' }}
			</button>
			<span class="pw-footer-spacer"></span>
			<button type="button" class="pw-btn" :disabled="saving" @click="visible = false">关闭</button>
			<button
				v-if="check && check.is_public"
				type="button"
				class="pw-btn danger"
				:disabled="saving || loading"
				@click="unpublish"
			>{{ saving ? '处理中…' : '取消公开' }}</button>
			<button
				v-else
				type="button"
				class="pw-btn primary"
				:disabled="saving || loading || !check || missingVariables"
				@click="publish('project')"
			>{{ saving ? '发布中…' : '发布作品' }}</button>
		</template>
	</el-dialog>
</template>

<script setup lang="ts">
	import { computed, ref } from 'vue'
	import { ElMessage } from 'element-plus'
	import { confirmAction } from '@/utils/confirm'
	import { checkProjectPublish, updateProjectPublish } from '@/api/publish'
	import type { PublishCheck, PublishIssue } from '@/api/publish'
	import { translationLabel } from '@/api/translation'
	import { createProjectRelease, listProjectReleases, rollbackProjectRelease } from '@/api/release'
	import type { ProjectRelease } from '@/api/release'
	import { formatErrorMessage } from '@/utils/errorMessage'

	const props = defineProps<{
		projectId: string | number
		modelValue: boolean
		canPublish?: () => boolean
	}>()

	const emit = defineEmits<{
		(e: 'update:modelValue', value: boolean): void
		(e: 'published', isPublic: boolean): void
		(e: 'rolledback'): void
		(e: 'locate', sceneId: number, contentId: number): void
	}>()

	const visible = computed({
		get: () => props.modelValue,
		set: (v: boolean) => emit('update:modelValue', v),
	})

	const check = ref<PublishCheck | null>(null)
	const loading = ref(false)
	const saving = ref(false)
	const releases = ref<ProjectRelease[]>([])
	const releasesLoading = ref(false)
	const releaseNotes = ref('')
	const missingVariables = computed(() => check.value?.issues.some(it => it.code === 'UNKNOWN_VARIABLE'))
	const isReview = (issue: PublishIssue) => issue.code === 'STALE_VOICE' || issue.code === 'STALE_TRANSLATION'

	const locate = (sceneId: number, contentId: number) => {
		visible.value = false
		emit('locate', sceneId, contentId)
	}

	const shareLink = computed(() => {
		if (!check.value) return ''
		return window.location.origin + (check.value.share_path || `/view/${props.projectId}?release=1`)
	})

	let checkRequest = 0
	const loadCheck = async () => {
		if (!props.projectId) return
		const request = ++checkRequest
		loading.value = true
		try {
			const result = await checkProjectPublish(Number(props.projectId))
			// 向导关闭后重新打开时，前一次检查不能再触发发布或覆盖新结果。
			if (request !== checkRequest) return
			check.value = result
			return check.value
		} catch (e: any) {
			if (request !== checkRequest) return
			check.value = null
			ElMessage.error(formatErrorMessage('发布检查失败', e))
		} finally {
			if (request === checkRequest) loading.value = false
		}
	}

	const loadReleases = async () => {
		if (!props.projectId) return
		releasesLoading.value = true
		try {
			releases.value = await listProjectReleases(Number(props.projectId))
		} catch {
			releases.value = []
		} finally {
			releasesLoading.value = false
		}
	}

	const onOpen = () => {
		loadCheck()
		loadReleases()
	}

	const recordRelease = async (notes: string) => {
		const release = await createProjectRelease(Number(props.projectId), notes)
		releaseNotes.value = ''
		await loadReleases()
		return release
	}

	const formatReleaseTime = (iso: string | null) => {
		if (!iso) return ''
		try {
			return new Date(iso).toLocaleString()
		} catch {
			return iso
		}
	}

	const stillReady = () => {
		if (!props.canPublish || props.canPublish()) return true
		ElMessage.warning('编辑内容已变化，请先保存后重新检查')
		visible.value = false
		return false
	}

	const rollbackRelease = async (release: ProjectRelease) => {
		const confirmed = await confirmAction(
			`回滚会用 v${release.release_no} 的剧本快照覆盖当前剧本（${release.stats.scene_count} 场景 / ${release.stats.content_count} 节点），操作前会自动备份。${release.legacy ? '旧版快照只记录了场景、台词、分支和结局。' : '作品设置、角色、立绘配置和译文等也将一起恢复。'}素材文件只保留引用。公开作品会新增一条发布记录并切换玩家版本，下架作品仍保持下架。是否继续？`,
			{ title: '回滚版本', confirmButtonText: '回滚' }
		)
		if (!confirmed) return
		saving.value = true
		try {
			await rollbackProjectRelease(Number(props.projectId), release.release_id)
			ElMessage.success(`已回滚到 v${release.release_no}`)
			emit('rolledback')
			await Promise.all([loadCheck(), loadReleases()])
		} catch (e: any) {
			ElMessage.error(formatErrorMessage('回滚失败', e))
		} finally {
			saving.value = false
		}
	}

	const publish = async (mode: 'project' | 'version') => {
		if (!check.value || loading.value || saving.value || !stillReady()) return
		saving.value = true
		try {
			// 两个发布入口都重新读取体检结果，避免用打开向导时的旧状态跳过校对提醒。
			const current = await loadCheck()
			if (!current || !visible.value || current.project_id !== Number(props.projectId)) return
			if (missingVariables.value) {
				ElMessage.warning('请先修复不存在的变量，再重新检查')
				return
			}
			const force = !current.ready
			const reminders = current.issues.filter(isReview).map(issue => issue.message.replace(/。?$/, '。'))
			if (force || reminders.length || mode === 'version') {
				const message = [
					force ? `还有 ${current.error_count} 个错误，强制发布后玩家可能遇到问题。` : '',
					...reminders,
					mode === 'version' ? '将保存当前剧本快照并作为新版本发布，是否继续？' : '是否继续发布作品？',
				].filter(Boolean).join(' ')
				const confirmed = await confirmAction(message, {
					title: force ? '强制发布' : mode === 'version' ? '发布新版本' : '发布作品',
					confirmButtonText: force || reminders.length ? '仍然发布' : '发布',
					cancelButtonText: force ? '返回修复' : reminders.length ? '返回校对' : '取消',
				})
				if (!confirmed) return
			}
			if (!visible.value || current !== check.value || current.project_id !== Number(props.projectId) || !stillReady()) return
			if (mode === 'version') {
				const release = await recordRelease(releaseNotes.value)
				current.is_public = true
				emit('published', true)
				ElMessage.success(`已发布 v${release.release_no}`)
				return
			}
			const res = await updateProjectPublish(Number(props.projectId), true, force, releaseNotes.value)
			if (res.check) check.value = res.check
			else current.is_public = true
			emit('published', true)
			ElMessage.success('发布成功，分享链接已生成')
			releaseNotes.value = ''
			await loadReleases()
		} catch (e: any) {
			const data = e?.response?.data
			if (e?.response?.status === 409 && data?.data) {
				check.value = data.data
				ElMessage.warning(data.message || '请先修复发布检查中的错误')
			} else {
				ElMessage.error(formatErrorMessage('发布失败', e))
			}
		} finally {
			saving.value = false
		}
	}

	const unpublish = async () => {
		const confirmed = await confirmAction('取消公开后，分享链接将无法访问，作品会从广场下架。', {
			title: '取消公开',
			confirmButtonText: '取消公开',
			cancelButtonText: '保持发布',
		})
		if (!confirmed) return
		saving.value = true
		try {
			await updateProjectPublish(Number(props.projectId), false)
			if (check.value) check.value.is_public = false
			emit('published', false)
			ElMessage.success('已取消公开')
		} catch (e: any) {
			ElMessage.error(formatErrorMessage('操作失败', e))
		} finally {
			saving.value = false
		}
	}

	const selectLink = (e: Event) => {
		(e.target as HTMLInputElement).select()
	}

	const copyLink = async () => {
		const link = shareLink.value
		if (!link) return
		try {
			await navigator.clipboard.writeText(link)
			ElMessage.success('链接已复制')
		} catch {
			const input = document.createElement('input')
			input.value = link
			document.body.appendChild(input)
			input.select()
			document.execCommand('copy')
			document.body.removeChild(input)
			ElMessage.success('链接已复制')
		}
	}

	const openLink = () => {
		if (shareLink.value) window.open(shareLink.value, '_blank')
	}
</script>

<style scoped lang="scss" src="./publishWizard.scss"></style>
