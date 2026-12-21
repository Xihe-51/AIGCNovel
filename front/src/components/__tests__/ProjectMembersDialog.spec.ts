import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import request from '@/utils/request'
import { confirmAction, confirmDanger } from '@/utils/confirm'
import { ElMessage } from 'element-plus'
import ProjectMembersDialog from '@/components/project/ProjectMembersDialog.vue'

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), put: vi.fn(), post: vi.fn(), delete: vi.fn() } }))
vi.mock('@/utils/confirm', () => ({ confirmAction: vi.fn(), confirmDanger: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn() } }))

const author = { user_id: 3, member_id: null, username: '风', email: 'f@example.com', role: 'owner', is_owner: true }
const reader = { user_id: 8, member_id: 15, username: '渡', email: 'd@example.com', role: 'viewer', is_owner: false }
const reply = (data: unknown) => ({ data: { success: true, data } })
const mountDialog = (canManage = true) => mount(ProjectMembersDialog, {
  props: { visible: true, projectId: 7, projectTitle: '桥上有封信', canManage },
  global: { stubs: {
    'el-dialog': { template: '<div><slot /></div>' },
  } },
})

describe('项目协作成员', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(request.get).mockResolvedValue(reply([author, reader]))
    vi.mocked(request.post).mockResolvedValue(reply(reader))
    vi.mocked(request.put).mockResolvedValue(reply(reader))
    vi.mocked(confirmAction).mockResolvedValue(true)
    vi.mocked(confirmDanger).mockResolvedValue(true)
  })

  it('只有作者可操作，且不能对作者本人操作', async () => {
    const wrapper = mountDialog(false)
    await flushPromises()
    expect(wrapper.findAll('li')).toHaveLength(2)
    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.find('.actions').exists()).toBe(false)
    await wrapper.setProps({ canManage: true })
    await flushPromises()
    expect(wrapper.findAll('.actions')).toHaveLength(1)
    expect(wrapper.find('li').find('.actions').exists()).toBe(false)
  })

  it('添加默认只读，去重、取消和二次确认时不会重复提交或降级既有成员', async () => {
    const wrapper = mountDialog()
    await flushPromises()
    const form = wrapper.get('form')
    expect(wrapper.get('select').element.value).toBe('viewer')
    await wrapper.get('input').setValue(' D@example.com ')
    await form.trigger('submit')
    expect(confirmAction).not.toHaveBeenCalled()
    expect(ElMessage.warning).toHaveBeenCalled()
    vi.mocked(confirmAction).mockResolvedValueOnce(false)
    await wrapper.get('input').setValue(' new@example.com ')
    await form.trigger('submit')
    await flushPromises()
    expect(request.post).not.toHaveBeenCalled()
    await wrapper.get('select').setValue('editor')
    await form.trigger('submit')
    await flushPromises()
    expect(request.post).toHaveBeenCalledTimes(1)
    expect(request.post).toHaveBeenCalledWith('/project/7/members', {
      email: 'new@example.com', role: 'editor', create_only: true,
    })
    expect(wrapper.get('select').element.value).toBe('viewer')
    expect(wrapper.get('input').element.value).toBe('')
  })

  it('修改权限和移除都需确认，携带原始成员编号及角色，冲突后展示最新列表', async () => {
    const wrapper = mountDialog()
    await flushPromises()
    vi.mocked(request.put).mockRejectedValueOnce({ response: { status: 409, data: { message: '需要刷新' } } })
    vi.mocked(request.get).mockResolvedValueOnce(reply([author, { ...reader, role: 'editor' }]))
    await wrapper.get('.change').trigger('click')
    await flushPromises()
    expect(request.put).toHaveBeenCalledWith('/project/7/members/8', {
      role: 'editor', expected_member_id: 15, expected_role: 'viewer',
    })
    expect(ElMessage.success).not.toHaveBeenCalled()
    expect(wrapper.get('[role="alert"]').text()).toContain('需要刷新')
    expect(wrapper.get('.change').text()).toBe('改为只读')
    vi.mocked(confirmDanger).mockResolvedValueOnce(false)
    await wrapper.get('.remove').trigger('click')
    await flushPromises()
    expect(request.delete).not.toHaveBeenCalled()
    vi.mocked(request.get).mockResolvedValueOnce(reply([author]))
    await wrapper.get('.remove').trigger('click')
    await flushPromises()
    expect(request.delete).toHaveBeenCalledWith('/project/7/members/8', {
      params: { expected_member_id: 15, expected_role: 'editor' },
    })
    expect(wrapper.findAll('li')).toHaveLength(1)
  })

  it('网络失败可重试，旧项目请求返回时不会覆盖新项目成员', async () => {
    let finish!: (data: any) => void
    vi.mocked(request.get).mockRejectedValueOnce(new Error('暂时断网'))
      .mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const wrapper = mountDialog()
    await flushPromises()
    expect(wrapper.text()).toContain('暂时断网')
    await wrapper.get('.load-error button').trigger('click')
    await wrapper.setProps({ projectId: 9 })
    await flushPromises()
    finish(reply([]))
    await flushPromises()
    expect(request.get).toHaveBeenLastCalledWith('/project/9/members')
    expect(wrapper.findAll('li')).toHaveLength(2)
  })

  it('确认期间离开项目时不再提交旧操作', async () => {
    let finish!: (ok: boolean) => void
    vi.mocked(confirmAction).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    const wrapper = mountDialog()
    await flushPromises()
    await wrapper.get('.change').trigger('click')
    expect(wrapper.get('.remove').attributes('disabled')).toBeDefined()
    await wrapper.setProps({ visible: false })
    finish(true)
    await flushPromises()
    expect(request.put).not.toHaveBeenCalled()
  })
})
