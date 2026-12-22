<template>
  <el-dialog :model-value="true" :title="pending ? '核对引用' : target ? '从素材库修复' : '重复素材检查'"
    width="min(660px, 94vw)" class="asset-relink-dialog" append-to-body align-center
    :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving"
    @update:model-value="close">
    <div class="ar-body">
      <p v-if="loading" role="status">正在比对本项目的图片和音频…</p>
      <p v-if="error" class="ar-error" role="alert">{{ error }}</p>
      <template v-if="pending">
        <div class="ar-summary">
          <div><small>{{ target ? '失效素材' : '当前引用' }}</small><strong>{{ assetName(pending.from.url) }}</strong></div>
          <ArrowRight :size="17" aria-hidden="true" />
          <div><small>改用</small><strong>{{ assetName(pending.to.url) }}</strong></div>
        </div>
        <p>将更新当前草稿中的 {{ pending.from.usage_count }} 处引用。原文件、历史版本和其他项目都会保留。</p>
        <div class="ar-scroll">
          <div v-for="(row, i) in affected" :key="i" class="ar-where">
            <Link2 :size="15" aria-hidden="true" />{{ row.where }}
          </div>
        </div>
      </template>
      <template v-else-if="target">
        <p>为「{{ target.where }}」选择同类型文件。{{ target.reason || '原文件已失效' }}。</p>
        <input class="ar-search" v-model="query" type="search" aria-label="筛选可用素材" placeholder="搜索文件名或使用位置" />
        <div class="ar-scroll">
          <div v-for="item in candidates" :key="assetKey(item)" class="ar-file">
            <img v-if="assetMedia(item) === 'image'" :src="assetUrl(item.url)" loading="lazy" alt="" />
            <Music2 v-else :size="19" aria-hidden="true" />
            <div class="ar-meta">
              <strong :title="item.url">{{ assetName(item.url) }}</strong>
              <small>{{ item.where }} · {{ item.usage_count || 0 }} 处引用</small>
              <audio v-if="assetMedia(item) === 'audio'" controls preload="none" :src="assetUrl(item.url)" />
            </div>
            <button type="button" @click="choose(target, item)">选用</button>
          </div>
          <p v-if="!candidates.length" class="ar-empty">
            {{ query.trim() ? '没有匹配的素材，请更换关键词。' : '项目中没有同类型的可用文件。可关闭此窗口并补传文件。' }}
          </p>
        </div>
      </template>
      <template v-else-if="report">
        <p v-if="report.skipped_files" class="ar-error">
          有 {{ report.skipped_files }} 份文件超过扫描预算或读取失败，以下为部分结果。
        </p>
        <p v-if="!report.groups.length" class="ar-empty">
          {{ report.skipped_files ? '已检查的文件中未发现重复。' : `已检查 ${report.total_files} 份图片和音频，未发现重复。` }}
        </p>
        <template v-else>
          <p class="ar-count">{{ report.groups.length }} 组重复 · 多出 {{ report.duplicate_count }} 份 · {{ assetSize(report.duplicate_bytes) }}</p>
          <p>同组文件的内容完全相同。选择一个文件作为引用目标，合并后只更新草稿，保留全部原文件。</p>
          <div class="ar-scroll">
            <section v-for="(group, i) in report.groups" :key="i">
              <h4>第 {{ i + 1 }} 组 · {{ group.asset_kind === 'image' ? '图片' : '音频' }} · 每份 {{ assetSize(group.size) }}</h4>
              <div v-for="file in group.files" :key="file.key" class="ar-file">
                <label>
                  <input type="radio" :name="'asset-group-' + i" :value="file.url" v-model="kept[i]"
                    :aria-label="'引用目标 ' + assetName(file.url)" />
                  <img v-if="group.asset_kind === 'image'" :src="assetUrl(file.url)" loading="lazy" alt="" />
                  <Music2 v-else :size="19" aria-hidden="true" />
                  <span class="ar-meta">
                    <strong :title="file.url">{{ assetName(file.url) }}</strong>
                    <small>{{ file.where }} · {{ file.usage_count }} 处引用</small>
                  </span>
                </label>
                <span v-if="kept[i] === file.url" class="ar-tag">引用目标</span>
                <button v-else-if="file.usage_count && file.can_change !== false" type="button"
                  @click="merge(group.files, file, i)">合并引用</button>
                <small v-else-if="file.usage_count">只读</small>
                <small v-else>未引用</small>
              </div>
            </section>
          </div>
        </template>
      </template>
    </div>
    <template #footer>
      <template v-if="pending">
        <el-button :disabled="saving" @click="back">返回</el-button>
        <el-button type="primary" :loading="saving" @click="submit">{{ target ? '确认修复' : '确认合并' }}</el-button>
      </template>
      <template v-else>
        <el-button @click="close">关闭</el-button>
        <el-button v-if="!target" type="primary" :loading="loading" @click="scan">重新查重</el-button>
      </template>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowRight, Link2, Music2 } from '@lucide/vue'
import { checkDuplicateAssets, relinkProjectAsset } from '@/api/asset'
import type { AssetItem, DuplicateAsset, DuplicateReport } from '@/api/asset'
import { assetKey, assetMedia, assetName, assetSize, assetUrl, repairSources } from '@/utils/assetLibrary'
import { formatErrorMessage } from '@/utils/errorMessage'

const props = defineProps<{ projectId: number; items: AssetItem[]; target: AssetItem | null }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'updated'): void }>()
type FileRef = Pick<AssetItem, 'url' | 'key' | 'usage_count'>
const report = shallowRef<DuplicateReport | null>(null)
const pending = shallowRef<{ from: FileRef; to: FileRef } | null>(null)
const loading = ref(false)
const saving = ref(false)
const query = ref('')
const error = ref('')
const kept = ref<string[]>([])
const affected = computed(() => props.items.filter(row => row.kind !== 'market' &&
  assetKey(row) === (pending.value?.from.key || pending.value?.from.url)))
const sources = computed(() => props.target ? repairSources(props.projectId, props.target, props.items) : [])
const candidates = computed(() => {
  const term = query.value.trim().toLowerCase()
  return sources.value.filter(row => !term || (row.where + ' ' + row.url + ' ' + assetName(row.url)).toLowerCase().includes(term))
})
function close() { if (!saving.value) emit('close') }
function choose(from: FileRef, to: FileRef) {
  error.value = ''
  pending.value = { from, to }
}
function merge(files: DuplicateAsset[], file: DuplicateAsset, i: number) {
  const source = files.find(row => row.url === kept.value[i])
  if (source) choose(file, source)
}
function back() {
  error.value = ''
  pending.value = null
}
async function scan() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  report.value = null
  try {
    report.value = await checkDuplicateAssets(props.projectId)
    kept.value = report.value.groups.map(g => g.files[0].url)
  } catch (e) {
    error.value = formatErrorMessage('检查失败', e)
  } finally {
    loading.value = false
  }
}
async function submit() {
  if (!pending.value || saving.value) return
  const { from, to } = pending.value
  saving.value = true
  error.value = ''
  try {
    const result = await relinkProjectAsset(props.projectId, from, to.url, props.target ? 'missing' : 'duplicate')
    ElMessage.success(`已更新 ${result.updated_count} 处草稿引用`)
    emit('updated')
  } catch (e) {
    error.value = formatErrorMessage('更新失败', e)
  } finally {
    saving.value = false
  }
}
onMounted(() => { if (!props.target) void scan() })
</script>

<style scoped lang="scss" src="./assetRelinkDialog.scss"></style>
