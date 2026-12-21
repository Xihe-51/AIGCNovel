<template>
  <el-dialog
    :model-value="visible" title="协作成员" width="min(570px, 94vw)"
    class="project-members-dialog" append-to-body align-center destroy-on-close
    :show-close="!busy" :close-on-press-escape="!busy" :close-on-click-modal="!busy"
    @update:model-value="emit('update:visible', $event)"
  >
    <div class="members" :aria-busy="busy || loading">
      <p v-if="loading" role="status">正在读取成员列表…</p>
      <div v-else-if="loadError" role="alert" class="load-error">
        <span>{{ loadError }}</span>
        <button type="button" @click="load">重试</button>
      </div>
      <template v-else>
        <p v-if="actionError" ref="warning" class="action-error" role="alert" tabindex="-1">{{ actionError }}</p>
        <form v-if="canManage" class="add-member" @submit.prevent="add">
          <label for="member-email">添加协作者</label>
          <div class="controls">
            <input
              id="member-email" v-model.trim="email" :disabled="busy" type="email"
              placeholder="对方的注册邮箱" maxlength="100" autocomplete="off" required
            />
            <select v-model="role" :disabled="busy" aria-label="新成员权限">
              <option value="viewer">只读</option>
              <option value="editor">可编辑</option>
            </select>
            <button class="add" type="submit" :disabled="busy || !email">
              <UserRoundPlus :size="15" aria-hidden="true" />添加
            </button>
          </div>
          <p>添加后立即生效，不发送邮件。只有作者可以发布作品和管理成员。</p>
        </form>
        <p v-else>仅作品作者可以添加成员或更改权限。</p>
        <div class="list-heading">
          <span>项目成员 · {{ members.length }}</span>
          <button type="button" :disabled="busy" @click="load">
            <RefreshCw :size="14" aria-hidden="true" />刷新
          </button>
        </div>
        <ul class="member-list">
          <li v-for="member in members" :key="member.user_id">
            <span class="initial" aria-hidden="true">{{ initial(member) }}</span>
            <div class="identity">
              <div class="name-line">
                <strong>{{ displayName(member) }}</strong>
                <span class="badge" :class="member.role">{{ roleNames[member.role] }}</span>
              </div>
              <span v-if="member.email" class="email">{{ member.email }}</span>
            </div>
            <div v-if="canManage && !member.is_owner" class="actions">
              <button type="button" class="change" :disabled="busy" @click="change(member)"
                :aria-label="`将 ${displayName(member)} 改为${roleNames[otherRole(member)]}`">
                改为{{ roleNames[otherRole(member)] }}
              </button>
              <button type="button" class="remove" :disabled="busy" @click="remove(member)"
                :aria-label="`移除 ${displayName(member)}`">移除</button>
            </div>
          </li>
        </ul>
      </template>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { RefreshCw, UserRoundPlus } from '@lucide/vue'
import { ElMessage } from 'element-plus'
import {
  listProjectMembers, addProjectMember, changeMemberRole, removeProjectMember,
  type MemberRole, type ProjectMember,
} from '@/api/projectMembers'
import { confirmAction, confirmDanger } from '@/utils/confirm'
import { formatErrorMessage } from '@/utils/errorMessage'

const props = defineProps<{ visible: boolean; projectId: number; projectTitle: string; canManage: boolean }>()
const emit = defineEmits<{ (e: 'update:visible', value: boolean): void }>()
const roleNames = { owner: '作者', editor: '可编辑', viewer: '只读' }
const otherRole = (m: ProjectMember) => m.role === 'editor' ? 'viewer' : 'editor'
const displayName = (m: ProjectMember) => m.username || `用户 #${m.user_id}`
const initial = (m: ProjectMember) => Array.from(displayName(m))[0]?.toUpperCase()
const account = (m: ProjectMember) => `${displayName(m)}（${m.email || '#' + m.user_id}）`
const members = ref<ProjectMember[]>([])
const email = ref('')
const role = ref<MemberRole>('viewer')
const loadError = ref('')
const actionError = ref('')
const warning = ref<HTMLElement>()
const loading = ref(false)
const busy = ref(false)
let generation = 0

async function load() {
  if (!props.visible || busy.value) return
  const token = ++generation
  loading.value = true
  loadError.value = ''
  try {
    const data = await listProjectMembers(props.projectId)
    if (token === generation) members.value = data
  } catch (err) {
    if (token === generation) loadError.value = formatErrorMessage('读取成员失败', err)
  } finally {
    if (token === generation) loading.value = false
  }
}

watch(() => [props.visible, props.projectId, props.canManage], () => {
  generation++
  members.value = []
  actionError.value = ''
  email.value = ''
  role.value = 'viewer'
  busy.value = false
  if (props.visible) void load()
}, { immediate: true })
onBeforeUnmount(() => { generation++ })

// 不在确认或网络请求期间切换角色。离开项目后，旧确认框和旧回包均失效。
async function run(confirm: () => Promise<boolean>, submit: (id: number) => Promise<unknown>, success: string, adding = false) {
  if (!props.canManage || !props.visible || busy.value || loading.value || loadError.value) return
  const token = generation
  const id = props.projectId
  busy.value = true
  actionError.value = ''
  let refresh = true
  try {
    if (!await confirm() || token !== generation) return
    await submit(id)
    if (token !== generation) return
    if (adding) resetForm()
    ElMessage.success(success)
  } catch (err: any) {
    if (token !== generation) return
    actionError.value = formatErrorMessage('未能更新成员', err)
    const status = err?.response?.status
    refresh = [403, 404, 409].includes(status)
    if (adding && status === 409) resetForm()
  } finally {
    if (token === generation) busy.value = false
  }
  if (refresh) await load()
  await nextTick()
  warning.value?.focus()
}

function resetForm() {
  email.value = ''
  role.value = 'viewer'
}

function add() {
  const address = email.value.trim()
  const requested = role.value
  if (!address) return
  if (members.value.some(m => m.email?.toLowerCase() === address.toLowerCase())) {
    ElMessage.warning('对方已在成员列表中，请直接查看或调整权限')
    return
  }
  return run(
    () => confirmAction(`将 ${address} 添加到《${props.projectTitle}》？对方将立即可以${requested === 'editor' ? '查看并编辑' : '查看'}项目内容。`,
      { title: '确认添加协作者', confirmButtonText: '确认添加' }),
    id => addProjectMember(id, address, requested), '已添加协作者', true,
  )
}

function change(member: ProjectMember) {
  if (member.is_owner) return
  const next = otherRole(member)
  return run(
    () => confirmAction(`将 ${account(member)} 在《${props.projectTitle}》中的权限从「${roleNames[member.role]}」改为「${roleNames[next]}」？`,
      { title: '更改协作权限', confirmButtonText: '确认更改' }),
    id => changeMemberRole(id, member, next), '已更新协作权限',
  )
}

function remove(member: ProjectMember) {
  if (member.is_owner) return
  return run(
    () => confirmDanger(`将 ${account(member)} 移出《${props.projectTitle}》？对方将失去协作权限，已保存的内容会保留。`,
      { title: '移除协作者', confirmButtonText: '确认移除' }),
    id => removeProjectMember(id, member), '已移除协作者',
  )
}
</script>

<style scoped lang="scss" src="./projectMembersDialog.scss"></style>
