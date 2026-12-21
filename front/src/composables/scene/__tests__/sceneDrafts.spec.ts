import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ElMessage } from 'element-plus'
import { createSceneDrafts, scenesWithDrafts } from '../sceneDrafts'

vi.mock('element-plus', () => ({ ElMessage: { warning: vi.fn() } }))

const login = (identity: number) =>
  localStorage.setItem('token', 'test.' + btoa(JSON.stringify({ identity })) + '.test')
const scope = { sceneId: () => 13, projectId: () => 7 }
const editor = () => createSceneDrafts(scope, 'settings')

describe('本机草稿的账号与窗口隔离', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    login(1)
  })

  it('同一场景两个窗口各自备份，保存任一窗口不清除另一份', () => {
    const first = editor()
    const second = editor()
    first.save({ title: '左' })
    second.save({ title: '右' })
    first.save({ title: '左侧新稿' })
    expect(Object.keys(localStorage).filter(k => k.includes('scene-draft'))).toHaveLength(2)
    second.clear()
    expect(editor().latest()?.data.title).toBe('左侧新稿')
    expect(createSceneDrafts(scope, 'script').latest()).toBeNull()
    expect(scenesWithDrafts(7)).toEqual(new Set(['13']))
    first.clear()
    expect(scenesWithDrafts(7).size).toBe(0)
  })

  it('不同账号和项目不共享草稿，旧窗口卸载时仍归原账号，迟到确认不能接管', () => {
    const first = editor()
    first.save({ title: '第一版' })
    const reading = editor()
    const record = reading.latest()!
    expect(scenesWithDrafts(8).size).toBe(0)
    login(2)
    expect(editor().latest()).toBeNull()
    expect(scenesWithDrafts(7).size).toBe(0)
    expect(reading.adopt(record)).toBe(false)
    first.save({ title: '原账号离开' })
    editor().save({ title: '新账号' })
    login(1)
    expect(editor().latest()?.data.title).toBe('原账号离开')
    expect(reading.adopt(record)).toBe(false)
    login(2)
    expect(editor().latest()?.data.title).toBe('新账号')
  })

  it('不接管没有归属的历史草稿，也不以游客身份写入', () => {
    localStorage.setItem('scene-draft:13', '保留')
    expect(editor().latest()).toBeNull()
    localStorage.removeItem('token')
    expect(editor().save({ title: '未登录' })).toBe(false)
    expect(localStorage.getItem('scene-draft:13')).toBe('保留')
    expect(localStorage.length).toBe(1)
  })

  it('空间不足时保留旧稿并只提示一次', () => {
    const current = editor()
    current.save({ title: '原来的' })
    const full = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('full') })
    try {
      expect(current.save({ title: '新稿' })).toBe(false)
      expect(current.save({ title: '又一稿' })).toBe(false)
      expect(ElMessage.warning).toHaveBeenCalledTimes(1)
      expect(editor().latest()?.data.title).toBe('原来的')
    } finally { full.mockRestore() }
  })
})
