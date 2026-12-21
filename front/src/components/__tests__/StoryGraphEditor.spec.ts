import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import StoryGraphEditor from '@/components/StoryGraphEditor.vue'

vi.mock('@/api/branch', () => ({
  getStoryGraph: async () => ({
    nodes: [1, 2, 3, 4].map(id => ({
      content_id: id, scene_id: id, scene_order: id, scene_title: `场景 ${id}`,
      content_type: id === 1 ? '选择' : '对话', content_text: `正文 ${id}`,
    })),
    edges: [
      { path_id: 11, source_content_id: 1, target_content_id: 2, choice_text: '去海边',
        conditions: { variable: 'trust', op: '>=', value: 5 } },
      { path_id: 12, source_content_id: 1, target_content_id: 3, choice_text: '回到车站' },
      { path_id: 13, source_content_id: 2, target_content_id: 3, choice_text: '' },
    ],
  }),
  batchSaveBranches: vi.fn(),
}))
vi.mock('@/api/variable', () => ({ listVariables: async () => [] }))
vi.mock('@/api/version', () => ({ createProjectVersion: vi.fn() }))

function mountEditor() {
  return mount(StoryGraphEditor, {
    props: { projectId: 7 },
    global: {
      stubs: {
        ElSelect: { template: '<button @click="$emit(\'update:modelValue\', 4)">只看场景 4</button>' },
        ElOption: true, ElInputNumber: true,
        ElInput: {
          props: ['modelValue', 'size'],
          template: '<input :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
        },
      },
    },
  })
}

describe('节点级剧情图', () => {
  let editor: ReturnType<typeof mountEditor>
  afterEach(() => editor.unmount())

  it('条件标签绘制在全部线条之上，点击和键盘切换都打开对应连线', async () => {
    editor = mountEditor()
    await flushPromises()
    expect(editor.findAll('.sge-node-type svg')).toHaveLength(4)
    expect(editor.findAll('.sge-edge-hit')).toHaveLength(3)
    expect(editor.findAll('.sge-edge.sequence')).toHaveLength(1)
    const [locked, direct, jump] = editor.findAll('.sge-edge-caption')
    const hit = editor.findAll('.sge-edge-hit').at(-1)!
    expect(hit.element.compareDocumentPosition(locked.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(locked.attributes('aria-label')).toBe('去海边 · 条件解锁')
    expect(locked.find('svg').exists()).toBe(true)
    expect(direct.find('svg').exists()).toBe(false)
    await locked.get('rect').trigger('click')
    expect(editor.get('.sge-panel-title').text()).toBe('分支连线')
    expect(editor.find('.sge-cond-row').exists()).toBe(true)
    await direct.trigger('keydown', { key: 'Enter' })
    expect(editor.get('input').element.value).toBe('回到车站')
    expect(editor.find('.sge-cond-row').exists()).toBe(false)
    await jump.trigger('keydown', { key: ' ' })
    expect(editor.get('.sge-warn').text()).toContain('自动跳转')
    await editor.get('input').setValue('有文案')
    expect(editor.get('.sge-warn').text()).toContain('播放器会跳过')
  })

  it('筛选后清理隐藏的选中项并居中远端场景，重置时不会变成空画布', async () => {
    editor = mountEditor()
    await flushPromises()
    const canvas = editor.get('.sge-canvas').element
    Object.defineProperties(canvas, { clientWidth: { value: 700 }, clientHeight: { value: 480 } })
    await editor.get('.sge-edge-caption').trigger('click')
    await editor.get('.sge-scene-filter').trigger('click')
    expect(editor.findAll('.sge-node')).toHaveLength(1)
    expect(editor.get('.sge-node').text()).toContain('场景 4')
    expect(editor.get('.sge-panel-title').text()).toBe('操作提示')
    const style = editor.get('.sge-inner').attributes('style')
    expect(style).toContain('translate(-')
    await editor.findAll('button').find(b => b.text() === '重置视图')!.trigger('click')
    expect(editor.get('.sge-inner').attributes('style')).toBe(style)
  })
})
