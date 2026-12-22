import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { getStoryRegression, type StoryRegression } from '@/api/patrol'
import HealthRegressionDialog from '@/components/health/HealthRegressionDialog.vue'

vi.mock('@/api/patrol', () => ({ getStoryRegression: vi.fn() }))

function report(): StoryRegression {
  const trace = { path_id: 8, from: 19, scene_id: 3, choice_text: '取钥匙' }
  return {
    summary: {
      state_count: 12, path_count: -1, node_total: 11, node_visited: 10, node_pct: 91,
      ending_total: 2, ending_reached: 1, locked_scene_count: 1, gated_choice_count: 1, dead_end_count: 1,
      skipped_node_count: 1, capped: false, loop_count: 1, closed_loop_count: 0, fallback_jump_count: 1,
    },
    endings: {
      reached: [{ ending_id: 1, title: '进城', content_id: 56, scene_id: 9, step_count: 6,
        choice_count: 2, choices: [trace, trace] }],
      missed: [{ ending_id: 2, title: '走失', content_id: 77, conditions: 'trust ≥ 7' }],
    },
    dead_ends: [{ scene_id: 2, scene_title: '码头', content_id: 3, text: '分叉', reason: '无法选择' }],
    loops: [{ scene_id: 4, scene_title: '回廊', content_id: 5, text: '再来', closed: false,
      cycle: [5, 6, 5], length: 3, choices: [trace] }],
    gated_choices: [{ ...trace, conditions: '目标台词要求 trust ≥ 3' }],
    fallback_jumps: [{ ...trace, target_content_id: 6, conditions: '目标场景要求 trust ≥ 1' }],
    locked_scenes: [{ scene_id: 6, title: '封锁', conditions: 'trust ≥ 1' }],
    unvisited_nodes: [{ content_id: 10, scene_id: 6, scene_title: '封锁', text: '没走到' }],
  }
}

async function mountReport(data = report()) {
  vi.mocked(getStoryRegression).mockResolvedValueOnce(data)
  const wrapper = mount(HealthRegressionDialog, {
    props: { visible: true, projectId: 7, nodeSceneMap: { 77: 10 } },
    global: { stubs: {
      'el-dialog': { template: '<div><slot/><slot name="footer"/></div>' },
      'el-button': { template: '<button><slot/></button>' },
    } },
  })
  await flushPromises()
  return wrapper
}

describe('全分支试玩报告', () => {
  beforeEach(() => vi.resetAllMocks())
  it('保留多次经过同一选项的次序，点击即可关闭弹窗并定位来源', async () => {
    const wrapper = await mountReport()
    expect(getStoryRegression).toHaveBeenCalledWith(7)
    expect(wrapper.findAll('.trace button').map(b => b.text())).toEqual(['1取钥匙', '2取钥匙'])
    await wrapper.get('.trace button').trigger('click')
    expect(wrapper.emitted('locate')).toEqual([[3, 19]])
    expect(wrapper.emitted('update:visible')).toEqual([[false]])
  })

  it('区分有出口的回路、卡住的路线和自动跳转失败，并列出未覆盖原因', async () => {
    const wrapper = await mountReport()
    await wrapper.get('.row').trigger('click')
    expect(wrapper.emitted('locate')).toEqual([[10, 77]])
    const tabs = wrapper.findAll('.switcher button')
    await tabs[1].trigger('click')
    expect(wrapper.text()).toContain('有出口')
    expect(wrapper.text()).toContain('#5 → #6 → #5')
    expect(wrapper.get('.trace button').text()).toBe('1取钥匙')
    expect(wrapper.text()).toContain('无法选择')
    expect(wrapper.text()).toContain('目标场景要求 trust ≥ 1')
    await tabs[2].trigger('click')
    expect(wrapper.text()).toContain('目标台词要求 trust ≥ 3')
    expect(wrapper.text()).toContain('没走到')
    await wrapper.findAll('.row')[1].trigger('click')
    expect(wrapper.emitted('locate')?.at(-1)).toEqual([6, null])
  })

  it('推演中断时不宣称永久锁定，实际数量和展示上限分开', async () => {
    const data = report()
    data.summary.capped = true
    data.summary.ending_total = 101
    const wrapper = await mountReport(data)
    expect(wrapper.text()).toContain('部分结果')
    expect(wrapper.text()).toContain('100（展示前 1 条）')
    expect(wrapper.text()).not.toContain('永远')
    expect(wrapper.findAll('.metrics b')[2].text()).toBe('—')
  })
})
