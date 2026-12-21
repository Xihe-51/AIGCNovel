import type { Project } from '@/api/project'

type Access = Pick<Project, 'role' | 'can_edit'> | null | undefined

/** 统一使用项目详情返回的成员权限。只读标记优先，权限未加载时不展示写操作。 */
export function canEditProject(project: Access): boolean {
  if (!project || project.role === 'viewer' || project.can_edit === false) return false
  return project.role === 'owner' || project.role === 'editor' || project.can_edit === true
}

export function ownsProject(project: Access): boolean {
  return project?.role === 'owner' && canEditProject(project)
}
