<template>
	<el-dialog
		v-model="visibleModel"
		title="素材体检"
		width="min(720px, 94vw)"
		class="custom-dialog"
		:close-on-click-modal="false"
	>
		<div v-if="loading" class="asset-loading">
			<span class="ui-spinner ui-spinner-sm"></span>
			<span>正在核对素材文件…</span>
		</div>
		<p v-else-if="error" role="alert">{{ error }}</p>
		<div v-else-if="result" class="asset-check">
			<div :class="['asset-summary', result.healthy ? 'is-ok' : 'is-warn']">
				<el-icon><CircleCheck v-if="result.healthy" aria-hidden="true" /><TriangleAlert v-else aria-hidden="true" /></el-icon>
				<span v-if="result.healthy">
					已检查 {{ result.ok_count }} 条本地素材，未发现缺失。
				</span>
				<span v-else>
					{{ result.missing_count }} 处项目素材、{{ result.market_missing.length }} 处市场素材不可用。
				</span>
			</div>
			<p v-if="result.external_count" class="asset-tip">另有 {{ result.external_count }} 条外链，未访问远端文件。</p>

			<div v-if="result.missing_count" class="asset-section">
				<div class="asset-section-title">缺失的文件</div>
				<div v-for="(m, i) in result.missing" :key="'m' + i" class="asset-row asset-problem">
					<span class="asset-kind">{{ m.kind_label }}</span>
					<span class="asset-where" :title="m.where">{{ m.where }}</span>
					<span class="asset-url" :title="m.url">{{ m.reason }} · {{ assetName(m.url) }}</span>
					<el-button v-if="m.can_change && m.asset_kind && m.asset_kind !== 'video'"
						size="small" @click="target = m">从库修复</el-button>
				</div>
			</div>

			<div v-if="result.market_references.length" class="asset-section">
				<div class="asset-section-title">
					引用的市场素材（{{ result.market_references.length }} 条）
				</div>
				<div v-for="(r, i) in result.market_references" :key="'r' + i" class="asset-row">
					<span class="asset-kind">{{ r.resource_type }}</span>
					<span class="asset-where">{{ r.title }}</span>
					<span :class="['asset-status', r.status]">
						{{ r.status === 'missing' ? '文件缺失' : (r.status === 'external' ? '外链' : '正常') }}
					</span>
					<span class="asset-count">被引用 {{ r.reference_count }} 次</span>
				</div>
			</div>

			<p v-if="result.missing.some(m => m.can_change && m.key?.startsWith('/static/project/'))"
				class="asset-tip">也可以到创作页的「外观 → 素材」补传项目文件。</p>
			<p v-if="result.market_missing.length" class="asset-tip">缺失的市场素材请在工坊中核对。</p>
		</div>
		<template #footer>
			<button class="dialog-btn cancel" @click="visibleModel = false">关闭</button>
			<button class="dialog-btn confirm" :disabled="loading" @click="runCheck">重新检查</button>
		</template>
	</el-dialog>
	<AssetRelinkDialog v-if="visible && result && target" :target="target" :items="result.items"
		:project-id="projectId" @close="target = null" @updated="runCheck" />
</template>

<script setup lang="ts">
import { CircleCheck, TriangleAlert } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { checkProjectAssets } from '@/api/asset'
import type { AssetCheckResult, AssetItem } from '@/api/asset'
import { assetName } from '@/utils/assetLibrary'
import { useHealthReport } from '@/composables/project/useHealthReport'
import AssetRelinkDialog from '../AssetRelinkDialog.vue'

const props = defineProps<{
	visible: boolean
	projectId: number
}>()

const emit = defineEmits<{
	(e: 'update:visible', value: boolean): void
}>()

const visibleModel = computed({
	get: () => props.visible,
	set: (value: boolean) => emit('update:visible', value),
})

const target = ref<AssetItem | null>(null)
const { loading, error, data: result, run } = useHealthReport<AssetCheckResult>({
	projectId: () => props.projectId,
	fetch: checkProjectAssets,
	errorLabel: '素材体检失败',
})
const runCheck = () => {
	target.value = null
	void run()
}

watch(
	[() => props.visible, () => props.projectId],
	([open]) => {
		if (open) runCheck()
	},
	{ immediate: true },
)
</script>

<style src="./projectDialog.css"></style>

<style scoped lang="scss">
@use '../../views/home/homeVars' as *;

.asset-loading {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 28px 4px;
  color: $w-ink-2;
  font-size: 13px;
}

.asset-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 14px;
  border-radius: $w-r-m;
  font-size: 13px;
  line-height: 1.6;
  margin-bottom: 14px;
}

.asset-summary.is-ok {
  color: var(--mk-sage, #6f9577);
  background: $w-sage-soft;
  border: 1px solid var(--mk-sage-soft-2, #cfe3d4);
}

.asset-summary.is-warn {
  color: $w-gold;
  background: var(--mk-warn-soft, #f9efdc);
  border: 1px solid var(--mk-card-2, #e9dfcb);
}

.asset-section {
  margin-bottom: 14px;
}

.asset-section-title {
  font-size: 12px;
  color: $w-ink-3;
  margin-bottom: 8px;
}

.asset-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid $w-line-2;
  border-radius: $w-r-s;
  background: $w-shell;
  margin-bottom: 6px;
  font-size: 12px;
}

.asset-kind {
  flex-shrink: 0;
  font-size: 10px;
  color: $w-accent-2;
  background: $w-accent-soft;
  border: 1px solid $w-line;
  border-radius: 6px;
  padding: 1px 7px;
}

.asset-where {
  min-width: 0;
  max-width: 200px;
  color: $w-ink;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.asset-url {
  flex: 1;
  min-width: 0;
  color: $w-ink-3;
  font-family: Consolas, Monaco, monospace;
  font-size: 11px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.asset-status {
  flex-shrink: 0;
  font-size: 11px;
  padding: 1px 8px;
  border-radius: $w-r-s;
}

.asset-status.ok { color: var(--mk-sage, #6f9577); background: $w-sage-soft; }
.asset-status.missing { color: $w-danger; background: var(--mk-accent-7, #fbeeeb); }
.asset-status.external { color: $w-ink-3; background: $w-card; }

.asset-count {
  flex-shrink: 0;
  font-size: 11px;
  color: $w-ink-3;
}

.asset-tip {
  margin: 6px 0 0;
  font-size: 11px;
  color: $w-ink-3;
  line-height: 1.6;
}
@media (max-width: 560px) {
  .asset-row { flex-wrap: wrap; }
  .asset-where { flex: 1 1 45%; }
  .asset-problem {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    .asset-where, .asset-url {
      max-width: none;
      white-space: normal;
      overflow-wrap: anywhere;
    }
    .asset-url { grid-column: 1 / -1; }
    .el-button { grid-column: 1 / -1; min-height: 32px; }
  }
}
</style>
