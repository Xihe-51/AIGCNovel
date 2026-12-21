<template>
  <div v-if="project" class="overview-panel">
    <!-- 作品头卡 -->
    <div class="hero-card">
      <div class="hero-cover">
        <img v-if="project.cover_url" :src="BASE_URL + project.cover_url" alt="" />
        <span v-else>{{ project.title.slice(0, 1) }}</span>
      </div>
      <div class="hero-main">
        <div class="hero-title-row">
          <h2 class="hero-title">{{ project.title }}</h2>
          <span class="hero-tag">{{ project.genre }}</span>
          <span :class="['hero-tag', project.is_public ? 'is-public' : 'is-private']">
            {{ project.is_public ? '已公开' : '未公开' }}
          </span>
        </div>
        <div class="hero-meta">
          <span>{{ project.word_count }} 字</span>
          <span class="dot">·</span>
          <span>{{ sceneCount }} 个场景</span>
          <span class="dot">·</span>
          <span>{{ characterCount }} 个角色</span>
          <span class="dot">·</span>
          <span>更新于 {{ formatTime(project.updated_at) }}</span>
        </div>
        <div class="hero-actions">
          <button v-if="canEdit" class="hero-primary" @click="goCreate">
            <el-icon><PenLine :stroke-width="1.75" aria-hidden="true" /></el-icon>
            <span>开始创作</span>
          </button>
          <button class="hero-ghost" @click="openPlayer">
            <el-icon><Play :stroke-width="1.75" aria-hidden="true" /></el-icon>
            <span>试玩</span>
          </button>
          <button v-if="project.is_public" class="hero-ghost" @click="openReleasePreview">
            <el-icon><Send :stroke-width="1.75" aria-hidden="true" /></el-icon>
            <span>发布预览</span>
          </button>
          <button class="hero-ghost" @click="showFeaturePreview = true">
            <el-icon><Workflow :stroke-width="1.75" aria-hidden="true" /></el-icon>
            <span>剧情树预览</span>
          </button>
          <button class="hero-ghost" @click="assetDialogVisible = true">
            <el-icon><ScanSearch :stroke-width="1.75" aria-hidden="true" /></el-icon>
            <span>素材体检</span>
          </button>
          <button v-if="project.role" class="hero-ghost" @click="membersVisible = true">
            <el-icon><UsersRound :stroke-width="1.75" aria-hidden="true" /></el-icon>
            <span>协作成员</span>
          </button>
        </div>
      </div>
    </div>

    <!-- 统计数据 -->
    <div class="stats-grid">
      <div class="stat-card">
        <div class="stat-icon user">
          <el-icon><Users :stroke-width="1.75" aria-hidden="true" /></el-icon>
        </div>
        <div class="stat-content">
          <span class="stat-value">{{ characterCount }}</span>
          <span class="stat-label">角色数量</span>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-icon picture">
          <el-icon><Images :stroke-width="1.75" aria-hidden="true" /></el-icon>
        </div>
        <div class="stat-content">
          <span class="stat-value">{{ avatarCount }}</span>
          <span class="stat-label">立绘数量</span>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-icon film">
          <el-icon><Clapperboard :stroke-width="1.75" aria-hidden="true" /></el-icon>
        </div>
        <div class="stat-content">
          <span class="stat-value">{{ sceneCount }}</span>
          <span class="stat-label">场景数量</span>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-icon chat">
          <el-icon><MessageSquareText :stroke-width="1.75" aria-hidden="true" /></el-icon>
        </div>
        <div class="stat-content">
          <span class="stat-value">{{ dialogueCount }}</span>
          <span class="stat-label">对话数量</span>
        </div>
      </div>
    </div>

    <!-- 功能预览弹窗 -->
    <ProjectFlowPreview
      v-model:visible="showFeaturePreview"
      :project-id="projectId"
      :project-title="project.title"
      :can-edit="canEdit"
      :variables="variables"
      @open-node-editor="showNodeEditor = true"
    />

    <!-- 节点级剧情图编辑器（第 10 批） -->
    <el-dialog
      v-model="showNodeEditor"
      title="节点级剧情图"
      width="1120px"
      class="custom-dialog"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <StoryGraphEditor v-if="canEdit && showNodeEditor" :project-id="projectId" />
    </el-dialog>

    <!-- 素材体检 -->
    <ProjectAssetDialog v-model:visible="assetDialogVisible" :project-id="projectId" />
    <ProjectMembersDialog
      v-if="project.role"
      v-model:visible="membersVisible"
      :project-id="projectId"
      :project-title="project.title"
      :can-manage="ownsProject(project)"
    />
  </div>

  <div v-else class="loading-state">
    <div class="spinner"></div>
    <span>加载中...</span>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { canEditProject, ownsProject } from '@/utils/projectAccess'
import { useRouter } from 'vue-router'
import { PenLine, Play, Send, Workflow, ScanSearch, Users, UsersRound, Images, Clapperboard, MessageSquareText } from '@lucide/vue'
import type { Project } from '@/api/project'
import type { ProjectVariable } from '@/api/variable'
import { BASE_URL } from '@/utils/request'
import StoryGraphEditor from '@/components/StoryGraphEditor.vue'
import ProjectFlowPreview from '@/components/project/ProjectFlowPreview.vue'
import ProjectAssetDialog from '@/components/project/ProjectAssetDialog.vue'
import ProjectMembersDialog from '@/components/project/ProjectMembersDialog.vue'

const props = defineProps<{
  project: Project | null
  projectId: number
  sceneCount: number
  characterCount: number
  avatarCount: number
  dialogueCount: number
  variables?: ProjectVariable[]
}>()

const router = useRouter()
const canEdit = computed(() => canEditProject(props.project))
const showFeaturePreview = ref(false)
const showNodeEditor = ref(false)
const assetDialogVisible = ref(false)
const membersVisible = ref(false)

const goCreate = () => {
  router.push(`/create/${props.projectId}`)
}

const openPlayer = () => {
  const query = ownsProject(props.project) ? { edit: '1' } : {}
  window.open(router.resolve({ path: `/view/${props.projectId}`, query }).href, '_blank')
}

const openReleasePreview = () => {
  window.open(router.resolve({ path: `/view/${props.projectId}`, query: { release: '1' } }).href, '_blank')
}

const formatTime = (time: string) => new Date(time).toLocaleString()
</script>

<style scoped lang="scss" src="./projectOverviewPanel.scss"></style>
