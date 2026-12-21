import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmAction, confirmDanger } from '@/utils/confirm'
import { extractErrorMessage } from '@/utils/errorMessage'
import * as projectApi from '@/api/project'
import type { Project } from '@/api/project'

export function useHomeProjects() {
  const projects = ref<Project[]>([])
  const loading = ref(false)
  const isPublicMode = ref(false)
  const importInputRef = ref<HTMLInputElement | null>(null)
  /** 列表搜索关键词：匹配作品名称与体裁 */
  const keyword = ref('')
  /** 回收站：抽屉开合、列表与加载态 */
  const trashVisible = ref(false)
  const trashLoading = ref(false)
  const trashProjects = ref<Project[]>([])

  const filteredProjects = computed(() => {
    const kw = keyword.value.trim().toLowerCase()
    if (!kw) return projects.value
    return projects.value.filter(p => {
      const title = String(p.title || '').toLowerCase()
      const genre = String(p.genre || '').toLowerCase()
      return title.includes(kw) || genre.includes(kw)
    })
  })

  const fetchProjects = async () => {
    try {
      loading.value = true
      projects.value = isPublicMode.value
        ? await projectApi.getPublicProjects()
        : await projectApi.getProjects()
    } catch (error) {
      console.error(error)
      ElMessage.error(isPublicMode.value ? '获取公开项目列表失败' : '获取项目列表失败')
    } finally {
      loading.value = false
    }
  }

  const handleModeChange = () => {
    fetchProjects()
  }

  const confirmDelete = async (projectId: number) => {
    const confirmed = await confirmAction('确定要移入回收站吗? 之后可以在回收站恢复。', {
      title: '提示',
    })
    if (!confirmed) return
    try {
      await projectApi.deleteProject(projectId)
      projects.value = projects.value.filter(p => p.project_id !== projectId)
      ElMessage.success('项目已移入回收站')
    } catch (error) {
      ElMessage.error(extractErrorMessage(error, '删除项目失败'))
      fetchProjects()
    }
  }

  const fetchTrash = async () => {
    try {
      trashLoading.value = true
      trashProjects.value = await projectApi.getTrashProjects()
    } catch (error) {
      ElMessage.error(extractErrorMessage(error, '获取回收站失败'))
    } finally {
      trashLoading.value = false
    }
  }

  const openTrash = () => {
    trashVisible.value = true
    fetchTrash()
  }

  const restoreFromTrash = async (projectId: number) => {
    try {
      await projectApi.restoreProject(projectId)
      trashProjects.value = trashProjects.value.filter(p => p.project_id !== projectId)
      ElMessage.success('项目已恢复')
      fetchProjects()
    } catch (error) {
      ElMessage.error(extractErrorMessage(error, '恢复项目失败'))
      fetchTrash()
    }
  }

  const purgeFromTrash = async (projectId: number) => {
    const confirmed = await confirmDanger('彻底删除后无法恢复，确定继续吗?', {
      title: '彻底删除项目',
      confirmButtonText: '彻底删除',
    })
    if (!confirmed) return
    try {
      await projectApi.purgeProject(projectId)
      trashProjects.value = trashProjects.value.filter(p => p.project_id !== projectId)
      ElMessage.success('项目已彻底删除')
    } catch (error) {
      ElMessage.error(extractErrorMessage(error, '彻底删除项目失败'))
      fetchTrash()
    }
  }

  const handleImportClick = () => {
    importInputRef.value?.click()
  }

  const handleImportFile = async (event: Event) => {
    const input = event.target as HTMLInputElement
    const file = input.files?.[0]
    if (!file) return
    try {
      const bundle = JSON.parse(await file.text())
      const project = await projectApi.importProject(bundle)
      if (project.missing_asset_count) {
        ElMessage.warning(`项目已导入，有 ${project.missing_asset_count} 份本地素材需在素材库补传`)
      } else {
        ElMessage.success('项目导入成功')
      }
      await fetchProjects()
    } catch (error) {
      ElMessage.error(error instanceof SyntaxError
        ? '请确认文件是有效的项目 JSON 包'
        : extractErrorMessage(error, '项目导入失败'))
    } finally {
      input.value = ''
    }
  }

  return {
    projects,
    loading,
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
    fetchTrash,
    openTrash,
    restoreFromTrash,
    purgeFromTrash,
    handleImportClick,
    handleImportFile
  }
}
