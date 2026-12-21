import request from '@/utils/request'

export type MemberRole = 'viewer' | 'editor'
export interface ProjectMember {
  member_id: number | null
  user_id: number
  username: string | null
  email: string | null
  role: MemberRole | 'owner'
  is_owner: boolean
}

const path = (id: number) => `/project/${id}/members`
const expected = (member: ProjectMember) => ({
  expected_role: member.role, expected_member_id: member.member_id,
})

export async function listProjectMembers(id: number): Promise<ProjectMember[]> {
  return (await request.get(path(id))).data.data
}

export async function addProjectMember(id: number, email: string, role: MemberRole): Promise<ProjectMember> {
  return (await request.post(path(id), { email, role, create_only: true })).data.data
}

export async function changeMemberRole(id: number, member: ProjectMember, role: MemberRole): Promise<ProjectMember> {
  return (await request.put(`${path(id)}/${member.user_id}`, { ...expected(member), role })).data.data
}

export async function removeProjectMember(id: number, member: ProjectMember): Promise<void> {
  await request.delete(`${path(id)}/${member.user_id}`, { params: expected(member) })
}
