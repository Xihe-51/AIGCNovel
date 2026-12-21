import { describe, expect, it } from 'vitest'
import { canEditProject, ownsProject } from '../projectAccess'

describe('创作端项目权限', () => {
  it('作者可以编辑并管理发布，编辑协作者仅可编辑内容', () => {
    expect(canEditProject({ role: 'owner' })).toBe(true)
    expect(ownsProject({ role: 'owner' })).toBe(true)
    expect(canEditProject({ role: 'editor', can_edit: true })).toBe(true)
    expect(ownsProject({ role: 'editor', can_edit: true })).toBe(false)
  })

  it('未获得权限或显式只读时不展示写入口', () => {
    for (const value of [null, {}, { role: 'viewer' }, { role: 'viewer', can_edit: true },
      { role: 'editor', can_edit: false }, { role: 'owner', can_edit: false }] as const) {
      expect(canEditProject(value)).toBe(false)
      expect(ownsProject(value)).toBe(false)
    }
  })
})
