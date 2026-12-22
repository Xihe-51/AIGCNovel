import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import PlayerSaveDialog from '../PlayerSaveDialog.vue'

vi.mock('@/utils/request', () => ({ BASE_URL: '' }))

function mountPanel() {
  return mount(PlayerSaveDialog, {
    props: {
      visible: true, language: 'zh-CN', sceneTitleOf: () => '晚风',
      saves: [{ slot: 1, scene_id: 7, summary: '今夜的风很温柔' }],
    },
    global: { stubs: { 'el-dialog': { template: '<section><slot/></section>' } } },
  })
}

describe('存档与读档面板', () => {
  it('删除使用明确的可访问标签，空槽位只可保存', async () => {
    const panel = mountPanel()
    const [empty, slot] = panel.findAll('.save-slot')
    expect(empty.findAll('button:disabled')).toHaveLength(2)
    expect(slot.get('.save-slot-thumb-title').text()).toBe('晚风')
    expect(slot.get('.save-delete').attributes('aria-label')).toBe('删除 存档 1')
    expect(slot.get('.save-delete svg').attributes('aria-hidden')).toBe('true')
    await slot.get('.save-read').trigger('click')
    expect(panel.emitted('load')).toEqual([[1]])
  })

  it('保存只锁定对应槽位，读档过程锁定整个列表', async () => {
    const panel = mountPanel()
    await panel.setProps({ pendingSlots: new Set([1]) })
    expect(panel.findAll('[aria-busy=true]')).toHaveLength(1)
    expect(panel.findAll('.save-slot')[1].findAll('button:enabled')).toHaveLength(0)
    expect(panel.findAll('.save-slot')[0].findAll('button:enabled')).toHaveLength(1)
    await panel.setProps({ busy: true })
    expect(panel.findAll('button:enabled')).toHaveLength(0)
  })
})
