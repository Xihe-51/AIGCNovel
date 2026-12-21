<template>
	<el-dialog
		v-model="visibleModel"
		title="素材体检"
		width="720px"
		class="custom-dialog"
		:close-on-click-modal="false"
	>
		<div v-if="loading" class="asset-loading">
			<span class="ui-spinner ui-spinner-sm"></span>
			<span>正在核对素材文件…</span>
		</div>
		<div v-else-if="result" class="asset-check">
			<div :class="['asset-summary', result.healthy ? 'is-ok' : 'is-warn']">
				<el-icon><TriangleAlert aria-hidden="true" /></el-icon>
				<span v-if="result.healthy">
					素材全部就位：共 {{ result.total }} 条素材，文件都在。
				</span>
				<span v-else>
					发现 {{ result.missing_count }} 条缺失素材
					（共 {{ result.total }} 条，正常 {{ result.ok_count }} 条）。
				</span>
			</div>

			<div v-if="result.missing_count" class="asset-section">
				<div class="asset-section-title">缺失的文件</div>
				<div v-for="(m, i) in result.missing" :key="'m' + i" class="asset-row">
					<span class="asset-kind">{{ m.kind_label }}</span>
					<span class="asset-where">{{ m.where }}</span>
					<span class="asset-url">{{ m.url }}</span>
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

			<p class="asset-tip">
				缺失通常是静态文件被删/搬走，或从市场素材删除后遗留。重新上传即可修复。
			</p>
		</div>
		<template #footer>
			<button class="dialog-btn cancel" @click="visibleModel = false">关闭</button>
			<button class="dialog-btn confirm" @click="runCheck">重新检查</button>
		</template>
	</el-dialog>
</template>

<script setup lang="ts">
import { TriangleAlert } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { checkProjectAssets } from '@/api/asset'
import type { AssetCheckResult } from '@/api/asset'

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

const loading = ref(false)
const result = ref<AssetCheckResult | null>(null)

// 体检结果只在弹窗打开时拉取，关闭后保留上一次结果
const runCheck = async () => {
	loading.value = true
	result.value = null
	try {
		result.value = await checkProjectAssets(props.projectId)
	} catch (error) {
		console.error('素材体检失败:', error)
		ElMessage.error('素材体检失败，请稍后重试')
	} finally {
		loading.value = false
	}
}

watch(
	() => props.visible,
	(open: boolean) => {
		if (open) runCheck()
	}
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
  flex-shrink: 0;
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
</style>
