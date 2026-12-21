<template>
  <div class="orange-market">
    <TechNavCircle />
    
    <div class="market-container">
      <!-- 媒体台：报头 + 频道 -->
      <div class="market-deck">
        <div class="market-deck-header">
          <div class="deck-heading">
            <div class="deck-brand">
              <span class="deck-kicker">素材情报站 / ASSET SIGNAL</span>
              <h1>
                资源市场
                <span>!!</span>
              </h1>
              <span class="deck-caption">
                发现高质量创作素材，让你的故事更精彩
                <em class="deck-face" aria-hidden="true">(・ω・)ﾉ</em>
              </span>
            </div>
            <span class="deck-sticker" aria-hidden="true">
              素材
              <br />
              新鲜事
              <span><Star :size="17" aria-hidden="true" /></span>
            </span>
          </div>

          <div class="deck-console">
            <div class="console-topline">
              <span class="console-label">
                <span aria-hidden="true"><Layers3 :size="16" aria-hidden="true" /></span>
                选择你的素材频道
              </span>
              <button
                v-if="userId"
                class="upload-work-btn"
                @click="showUploadDialog"
              >
                <el-icon><Upload /></el-icon>
                <span>上传素材</span>
              </button>
            </div>

            <div class="console-search">
              <el-input
                v-model="searchKeyword"
                placeholder="搜索你想要的素材..."
                class="search-input"
                clearable
                @clear="handleSearch"
                @keyup.enter="handleSearch"
              >
                <template #prefix>
                  <el-icon><Search /></el-icon>
                </template>
              </el-input>
              <button class="search-btn" @click="handleSearch">
                <el-icon><Search /></el-icon>
              </button>
            </div>

            <div class="console-foot">
              <span>
                共 {{ totalResources }} 个素材在架
                <PackageOpen class="stock-icon" :size="14" aria-hidden="true" />
              </span>
              <span class="console-rule" aria-hidden="true"></span>
            </div>
          </div>
        </div>

        <div class="deck-channels">
          <span class="channel-label">素材频道</span>
          <div class="channel-tabs">
            <button
              v-for="option in typeOptions"
              :key="option.value"
              class="channel-tab"
              :class="{ 'is-active': searchType === option.value }"
              type="button"
              @click="selectType(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
        </div>
      </div>

      <!-- 分区条 -->
      <div class="list-toolbar">
        <h2 class="toolbar-heading">{{ searchType || '全部素材' }}</h2>
        <span class="toolbar-count">
          <b>{{ totalResources }}</b>
          件
        </span>
        <span class="toolbar-rule" aria-hidden="true"></span>
      </div>

      <!-- 资源网格 -->
      <div class="resource-grid">
        <ResourceCard
          v-for="resource in resources"
          :key="resource.resource_id"
          :resource="resource"
          :user-id="userId"
          @detail="showResourceDetail(resource)"
          @download="handleDownload(resource)"
          @edit="editResource(resource)"
          @remove="confirmDelete(resource)"
        />
      </div>

      <!-- 空状态 -->
      <div class="empty-state" v-if="resources.length === 0">
        <div class="empty-illustration">
          <svg viewBox="0 0 200 160" xmlns="http://www.w3.org/2000/svg">
            <rect x="30" y="40" width="60" height="70" rx="6" fill="#eecdd299" />
            <rect x="110" y="30" width="60" height="80" rx="6" fill="#2c35421f" />
            <circle cx="60" cy="75" r="12" fill="#c9553f" />
            <rect x="130" y="55" width="20" height="30" rx="3" fill="#2f3f57" />
            <path d="M60,120 L100,105 L140,120" fill="none" stroke="#94a0ae" stroke-width="2" />
          </svg>
        </div>
        <p class="empty-text">
          暂无素材
          <em class="empty-face" aria-hidden="true">(´･ω･｀)</em>
          快来上传第一个吧 <Sparkles :size="16" aria-hidden="true" />
        </p>
      </div>

      <!-- 分页 -->
      <div class="pagination-wrapper" v-if="totalResources > pageSize">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="totalResources"
          layout="prev, pager, next"
          @current-change="handlePageChange"
          class="custom-pagination"
        />
      </div>
    </div>

    <ResourceDetailDialog
      v-model:visible="detailDialogVisible"
      :resource="currentResource"
      :user-id="userId"
      @download="handleDownload(currentResource)"
      @reference="openReferenceDialog(currentResource)"
      @import-asset="openImportDialog(currentResource)"
      @edit="editResource(currentResource)"
    />

    <ResourceUploadDialog
      v-model:visible="uploadDialogVisible"
      :editing-resource="editingResource"
      @submitted="fetchResources"
    />

    <PaymentDialog
      v-model:visible="paymentDialogVisible"
      :resource="currentResource"
      @paid="proceedDownload(currentResource)"
    />

    <ReferenceProjectDialog
      v-model:visible="referenceDialogVisible"
      mode="reference"
      :resource="currentResource"
      :projects="myProjects"
      :projects-loaded="myProjectsLoaded"
      :submitting="referencing"
      @confirm="submitReference"
    />

    <ReferenceProjectDialog
      v-model:visible="importDialogVisible"
      mode="import"
      :resource="importTarget"
      :projects="myProjects"
      :projects-loaded="myProjectsLoaded"
      :submitting="importing"
      @confirm="submitImport"
    />
  </div>
</template>

<script setup lang="ts">
import { Layers3, PackageOpen, Sparkles, Star } from '@lucide/vue'
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmAction } from '@/utils/confirm'
import { Search, Upload } from '@element-plus/icons-vue'
import { jwtDecode } from 'jwt-decode'
import {
  deleteResource,
  getResourceDetail,
  incrementDownloadCount,
  referenceResource,
  searchResources
} from '@/api/market'
import type { Resource } from '@/api/market'
import { importMarketAsset } from '@/api/asset'
import { getProjects } from '@/api/project'
import type { Project } from '@/api/project'
import { BASE_URL } from '@/utils/request'
import { extractErrorMessage } from '@/utils/errorMessage'
import TechNavCircle from '@/components/TechNavCircle.vue'
import ResourceCard from '@/components/market/ResourceCard.vue'
import ResourceDetailDialog from '@/components/market/ResourceDetailDialog.vue'
import ResourceUploadDialog from '@/components/market/ResourceUploadDialog.vue'
import PaymentDialog from '@/components/market/PaymentDialog.vue'
import ReferenceProjectDialog from '@/components/market/ReferenceProjectDialog.vue'

const userId = (() => {
  try {
    const token = localStorage.getItem('token') || ''
    const decoded = token ? jwtDecode<{ identity?: string | number }>(token) : null
    return decoded?.identity ?? null
  } catch {
    return null
  }
})()

const resources = ref<Resource[]>([])
const currentPage = ref(1)
const pageSize = ref(12)
const totalResources = ref(0)
const searchKeyword = ref('')
const searchType = ref('')

const typeOptions = [
  { label: '全部', value: '' },
  { label: '角色', value: '角色' },
  { label: '背景', value: '背景' },
  { label: 'CG', value: 'CG' },
  { label: '其他', value: '其他' }
]

const currentResource = ref<Resource>({})
const detailDialogVisible = ref(false)

const uploadDialogVisible = ref(false)
const editingResource = ref<Resource | null>(null)

const paymentDialogVisible = ref(false)

const referenceDialogVisible = ref(false)
const importDialogVisible = ref(false)
const importTarget = ref<Resource | null>(null)
const myProjects = ref<Project[]>([])
const myProjectsLoaded = ref(false)
const referencing = ref(false)
const importing = ref(false)

const fetchResources = async () => {
  try {
    const response: any = await searchResources({
      page: currentPage.value,
      per_page: pageSize.value,
      keyword: searchKeyword.value,
      type: searchType.value
    })
    const payload = response?.data?.data ?? {}
    resources.value = payload.resources ?? []
    totalResources.value = payload.total ?? 0
  } catch (error) {
    ElMessage.error('获取资源列表失败')
  }
}

const handlePageChange = (page: number) => {
  currentPage.value = page
  fetchResources()
}

const handleSearch = () => {
  currentPage.value = 1
  fetchResources()
}

const selectType = (value: string) => {
  if (searchType.value === value) return
  searchType.value = value
  handleSearch()
}

const showResourceDetail = async (resource: Resource) => {
  const resourceId = resource.resource_id
  if (!resourceId) return
  try {
    const detail: any = await getResourceDetail(resourceId)
    currentResource.value = detail?.data?.data ?? resource
    detailDialogVisible.value = true
  } catch (error) {
    ElMessage.error('获取资源详情失败')
  }
}

const refreshCurrentResource = async () => {
  const resourceId = currentResource.value.resource_id
  if (!resourceId) return
  const detail: any = await getResourceDetail(resourceId).catch(() => null)
  if (detail?.data?.data) currentResource.value = detail.data.data
}

const loadMyProjects = async () => {
  try {
    myProjects.value = await getProjects()
  } catch (error) {
    myProjects.value = []
    ElMessage.error('获取项目列表失败')
  } finally {
    myProjectsLoaded.value = true
  }
}

const openReferenceDialog = async (resource: Resource) => {
  if (!userId) {
    ElMessage.warning('请先登录后再引用')
    return
  }
  currentResource.value = resource
  referenceDialogVisible.value = true
  await loadMyProjects()
}

const submitReference = async (projectId: number) => {
  const resourceId = currentResource.value.resource_id
  if (!resourceId) return
  referencing.value = true
  try {
    await referenceResource(resourceId, projectId)
    ElMessage.success('已引用到项目')
    referenceDialogVisible.value = false
    await refreshCurrentResource()
    fetchResources()
  } catch (error) {
    ElMessage.error('引用失败，请确认该项目属于你')
  } finally {
    referencing.value = false
  }
}

const openImportDialog = async (resource: Resource) => {
  if (!userId) {
    ElMessage.warning('请先登录后再入库')
    return
  }
  importTarget.value = resource
  importDialogVisible.value = true
  await loadMyProjects()
}

const submitImport = async (projectId: number) => {
  const target = importTarget.value
  if (!target?.resource_id) {
    ElMessage.warning('请先选择目标项目')
    return
  }
  importing.value = true
  try {
    await importMarketAsset(Number(projectId), target.resource_id)
    ElMessage.success('已入库到项目素材，可在创作页「素材」里拖拽使用')
    importDialogVisible.value = false
    fetchResources()
    if (detailDialogVisible.value) await refreshCurrentResource()
  } catch (error: any) {
    ElMessage.error(extractErrorMessage(error, '入库失败'))
  } finally {
    importing.value = false
  }
}

const proceedDownload = async (resource: Resource) => {
  const resourceId = resource.resource_id
  if (!resourceId) return
  try {
    await incrementDownloadCount(resourceId)
    fetchResources()
    const link = document.createElement('a')
    link.href = `${BASE_URL}${resource.file_url ?? ''}`
    link.download = resource.title || 'resource'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    ElMessage.success('下载成功')
  } catch (error) {
    ElMessage.error('下载失败')
  }
}

const handleDownload = async (resource: Resource) => {
  if (!userId) {
    ElMessage.warning('请先登录后再下载')
    return
  }
  if (Number(resource.price) > 0) {
    currentResource.value = resource
    paymentDialogVisible.value = true
    return
  }
  await proceedDownload(resource)
}

const showUploadDialog = () => {
  editingResource.value = null
  uploadDialogVisible.value = true
}

const editResource = (resource: Resource) => {
  detailDialogVisible.value = false
  editingResource.value = resource
  uploadDialogVisible.value = true
}

const confirmDelete = async (resource: Resource) => {
  const resourceId = resource.resource_id
  if (!resourceId) return
  const confirmed = await confirmAction(`确定要删除"${resource.title}"吗？`, {
    title: '删除确认',
    confirmButtonText: '删除',
  })
  if (!confirmed) return
  try {
    await deleteResource(resourceId)
    ElMessage.success('删除成功')
    fetchResources()
  } catch (error: any) {
    // 后端会说明「仍被 N 处引用」，这里原样展示，别吞成笼统的「删除失败」
    ElMessage.error(extractErrorMessage(error, '删除失败'))
  }
}

onMounted(() => {
  fetchResources()
})
</script>

<style scoped lang="scss" src="./market/marketShell.scss"></style>
<style scoped lang="scss" src="./market/marketGrid.scss"></style>
<style scoped lang="scss" src="./market/marketResponsive.scss"></style>

<style lang="scss">
/* el-dialog 会 teleport 到 body，scoped 的 :deep 选不中，这里用全局样式兜底：
   上传素材表单较长（约 1100px），在 1000px 高的窗口里底部按钮会被顶出视口。 */
.el-dialog.orange-dialog {
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  margin-top: 5vh !important;
  margin-bottom: 5vh !important;
}

.el-dialog.orange-dialog .el-dialog__body {
  overflow-y: auto;
  max-height: calc(90vh - 150px);
}

.el-dialog.orange-dialog .el-dialog__footer {
  flex: 0 0 auto;
}
</style>
