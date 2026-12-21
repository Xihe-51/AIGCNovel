import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { confirmAction } from '@/utils/confirm'
import { scenesWithDrafts } from '../scene/sceneDrafts'

export interface PublishEditor {
  pending: boolean
  busy: boolean
  savePending: () => Promise<boolean>
}

export function usePublishPreparation(
  editors: () => PublishEditor[],
  scenes: () => Array<{ scene_id: number | string; title: string }>,
  projectId: string | number,
) {
  const preparing = ref(false)
  const ready = () => editors().every(editor => !editor.pending && !editor.busy)

  // 不在当前编辑器里的草稿可能来自其他场景或标签页，不能擅自提交或清除。
  const remainingDrafts = () => {
    const ids = scenesWithDrafts(projectId)
    return scenes().filter(scene => ids.has(String(scene.scene_id)))
  }

  const prepare = async () => {
    if (preparing.value) return false
    preparing.value = true
    try {
      const active = editors()
      if (active.some(editor => editor.busy)) {
        ElMessage.warning('编辑器正在加载或保存，请完成后再发布')
        return false
      }
      if (active.some(editor => editor.pending)) {
        const confirmed = await confirmAction(
          '剧本、场景设置或剧情图还有未保存的修改。保存完成后再检查发布内容。',
          { title: '发布前保存', confirmButtonText: '保存并检查', cancelButtonText: '返回编辑' }
        )
        if (!confirmed) return false
        for (const editor of active) {
          if (editor.pending && !(await editor.savePending())) return false
        }
      }
      if (!ready()) {
        ElMessage.warning('仍有改动未保存，请核对后重新发布')
        return false
      }
      const drafts = remainingDrafts()
      if (drafts.length) {
        const names = drafts.slice(0, 3).map(s => s.title || '#' + s.scene_id).join('、')
        const confirmed = await confirmAction(
          `本机还有 ${drafts.length} 个场景的草稿（${names}）。这些草稿不会进入发布版。是否只检查已保存的内容？`,
          { title: '还有本地草稿', confirmButtonText: '检查已保存内容', cancelButtonText: '返回编辑' }
        )
        if (!confirmed) return false
      }
      return ready()
    } catch {
      ElMessage.error('发布前保存失败，请核对改动后重试')
      return false
    } finally {
      preparing.value = false
    }
  }
  return { prepare, preparing, ready }
}
