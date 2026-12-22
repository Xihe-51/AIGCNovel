<template>
  <TechNavCircle/>
  <div class="background"><span>项目</span></div>
  <div class="project-container">
    <!-- 数据统计图表区域 -->
    <div class="stats-container" v-if="!isPublicMode">
      <el-card shadow="hover" class="stats-card">
        <div class="charts-grid">
          <div class="chart-item">
            <h3>项目类型分布</h3>
            <div ref="genreChartRef" class="chart-container"></div>
          </div>
          <div class="chart-item">
            <h3>项目状态分布</h3>
            <div ref="statusChartRef" class="chart-container"></div>
          </div>
          <div class="chart-item">
            <h3>字数增长趋势</h3>
            <div ref="wordCountChartRef" class="chart-container"></div>
          </div>
        </div>
      </el-card>
    </div>
    <div class="left">
      <!-- 头部区域 -->
      <div class="left-section-title">
    <h2>Ciallo～ <Star :size="18" aria-hidden="true" /></h2>
    <p class="subtitle">你的创作分析报告:</p>
    </div>
     <div class="project-header">
      <!-- 列表搜索 -->
      <div class="project-toolbar" v-if="projects.length > 0 || keyword">
        <el-input
          v-model="keyword"
          class="project-search"
          placeholder="搜索作品名称或体裁"
          clearable
          :prefix-icon="Search"
        />
        <span class="search-count" v-if="keyword.trim()">
          找到 {{ filteredProjects.length }} 个作品
        </span>
      </div>
      <div class="header-actions" v-if="!isGuest">
        <!-- 切换滑块：匿名访客只有公开项目可看，不提供切换 -->
        <el-switch
          v-if="!isGuest"
          v-model="isPublicMode"
          active-text="公开项目"
          inactive-text="我的项目"
          @change="handleModeChange"
          class="view-switch"
        />
        
        <input
          ref="importInputRef"
          type="file"
          accept=".json,application/json"
          class="import-file-input"
          @change="handleImportFile"
        />
        <el-button 
          class="create-btn import-btn"
          round
          @click="handleImportClick"
          v-if="!isPublicMode"
        >
          <el-icon class="btn-icon"><Upload aria-hidden="true" /></el-icon>导入项目
        </el-button>
        <el-button 
          type="primary" 
          @click="showCreateDialog" 
          class="create-btn" 
          round
          v-if="!isPublicMode"
        >
          <el-icon class="btn-icon"><Plus aria-hidden="true" /></el-icon>新建项目
        </el-button>
        <el-tooltip
          content="回收站"
          :trigger-keys="[]"
          placement="top"
          v-if="!isPublicMode && !isGuest"
        >
          <el-button
            class="trash-btn"
            aria-label="回收站"
            circle
            :icon="Trash2"
            @click="openTrash"
          />
        </el-tooltip>
      </div>
  
    </div>

    <!-- 项目列表 -->
     
    <div
      class="project-list"
      :class="{ 'is-sparse': filteredProjects.length === 1 }"
      v-if="filteredProjects.length > 0"
    >
  
      <el-card 
        v-for="project in filteredProjects" 
        :key="project.project_id"
        class="project-card"
        shadow="hover"
        @click="goToProjectDetail(project.project_id)"
      >
        <div class="card-cover" :style="project.cover_url ? coverStyle(project) : undefined">
          <span v-if="!project.cover_url" class="cover-initial">{{ project.title.charAt(0) }}</span>
          <!-- 项目公开状态标识 -->
          <div class="public-status-badge" v-if="!isPublicMode">
            <el-tag :type="project.is_public ? 'success' : 'info'" size="small">
              {{ project.is_public ? '已公开' : '未公开' }}
            </el-tag>
            <el-tag
              v-if="project.role && project.role !== 'owner'"
              type="warning"
              size="small"
            >
              {{ project.role === 'viewer' ? '只读协作' : '协作' }}
            </el-tag>
          </div>
          
          <div class="card-actions" v-if="!isPublicMode">
            <span class="action-dropdown" @click.stop>
              <el-dropdown trigger="click" @command="(fmt: string) => handleExport(project, fmt)">
                <el-button type="info" :icon="Download" aria-label="导出项目" circle size="small" />
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="json">导出 JSON 包</el-dropdown-item>
                    <el-dropdown-item command="static">导出静态网页包</el-dropdown-item>
                    <el-dropdown-item command="txt">导出剧本 TXT</el-dropdown-item>
                    <el-dropdown-item command="docx">导出剧本 DOCX</el-dropdown-item>
                    <el-dropdown-item command="novel">导出主线小说 DOCX</el-dropdown-item>
                    <el-dropdown-item command="audio">导出有声剧脚本 DOCX</el-dropdown-item>
                    <el-dropdown-item command="storyboard">导出分镜脚本 DOCX</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </span>
            <el-button 
              type="primary" 
              :icon="PenLine"
              aria-label="编辑项目"
              circle
              @click.stop="showEditDialog(project)"
              size="small"
              v-if="canManageProject(project)"
            />
            <el-button 
              type="danger" 
              :icon="Trash2"
              aria-label="移到回收站"
              circle
              @click.stop="confirmDelete(project.project_id)"
              size="small"
              v-if="canManageProject(project)"
            />
          </div>
          
          <!-- 公开项目标记 -->
          <div v-if="isPublicMode" class="public-badge">
            <el-tag type="success">公开</el-tag>
          </div>
        </div>
        <div class="card-content">
          <div class="card-title-row">
            <h3>{{ project.title }}</h3>
            <el-tag size="small" class="genre-chip">{{ project.genre }}</el-tag>
          </div>
          <p class="card-desc">
            <el-icon><Clock aria-hidden="true" /></el-icon>
            更新于 {{ formatDate(project.updated_at) }}
          </p>
          <div class="card-footer">
            <span class="word-count">
              <el-icon><FileText aria-hidden="true" /></el-icon>
              {{ project.word_count }}字
            </span>
            <el-button
              class="open-btn"
              size="small"
              round
              @click.stop="goToProjectDetail(project.project_id)"
            >
              打开
            </el-button>
          </div>
        </div>
      </el-card>
    </div>

    <!-- 空状态 -->
    <el-empty 
      v-else 
      :description="emptyDescription" 
      class="empty-state"
    >
      <template #image>
        <div class="empty-svg">
          <svg viewBox="0 0 200 120" xmlns="http://www.w3.org/2000/svg">
            <rect x="20" y="40" width="160" height="80" rx="5" fill="#f5f2ea" />
            <rect x="30" y="50" width="140" height="60" rx="3" fill="#fffdf8" />
            <circle cx="60" cy="80" r="8" fill="#c9553f" />
            <rect x="80" y="75" width="80" height="10" rx="5" fill="#f3d9c2" />
            <circle cx="60" cy="110" r="8" fill="#c9553f" />
            <rect x="80" y="105" width="60" height="10" rx="5" fill="#f3d9c2" />
            <path d="M20,40 Q30,20 50,30 L60,20 Q70,10 80,20 L90,10 Q100,0 110,10 L120,0 Q130,-10 140,0 L150,10 Q160,20 170,10 L180,20 Q190,30 180,40 Z" fill="#f2c4a8" />
          </svg>
        </div>
      </template>
      <template #extra v-if="keyword.trim()">
        <el-button round @click="keyword = ''">清空搜索</el-button>
      </template>
    </el-empty>

    <!-- 创建/编辑项目对话框 -->
    <el-dialog 
      :title="dialogTitle" 
      v-model="dialogVisible" 
      width="500px"
      class="project-dialog"
    >
      <el-form :model="projectForm" label-position="top">
        <el-form-item label="项目名称" required>
          <el-input v-model="projectForm.title" placeholder="请输入项目名称">
            <template #prefix>
              <el-icon><Notebook aria-hidden="true" /></el-icon>
            </template>
          </el-input>
        </el-form-item>
        <el-form-item label="作品类型" required>
          <el-select v-model="projectForm.genre" placeholder="请选择作品类型">
            <el-option label="悬疑" value="悬疑" />
            <el-option label="恋爱" value="恋爱" />
            <el-option label="科幻" value="科幻" />
            <el-option label="奇幻" value="奇幻" />
            <el-option label="历史" value="历史" />
            <el-option label="现代" value="现代" />
            <el-option label="其他" value="其他" />
          </el-select>
        </el-form-item>
        <el-form-item label="叙事模板" required>
          <div class="template-cards">
            <div
              v-for="tpl in templates"
              :key="tpl.template_type"
              class="template-card"
              :class="{ active: projectForm.template_type === tpl.template_type }"
              @click="projectForm.template_type = tpl.template_type"
            >
              <div class="template-card-head">
                <span class="template-name">{{ tpl.name }}</span>
                <el-icon v-if="projectForm.template_type === tpl.template_type" class="template-check">
                  <Check aria-hidden="true" />
                </el-icon>
              </div>
              <p class="template-desc">{{ tpl.description }}</p>
              <div class="template-features">
                <span v-for="f in tpl.features" :key="f" class="feature-tag">{{ f }}</span>
              </div>
              <div v-if="tpl.starter_scenes && tpl.starter_scenes.length" class="template-skeleton">
                <span class="skeleton-label">预置场景</span>
                <span class="skeleton-scenes">
                  {{ tpl.starter_scenes.map(s => s.title).join(' → ') }}
                </span>
              </div>
              <div v-if="tpl.recommended_variables && tpl.recommended_variables.length" class="template-vars">
                <span class="skeleton-label">推荐变量</span>
                <span v-for="v in tpl.recommended_variables" :key="v.name" class="var-chip">{{ v.label }}</span>
              </div>
            </div>
          </div>
          <div class="template-tip">
            选好模板后，会按骨架自动建好场景与「【在此填写：…】」占位文本，进工作台直接改。
          </div>
        </el-form-item>
        <el-form-item label="公开项目" v-if="isEditMode">
          <el-switch v-model="projectForm.isPublic" active-text="公开" inactive-text="私有" />
        </el-form-item>
        <el-form-item label="封面图片" v-if="isEditMode">
          <el-upload
            action="#"
            :auto-upload="false"
            :show-file-list="false"
            :on-change="handleCoverChange"
          >
            <el-button type="primary" :icon="Upload">点击上传</el-button>
            <template #tip>
              <div class="el-upload__tip">建议尺寸 800x450px，支持JPG/PNG格式</div>
            </template>
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取 消</el-button>
        <el-button type="primary" @click="submitProject">确 定</el-button>
      </template>
    </el-dialog>

    <!-- 多形态导出：选择结局/路线 -->
    <el-dialog v-model="exportDialogVisible" title="导出多形态作品" width="min(460px, 94vw)" append-to-body>
      <div style="font-size:13px;color:var(--mk-ink-2);line-height:1.7;margin-bottom:10px">
        {{ exportFormat === 'novel'
          ? '按选定路线展开成线性小说。'
          : exportFormat === 'audio'
            ? '按选定路线生成有声剧脚本，包含角色、情绪、BGM、音效与停顿提示。'
            : '按选定路线生成分镜表，包含镜号、画面、台词、情绪、镜头建议、时长与声音提示。' }}
        指定结局后，会从初始数值出发，寻找能触发该结局的最短路线。留空则每次选第一个可走的选项。
      </div>
      <el-form label-position="top">
        <el-form-item label="导出到哪个结局">
          <el-select v-model="exportEndingId" clearable placeholder="默认主线（第一个可走路线）" style="width:100%">
            <el-option
              v-for="en in projectEndings"
              :key="en.ending_id"
              :label="en.title"
              :value="en.ending_id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="exportDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="exporting" @click="confirmFormatExport">导出</el-button>
      </template>
    </el-dialog>

    <!-- 回收站：软删除的项目可恢复或彻底删除 -->
    <el-drawer
      v-model="trashVisible"
      title="回收站"
      size="420px"
      class="trash-drawer"
      append-to-body
    >
      <div v-loading="trashLoading" class="trash-body">
        <div
          v-for="project in trashProjects"
          :key="project.project_id"
          class="trash-item"
        >
          <div class="trash-thumb" :style="coverStyle(project)"></div>
          <div class="trash-info">
            <h4>{{ project.title }}</h4>
            <p>{{ project.genre }} · 删除于 {{ formatDate(project.deleted_at || project.updated_at) }}</p>
          </div>
          <div class="trash-actions">
            <el-button size="small" round :icon="ArchiveRestore" @click="restoreFromTrash(project.project_id)">
              恢复
            </el-button>
            <el-button
              size="small"
              type="danger"
              round
              plain
              :icon="Trash2"
              @click="purgeFromTrash(project.project_id)"
            >
              彻底删除
            </el-button>
          </div>
        </div>
        <el-empty
          v-if="!trashLoading && trashProjects.length === 0"
          description="回收站是空的"
          :image-size="90"
        />
        <p v-if="trashProjects.length > 0" class="trash-tip">
          回收站中的项目不会出现在作品列表，也不会被公开浏览。恢复后保持未公开状态。
        </p>
      </div>
    </el-drawer>
    </div>
        </div>

</template>

<script setup lang="ts">
import {
  ArchiveRestore, Check, Clock, Download, FileText, Notebook,
  PenLine, Plus, Search, Star, Trash2, Upload,
} from '@lucide/vue'
import { ref, computed, onMounted, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import type { Project } from '@/api/project'
import { BASE_URL } from '@/utils/request'
import { buildCoverStyle, formatHomeDate as formatDate } from '@/utils/homeStats'
import { useHomeBackground } from '@/composables/home/useHomeBackground'
import { useHomeCharts } from '@/composables/home/useHomeCharts'
import { useHomeProjects } from '@/composables/home/useHomeProjects'
import { useProjectExport } from '@/composables/home/useProjectExport'
import { useProjectForm } from '@/composables/home/useProjectForm'

const router = useRouter()

const {
  projects,
  isPublicMode,
  importInputRef,
  keyword,
  filteredProjects,
  fetchProjects,
  handleModeChange,
  confirmDelete,
  trashVisible,
  trashLoading,
  trashProjects,
  openTrash,
  restoreFromTrash,
  purgeFromTrash,
  handleImportClick,
  handleImportFile
} = useHomeProjects()

/** 匿名访客（未登录）只能浏览公开作品 */
const isGuest = ref(false)

const emptyDescription = computed(() => {
  const kw = keyword.value.trim()
  if (kw) return `没有找到与「${kw}」匹配的作品`
  return isPublicMode.value ? '暂无公开项目' : '还没有任何项目，点击上方按钮创建一个吧~'
})

const canManageProject = (project: Project) => !project.role || project.role === 'owner'

const statsTimeRange = ref('all')
const { genreChartRef, wordCountChartRef, statusChartRef, initCharts } = useHomeCharts({
  projects,
  statsTimeRange
})

const {
  dialogVisible,
  isEditMode,
  templates,
  projectForm,
  dialogTitle,
  loadTemplates,
  showCreateDialog,
  showEditDialog,
  handleCoverChange,
  submitProject
} = useProjectForm({ onSubmitted: () => fetchProjects() })

const {
  exportDialogVisible,
  exportFormat,
  exportEndingId,
  projectEndings,
  exporting,
  handleExport,
  confirmFormatExport
} = useProjectExport()

useHomeBackground()

const coverStyle = (project: Project) => buildCoverStyle(project, BASE_URL)

const goToProjectDetail = (projectId: number) => {
  // 公开作品先看详情页，再从详情页进入播放器
  router.push(isPublicMode.value ? `/work/${projectId}` : `/project/${projectId}`)
}

watch(projects, () => {
  if (!isPublicMode.value) nextTick(initCharts)
})

onMounted(() => {
  const token = localStorage.getItem('token')
  if (!token) {
    // 免登录试玩：匿名访客只看公开作品，不拉模板、不初始化统计图表
    isGuest.value = true
    isPublicMode.value = true
    fetchProjects()
    return
  }
  loadTemplates()
  fetchProjects()
})
</script>

<style scoped lang="scss" src="./home/homeShell.scss"></style>
<style scoped lang="scss" src="./home/homeHeader.scss"></style>
<style scoped lang="scss" src="./home/homeSidebar.scss"></style>
<style scoped lang="scss" src="./home/homeStats.scss"></style>
<style scoped lang="scss" src="./home/homeProjects.scss"></style>
<style scoped lang="scss" src="./home/homeDialogs.scss"></style>
<style scoped lang="scss" src="./home/homeResponsive.scss"></style>
