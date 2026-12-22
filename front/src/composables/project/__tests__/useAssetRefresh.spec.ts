import { defineComponent, h, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { provideAssetRefresh, useAssetRefresh } from '../useAssetRefresh'

it('替换引用后保持未保存编辑器，待保存完成再刷新，多个修改只需重载一次', async () => {
  const script = ref({ busy: false, pending: true, savePending: vi.fn() })
  const graph = ref({ busy: false, pending: false, savePending: vi.fn() })
  const reloadScenes = vi.fn()
  const reloadScript = vi.fn()
  const reloadGraph = vi.fn()
  const child = defineComponent({
    setup() {
      const notify = useAssetRefresh()
      return () => h('button', { onClick: notify })
    },
  })
  const view = mount(defineComponent({
    setup() {
      provideAssetRefresh(reloadScenes, [
        { editor: script, refresh: reloadScript },
        { editor: graph, refresh: reloadGraph },
      ])
      return () => h(child)
    },
  }))
  await view.get('button').trigger('click')
  await view.get('button').trigger('click')
  expect(reloadScenes).toHaveBeenCalledTimes(2)
  expect(reloadGraph).toHaveBeenCalledTimes(2)
  expect(reloadScript).not.toHaveBeenCalled()
  script.value.busy = true
  script.value.pending = false
  await nextTick()
  expect(reloadScript).not.toHaveBeenCalled()
  script.value.busy = false
  await nextTick()
  expect(reloadScript).toHaveBeenCalledTimes(1)
  expect(script.value.savePending).not.toHaveBeenCalled()
  script.value.pending = true
  await nextTick()
  script.value.pending = false
  await nextTick()
  expect(reloadScript).toHaveBeenCalledTimes(1)
  view.unmount()
})
