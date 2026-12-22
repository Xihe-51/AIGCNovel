import { describe, expect, it, vi } from 'vitest'
import { render, type VNode } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useProjectExport } from '@/composables/home/useProjectExport'
import type { Project } from '@/api/project'
import request from '@/utils/request'
import { downloadFile } from '@/utils/download'

vi.mock('@/utils/request', () => ({ default: { get: vi.fn() } }))
vi.mock('@/utils/download', () => ({ downloadFile: vi.fn(), DOCX_MIME: 'docx' }))
vi.mock('element-plus', () => ({
  ElMessage: { info: vi.fn(), error: vi.fn(), success: vi.fn() },
  ElMessageBox: { alert: vi.fn().mockResolvedValue('confirm') },
}))

const project = { project_id: 5, title: '桥上的信' } as Project
const details = {
  message: '有 2 个本地素材不可用，请补齐或替换后再导出。',
  data: { missing_assets: [
    { where: '立绘差分层', url: '/static/表情.png', reason: '文件缺失' },
    { where: '台词配音', url: '/static/雨声.mp3', reason: '文件不可读' },
  ] },
}

describe('主页静态网页包导出', () => {
  it('解码 Blob 错误体并在可滚动的清单中逐项显示位置、原因与文件名', async () => {
    // jsdom 的 Blob 未实现浏览器的 text() 方法。
    const errorBlob = Object.assign(new Blob([JSON.stringify(details)], { type: 'application/json' }),
      { text: async () => JSON.stringify(details) })
    vi.mocked(request.get).mockRejectedValueOnce({ response: { status: 422, data: errorBlob } })
    await useProjectExport().handleExport(project, 'static')
    expect(request.get).toHaveBeenCalledWith('/project/project/5/static_export', { responseType: 'blob' })
    expect(downloadFile).not.toHaveBeenCalled()
    expect(ElMessage.success).not.toHaveBeenCalled()
    const message = vi.mocked(ElMessageBox.alert).mock.calls[0][0] as VNode
    const host = document.createElement('div')
    render(message, host)
    expect(host.textContent).toContain(details.message)
    expect(host.querySelectorAll('li')).toHaveLength(2)
    for (const asset of details.data.missing_assets) {
      expect(host.textContent).toContain(asset.url)
      expect(host.textContent).toContain(asset.reason)
      expect(host.textContent).toContain(asset.where)
    }
  })

  it('JSON 错误和播放器未构建均不下载伪装成 zip 的文件', async () => {
    vi.mocked(request.get).mockResolvedValueOnce({ data: { message: '播放器未构建' } })
    await useProjectExport().handleExport(project, 'static')
    expect(downloadFile).not.toHaveBeenCalled()
    expect(ElMessage.error).toHaveBeenCalledWith('导出失败：播放器未构建')
  })

  it('收到完整 ZIP 时沿用项目名称下载', async () => {
    const blob = new Blob(['PK'], { type: 'application/zip' })
    vi.mocked(request.get).mockResolvedValueOnce({ data: blob })
    await useProjectExport().handleExport(project, 'static')
    expect(downloadFile).toHaveBeenCalledWith(blob, '桥上的信-网页版.zip', 'application/zip')
    expect(ElMessage.success).toHaveBeenCalledWith('导出成功')
  })
})

describe('按结局导出 Word', () => {
  it.each(['novel', 'audio', 'storyboard'] as const)('%s 无法到达指定结局时展示具体原因并允许改选', async format => {
    vi.clearAllMocks()
    const problem = '未能触发指定结局，请检查剧情锁'
    const blob = Object.assign(new Blob(['{}'], { type: 'application/json' }), {
      text: async () => JSON.stringify({ message: problem }),
    })
    vi.mocked(request.get).mockRejectedValueOnce({ response: { status: 422, data: blob } })
    const state = useProjectExport()
    state.exportTarget.value = project
    state.exportFormat.value = format
    state.exportEndingId.value = 8
    state.exportDialogVisible.value = true
    await state.confirmFormatExport()
    expect(request.get).toHaveBeenCalledWith('/project/project/5/export', {
      responseType: 'blob', params: {
        format: { novel: 'novel_docx', audio: 'audio_script', storyboard: 'storyboard_docx' }[format],
        ending_id: 8,
      },
    })
    expect(downloadFile).not.toHaveBeenCalled()
    expect(ElMessage.error).toHaveBeenCalledWith(expect.stringContaining(problem))
    expect(state.exportDialogVisible.value).toBe(true)
    expect(state.exporting.value).toBe(false)
    const file = new Blob(['PK'], { type: 'application/octet-stream' })
    vi.mocked(request.get).mockResolvedValueOnce({ data: file })
    await state.confirmFormatExport()
    expect(downloadFile).toHaveBeenCalledWith(file, expect.stringMatching(/\.docx$/), 'docx')
    expect(state.exportDialogVisible.value).toBe(false)
  })

  it('未收到有效文档时禁止把错误页当作 Word 下载', async () => {
    vi.clearAllMocks()
    vi.mocked(request.get).mockResolvedValueOnce({ data: new Blob(['not found'], { type: 'text/html' }) })
    await useProjectExport().handleExport(project, 'docx')
    expect(downloadFile).not.toHaveBeenCalled()
    expect(ElMessage.error).toHaveBeenCalledWith(expect.stringContaining('未收到有效的 Word 文档'))
  })
})
