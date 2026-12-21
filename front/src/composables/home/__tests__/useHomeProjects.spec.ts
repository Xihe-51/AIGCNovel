import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ElMessage } from 'element-plus'
import { confirmAction, confirmDanger } from '@/utils/confirm'
import * as projectApi from '@/api/project'
import type { Project } from '@/api/project'
import { useHomeProjects } from '@/composables/home/useHomeProjects'

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
}))

vi.mock('@/utils/confirm', () => ({
  confirmAction: vi.fn(),
  confirmDanger: vi.fn(),
}))

vi.mock('@/api/project', () => ({
  getProjects: vi.fn(),
  getPublicProjects: vi.fn(),
  deleteProject: vi.fn(),
  getTrashProjects: vi.fn(),
  restoreProject: vi.fn(),
  purgeProject: vi.fn(),
  importProject: vi.fn(),
}))

const flushPromises = () => new Promise(resolve => setTimeout(resolve, 0))

const makeProject = (projectId: number, title = `项目${projectId}`): Project => ({
  project_id: projectId,
  user_id: 1,
  title,
  genre: '奇幻',
  template_type: '线性叙事',
  word_count: 0,
  is_public: false,
  created_at: '2026-01-01T00:00:00',
  updated_at: '2026-01-01T00:00:00',
})

describe('useHomeProjects', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(projectApi.getProjects).mockResolvedValue([])
    vi.mocked(projectApi.getPublicProjects).mockResolvedValue([])
    vi.mocked(projectApi.deleteProject).mockResolvedValue(undefined)
    vi.mocked(projectApi.getTrashProjects).mockResolvedValue([])
    vi.mocked(projectApi.restoreProject).mockResolvedValue(undefined)
    vi.mocked(projectApi.purgeProject).mockResolvedValue(undefined)
    vi.mocked(confirmAction).mockResolvedValue(false)
    vi.mocked(confirmDanger).mockResolvedValue(false)
  })

  it('导入缺少本地素材时提示补传数量，重新加载作品列表', async () => {
    vi.mocked(projectApi.importProject).mockResolvedValueOnce({ ...makeProject(7), missing_asset_count: 2 })
    const target = { files: [{ text: async () => '{"version":2}' }], value: 'story.json' }
    await useHomeProjects().handleImportFile({ target } as unknown as Event)
    expect(projectApi.importProject).toHaveBeenCalledWith({ version: 2 })
    expect(projectApi.getProjects).toHaveBeenCalledOnce()
    expect(ElMessage.warning).toHaveBeenCalledWith(expect.stringContaining('2 份本地素材'))
    expect(target.value).toBe('')
  })

  it('导入无效的剧情引用时显示后端定位信息', async () => {
    vi.mocked(projectApi.importProject).mockRejectedValueOnce({
      response: { data: { message: '场景锁引用了不存在的变量' } },
    })
    const target = { files: [{ text: async () => '{}' }], value: 'story.json' }
    await useHomeProjects().handleImportFile({ target } as unknown as Event)
    expect(ElMessage.error).toHaveBeenCalledWith('场景锁引用了不存在的变量')
    expect(projectApi.getProjects).not.toHaveBeenCalled()
    expect(target.value).toBe('')
  })

  it('确认删除后从列表中移除该项目', async () => {
    const keep = makeProject(1, '保留')
    const removed = makeProject(2, '待删')
    vi.mocked(projectApi.getProjects).mockResolvedValue([keep, removed])
    vi.mocked(confirmAction).mockResolvedValue(true)

    const { projects, fetchProjects, confirmDelete } = useHomeProjects()
    await fetchProjects()
    expect(projects.value).toHaveLength(2)

    await confirmDelete(2)

    expect(projectApi.deleteProject).toHaveBeenCalledWith(2)
    expect(projects.value.map(p => p.project_id)).toEqual([1])
    expect(ElMessage.success).toHaveBeenCalledWith('项目已移入回收站')
  })

  it('取消确认时不调用删除接口，列表保持不变', async () => {
    vi.mocked(projectApi.getProjects).mockResolvedValue([makeProject(1)])
    vi.mocked(confirmAction).mockResolvedValue(false)

    const { projects, fetchProjects, confirmDelete } = useHomeProjects()
    await fetchProjects()
    const snapshot = [...projects.value]

    await confirmDelete(1)

    expect(confirmAction).toHaveBeenCalled()
    expect(projectApi.deleteProject).not.toHaveBeenCalled()
    expect(projects.value).toEqual(snapshot)
  })

  it('删除失败时提示错误并重新拉取服务端列表', async () => {
    vi.mocked(projectApi.getProjects).mockResolvedValue([makeProject(1), makeProject(2)])
    vi.mocked(confirmAction).mockResolvedValue(true)
    vi.mocked(projectApi.deleteProject).mockRejectedValue(new Error('网络异常'))

    const { projects, fetchProjects, confirmDelete } = useHomeProjects()
    await fetchProjects()
    expect(projects.value).toHaveLength(2)

    vi.mocked(projectApi.getProjects).mockResolvedValue([makeProject(1)])
    vi.mocked(projectApi.getProjects).mockClear()

    await confirmDelete(2)
    await flushPromises()

    expect(ElMessage.error).toHaveBeenCalledWith('网络异常')
    expect(projectApi.getProjects).toHaveBeenCalledTimes(1)
    expect(projects.value.map(p => p.project_id)).toEqual([1])
  })

  it('关键词为空时返回全部项目', async () => {
    vi.mocked(projectApi.getProjects).mockResolvedValue([
      makeProject(1, '星海旅人'),
      makeProject(2, '魔法学院'),
    ])

    const { fetchProjects, filteredProjects } = useHomeProjects()
    await fetchProjects()

    expect(filteredProjects.value).toHaveLength(2)
  })

  it('按标题与体裁过滤，且忽略大小写与首尾空格', async () => {
    const byTitle = makeProject(1, 'Star Ocean')
    const byGenre = makeProject(2, '无名')
    byGenre.genre = 'Science Fiction'
    const other = makeProject(3, '森林小屋')

    vi.mocked(projectApi.getProjects).mockResolvedValue([byTitle, byGenre, other])

    const { fetchProjects, keyword, filteredProjects } = useHomeProjects()
    await fetchProjects()

    keyword.value = '  STAR  '
    expect(filteredProjects.value.map(p => p.project_id)).toEqual([1])

    keyword.value = 'science'
    expect(filteredProjects.value.map(p => p.project_id)).toEqual([2])

    keyword.value = '不存在的作品'
    expect(filteredProjects.value).toEqual([])
  })

  it('打开回收站时拉取已删除项目并展示抽屉', async () => {
    vi.mocked(projectApi.getTrashProjects).mockResolvedValue([makeProject(9, '旧稿')])

    const { trashVisible, trashLoading, trashProjects, openTrash } = useHomeProjects()
    openTrash()

    expect(trashVisible.value).toBe(true)
    await flushPromises()

    expect(projectApi.getTrashProjects).toHaveBeenCalledTimes(1)
    expect(trashProjects.value.map(p => p.project_id)).toEqual([9])
    expect(trashLoading.value).toBe(false)
  })

  it('恢复项目后从回收站移除并重新拉取项目列表', async () => {
    vi.mocked(projectApi.getTrashProjects).mockResolvedValue([makeProject(9)])
    vi.mocked(projectApi.getProjects).mockResolvedValue([makeProject(9)])

    const { trashProjects, projects, fetchTrash, fetchProjects, restoreFromTrash } =
      useHomeProjects()
    await fetchTrash()
    await fetchProjects()

    await restoreFromTrash(9)
    await flushPromises()

    expect(projectApi.restoreProject).toHaveBeenCalledWith(9)
    expect(trashProjects.value).toEqual([])
    expect(projects.value.map(p => p.project_id)).toEqual([9])
    expect(ElMessage.success).toHaveBeenCalledWith('项目已恢复')
  })

  it('彻底删除需二次确认，取消时不调用接口', async () => {
    vi.mocked(projectApi.getTrashProjects).mockResolvedValue([makeProject(9)])
    vi.mocked(confirmDanger).mockResolvedValue(false)

    const { trashProjects, fetchTrash, purgeFromTrash } = useHomeProjects()
    await fetchTrash()

    await purgeFromTrash(9)

    expect(confirmDanger).toHaveBeenCalled()
    expect(projectApi.purgeProject).not.toHaveBeenCalled()
    expect(trashProjects.value.map(p => p.project_id)).toEqual([9])
  })

  it('确认彻底删除后从回收站移除该项目', async () => {
    vi.mocked(projectApi.getTrashProjects).mockResolvedValue([makeProject(9), makeProject(10)])
    vi.mocked(confirmDanger).mockResolvedValue(true)

    const { trashProjects, fetchTrash, purgeFromTrash } = useHomeProjects()
    await fetchTrash()

    await purgeFromTrash(10)
    await flushPromises()

    expect(projectApi.purgeProject).toHaveBeenCalledWith(10)
    expect(trashProjects.value.map(p => p.project_id)).toEqual([9])
    expect(ElMessage.success).toHaveBeenCalledWith('项目已彻底删除')
  })
})
