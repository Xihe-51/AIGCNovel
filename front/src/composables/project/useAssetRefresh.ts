import { inject, provide, ref, watch } from 'vue'
import type { InjectionKey, Ref } from 'vue'
import type { PublishEditor } from './usePublishPreparation'

const notifyKey: InjectionKey<() => void> = Symbol('asset refresh')

/** 素材地址变化后刷新场景和剧情图。正在编辑的内容要等保存完成，不能直接卸载。 */
export function provideAssetRefresh(
  reloadScenes: () => void,
  editors: Array<{ editor: Ref<PublishEditor | null>; refresh: () => void }>,
) {
  const generation = ref(0)
  for (const { editor, refresh } of editors) {
    let rendered = 0
    watch([generation, () => !!editor.value?.busy || !!editor.value?.pending], ([version, blocked]) => {
      if (!blocked && version !== rendered) {
        rendered = version
        refresh()
      }
    }, { flush: 'post' })
  }
  provide(notifyKey, () => {
    reloadScenes()
    generation.value++
  })
}

export const useAssetRefresh = () => inject(notifyKey, () => {})
