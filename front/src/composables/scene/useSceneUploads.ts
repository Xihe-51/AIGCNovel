/**
 * 素材上传：背景图 / 背景音乐 / 语音统一走 uploadSceneFile（用 file_type 分流）。
 *
 * 上传成功后直接写回 scene / dialogues 的对应字段，并把原始响应透传给
 * el-upload 的 onSuccess / onError，组件里只保留「哪个槽位传给谁」的接线。
 */
import { ElMessage } from 'element-plus'
import type { Ref } from 'vue'
import { uploadSceneFile } from '@/api/scenes'
import { formatErrorMessage } from '@/utils/errorMessage'

/** 组装上传表单：文件 + 项目 + 文件类型。纯函数。 */
export const buildSceneUploadForm = (
  file: any,
  projectId: string | number | null | undefined,
  fileType: string
) => {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('project_id', String(projectId ?? ''))
  formData.append('file_type', fileType)
  return formData
}

export interface SceneUploadsContext {
  projectId: Ref<string | number>
  scene: Ref<any>
  dialogues: Ref<any[]>
  markDirty?: () => void
}

export function useSceneUploads(ctx: SceneUploadsContext) {
  const { projectId, scene, dialogues } = ctx

  const runUpload = async (
    params: any,
    fileType: string,
    label: string,
    apply: (url: any) => void
  ) => {
    try {
      const formData = buildSceneUploadForm(params?.file, projectId.value, fileType)
      const response = await uploadSceneFile(formData)
      if (!response?.success) throw new Error(response?.message || `${label}上传失败`)
      if (!response.data?.url) throw new Error('未返回素材地址')
      apply(response.data.url)
      ElMessage.success(`${label}上传成功`)
      params?.onSuccess?.(response)
    } catch (err: any) {
      console.error(`${label}上传失败:`, err)
      ElMessage.error(formatErrorMessage(`${label}上传失败`, err))
      params?.onError?.(err)
    }
  }

  const handleBackgroundUpload = (params: any) =>
    runUpload(params, 'image', '背景图', (url) => {
      scene.value.background_url = url
    })

  const handleMusicUpload = (params: any) =>
    runUpload(params, 'audio', '背景音乐', (url) => {
      scene.value.music_url = url
    })

  const handleVoiceUpload = (params: any, index: number) => {
    // 上传期间可能重排、删除或改写台词。只给原来那一句绑定录音。
    const target = dialogues.value[index]
    const text = target?.content_text
    const previous = target?.voice_url
    const pid = projectId.value
    const sid = scene.value?.scene_id
    return runUpload(params, 'voice', '语音', (url) => {
      if (!target) return
      if (pid !== projectId.value || sid !== scene.value?.scene_id ||
          !dialogues.value.includes(target) || target.content_text !== text || target.voice_url !== previous) {
        throw new Error('台词或配音已变化，未关联录音，请核对后重试')
      }
      target.voice_url = url
      ctx.markDirty?.()
    })
  }

  return { handleBackgroundUpload, handleMusicUpload, handleVoiceUpload }
}
