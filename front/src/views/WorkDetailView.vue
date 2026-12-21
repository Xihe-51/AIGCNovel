<template>
  <TechNavCircle />
  <div class="background"><span>作品</span></div>
  <div class="work-detail">
    <div class="work-panel">
      <div class="work-back" @click="goHome">
        <el-icon><ArrowLeft aria-hidden="true" /></el-icon>
        <span>返回广场</span>
      </div>

      <el-skeleton v-if="loading" :rows="6" animated class="work-skeleton" />

      <el-result
        v-else-if="error"
        icon="warning"
        title="作品不可访问"
        :sub-title="error"
        class="work-error"
      >
        <template #extra>
          <el-button type="primary" round @click="goHome">回到广场</el-button>
        </template>
      </el-result>

      <el-card v-else-if="project" class="work-card" shadow="hover">
        <div class="work-cover" :style="coverStyle"></div>

        <div class="work-info">
          <h1 class="work-title">{{ project.title }}</h1>

          <div class="work-tags">
            <el-tag :type="genreTagType || undefined" size="small">{{ project.genre || '未分类' }}</el-tag>
            <el-tag v-if="project.template_type" :type="templateTagType || undefined" size="small">
              {{ project.template_type }}
            </el-tag>
            <el-tag :type="project.is_public ? 'success' : 'info'" size="small">
              {{ project.is_public ? '已公开' : '未公开' }}
            </el-tag>
          </div>

          <div class="work-meta">
            <span>
              <el-icon><FileText aria-hidden="true" /></el-icon>
              {{ project.word_count || 0 }} 字
            </span>
            <span>
              <el-icon><Clock aria-hidden="true" /></el-icon>
              更新于 {{ updatedAt || '未知' }}
            </span>
          </div>

          <div class="work-actions">
            <el-button type="primary" size="large" round class="read-btn" @click="startReading">
              开始阅读
            </el-button>
            <el-button v-if="canEdit" size="large" round @click="goEdit">
              进入创作
            </el-button>
          </div>

          <p v-if="!isLoggedIn" class="work-guest-tip">
            当前为免登录试玩，阅读进度只保存在本机；登录后可同步云端存档。
          </p>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ArrowLeft, Clock, FileText } from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import TechNavCircle from '@/components/TechNavCircle.vue'
import { getProject } from '@/api/project'
import type { Project } from '@/api/project'
import { extractErrorMessage } from '@/utils/errorMessage'
import { BASE_URL } from '@/utils/request'
import { buildCoverStyle, formatHomeDate, getGenreTagType, getTemplateTagType } from '@/utils/homeStats'
import { readCurrentUserId } from '@/composables/player/usePlayerOwnership'

const props = defineProps<{ projectId: number }>()

const router = useRouter()
const project = ref<Project | null>(null)
const loading = ref(false)
const error = ref('')
const isLoggedIn = ref(!!readCurrentUserId())

const coverStyle = computed(() =>
  project.value ? buildCoverStyle(project.value, BASE_URL) : {}
)
const genreTagType = computed(() => getGenreTagType(project.value?.genre || ''))
const templateTagType = computed(() => getTemplateTagType(project.value?.template_type || ''))
const updatedAt = computed(() => formatHomeDate(project.value?.updated_at || ''))
const canEdit = computed(() => {
  if (!isLoggedIn.value) return false
  const role = project.value?.role
  return !!project.value?.can_edit || role === 'owner' || role === 'editor'
})

const loadProject = async () => {
  if (!props.projectId) {
    error.value = '无效的作品地址'
    return
  }
  loading.value = true
  error.value = ''
  try {
    project.value = await getProject(props.projectId)
  } catch (e) {
    project.value = null
    error.value = extractErrorMessage(e, '作品不存在或未公开')
  } finally {
    loading.value = false
  }
}

const goHome = () => router.push('/home')
const startReading = () => router.push(`/view/${props.projectId}`)
const goEdit = () => router.push(`/project/${props.projectId}`)

onMounted(loadProject)
watch(() => props.projectId, loadProject)
</script>

<style scoped lang="scss" src="./work/workDetail.scss"></style>
