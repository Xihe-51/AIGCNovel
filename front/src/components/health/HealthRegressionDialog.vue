<template>
  <el-dialog v-model="visibleModel" title="全分支试玩" width="min(760px, 94vw)"
    class="route-report-dialog" append-to-body align-center>
    <div v-if="loading" role="status">正在从项目初始值推演各条路线…</div>
    <div v-else-if="error" role="alert">{{ error }}</div>
    <div v-else-if="data && stats" class="report">
      <p class="intro">按已保存的剧本和变量初始值推演，不计入读者存档、点击耗时或跨周目进度。</p>
      <div class="metrics">
        <div><b>{{ stats.ending_reached }} / {{ stats.ending_total }}</b><span>已走到的结局</span></div>
        <div><b>{{ stats.node_pct }}%</b><span>节点覆盖</span></div>
        <div><b>{{ pathLabel }}</b><span>路线总数</span></div>
        <div :class="{ danger: stats.closed_loop_count }">
          <b>{{ stats.capped ? '—' : stats.closed_loop_count ?? '—' }}</b><span>无出口循环</span>
        </div>
      </div>
      <p v-if="stats.capped" class="notice" role="status">
        <Info :size="16" aria-hidden="true" />推演达到上限，以下是部分结果。未覆盖的内容仍可能走到，暂不判断循环出口。
      </p>
      <p v-else-if="stats.loop_count" class="notice">
        <Repeat2 :size="16" aria-hidden="true" />发现 {{ stats.loop_count }} 处回路。重复绕行次数不固定，路线总数不作统计。
      </p>
      <p v-else-if="!stats.node_total" class="notice">还没有可试玩的台词。</p>
      <p v-else-if="!stats.node_visited" class="notice">从开头无法进入任何节点，请检查剧情锁和台词条件。</p>
      <div class="switcher" role="group" aria-label="推演结果">
        <button v-for="entry in sections" :key="entry.key" type="button"
          :aria-pressed="section === entry.key" @click="section = entry.key">
          {{ entry.label }} <span>{{ entry.count }}</span>
        </button>
      </div>
      <div class="report-body" :key="section">
        <template v-if="section === 'endings'">
          <p v-if="!stats.ending_total" class="empty">项目还没有登记结局。可在项目详情的「结局」中添加。</p>
          <template v-if="data.endings.reached.length">
            <p class="hint">每个结局展示一条最短走法。点击选项或结局可定位到剧本。</p>
            <article v-for="e in data.endings.reached" :key="e.ending_id">
              <button class="location" type="button" :disabled="!endingScene(e)" @click="locate(endingScene(e), e.content_id)">
                <Flag :size="16" aria-hidden="true" /><strong>{{ e.title }}</strong>
                <small v-if="e.step_count">{{ e.step_count }} 步 · {{ e.choice_count }} 次选择</small>
                <LocateFixed :size="15" aria-hidden="true" />
              </button>
              <RegressionTrace :trace="e" :node-scene-map="nodeSceneMap" @locate="locate" />
            </article>
            <p v-if="data.endings.reached.length < stats.ending_reached" class="hint">
              已展示前 {{ data.endings.reached.length }} 个可达结局。
            </p>
          </template>
          <template v-if="data.endings.missed.length">
            <h4>本次未走到 · {{ countLabel(data.endings.missed.length, stats.ending_total - stats.ending_reached) }}</h4>
            <button v-for="e in data.endings.missed" :key="e.ending_id" type="button"
              class="row" :disabled="!endingScene(e)" @click="locate(endingScene(e), e.content_id)">
              <Flag :size="15" aria-hidden="true" />
              <span>{{ e.title }} <small v-if="e.conditions">{{ e.conditions }}</small></span>
              <LocateFixed :size="15" aria-hidden="true" />
            </button>
          </template>
        </template>
        <template v-else-if="section === 'obstacles'">
          <p v-if="!obstacleCount" class="empty">本次未发现卡点、回路或自动跳转受阻。</p>
          <template v-if="data.loops?.length">
            <h4>回路 · {{ countLabel(data.loops.length, stats.loop_count) }}</h4>
            <article v-for="(loop, i) in data.loops" :key="i">
              <button type="button" class="location" @click="locate(loop.scene_id, loop.content_id)">
                <span class="badge" :class="{ danger: loop.closed }">{{ loop.closed ? '无出口' : '有出口' }}</span>
                <strong>{{ loop.scene_title }} · {{ loop.text || '#' + loop.content_id }}</strong>
                <LocateFixed :size="15" aria-hidden="true" />
              </button>
              <small>{{ loop.cycle.map(id => '#' + id).join(' → ') }}{{ loop.length > loop.cycle.length ? ' …' : '' }}</small>
              <RegressionTrace :trace="loop" :node-scene-map="nodeSceneMap" @locate="locate" />
            </article>
          </template>
          <template v-if="data.dead_ends.length">
            <h4>未触发结局的终点 · {{ countLabel(data.dead_ends.length, stats.dead_end_count) }}</h4>
            <article v-for="(d, i) in data.dead_ends" :key="i">
              <button class="location" type="button" @click="locate(d.scene_id, d.content_id)">
                <CircleAlert :size="16" aria-hidden="true" /><strong>{{ d.scene_title }} · {{ d.text || '场景末尾' }}</strong>
                <LocateFixed :size="15" aria-hidden="true" />
              </button>
              <small>{{ d.reason }}</small>
              <RegressionTrace :trace="d" :node-scene-map="nodeSceneMap" @locate="locate" />
            </article>
          </template>
          <template v-if="data.fallback_jumps?.length">
            <h4>自动跳转受阻，已顺序播放 · {{ countLabel(data.fallback_jumps.length, stats.fallback_jump_count) }}</h4>
            <button v-for="jump in data.fallback_jumps" :key="jump.path_id" type="button" class="row"
              @click="locate(jump.scene_id || nodeSceneMap[jump.from], jump.from)">
              <CornerDownRight :size="16" aria-hidden="true" />
              <span>#{{ jump.from }} → #{{ jump.target_content_id }}<small>{{ jump.conditions }}</small></span>
              <LocateFixed :size="15" aria-hidden="true" />
            </button>
          </template>
        </template>
        <template v-else>
          <p v-if="!gapCount" class="empty">本次已覆盖全部节点，没有发现未解锁的场景或选项。</p>
          <template v-if="data.gated_choices.length">
            <h4>未满足的选项 · {{ countLabel(data.gated_choices.length, stats.gated_choice_count) }}</h4>
            <button v-for="c in data.gated_choices" :key="c.path_id" class="row" type="button"
              @click="locate(c.scene_id || nodeSceneMap[c.from], c.from)">
              <GitBranch :size="16" aria-hidden="true" />
              <span>{{ c.choice_text || '选项 #' + c.path_id }} · #{{ c.from }}<small>{{ c.conditions }}</small></span>
              <LocateFixed :size="15" aria-hidden="true" />
            </button>
          </template>
          <template v-if="data.locked_scenes.length">
            <h4>本次未解锁的场景 · {{ countLabel(data.locked_scenes.length, stats.locked_scene_count) }}</h4>
            <button v-for="s in data.locked_scenes" :key="s.scene_id" type="button" class="row" @click="locate(s.scene_id)">
              <LockKeyhole :size="16" aria-hidden="true" />
              <span>{{ s.title }}<small>{{ s.conditions }}</small></span>
              <LocateFixed :size="15" aria-hidden="true" />
            </button>
          </template>
          <template v-if="data.unvisited_nodes.length">
            <h4>未走到的节点 · {{ countLabel(data.unvisited_nodes.length, stats.node_total - stats.node_visited) }}</h4>
            <button v-for="n in data.unvisited_nodes" :key="n.content_id" type="button" class="row"
              @click="locate(n.scene_id, n.content_id)">
              <span class="badge">#{{ n.content_id }}</span><span>{{ n.scene_title }} · {{ n.text }}</span>
              <LocateFixed :size="15" aria-hidden="true" />
            </button>
          </template>
        </template>
      </div>
      <div class="footnote">共推演 {{ stats.state_count }} 个状态，走到 {{ stats.node_visited }} / {{ stats.node_total }} 个节点</div>
    </div>
    <template #footer>
      <el-button @click="visibleModel = false">关闭</el-button>
      <el-button type="primary" :loading="loading" @click="run">重新推演</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { CircleAlert, CornerDownRight, Flag, GitBranch, Info, LocateFixed, LockKeyhole, Repeat2 } from '@lucide/vue'
import { getStoryRegression, type StoryRegression, type RegressionEnding } from '@/api/patrol'
import { useHealthReport } from '@/composables/project/useHealthReport'
import RegressionTrace from './RegressionTrace.vue'

const props = defineProps<{
  visible: boolean
  projectId: string | number
  nodeSceneMap: Record<number, number>
}>()
const emit = defineEmits<{
  (e: 'update:visible', value: boolean): void
  (e: 'locate', sceneId: number, contentId: number | null): void
}>()
const visibleModel = computed({
  get: () => props.visible,
  set: (value: boolean) => emit('update:visible', value),
})
const { loading, data, error, run } = useHealthReport<StoryRegression>({
  projectId: () => props.projectId,
  fetch: getStoryRegression,
  errorLabel: '推演失败',
})
const stats = computed(() => data.value?.summary)
const pathLabel = computed(() => {
  const summary = stats.value
  if (!summary || summary.capped || summary.path_count < 0) return '—'
  if (summary.path_count_limited) return '≥10 亿'
  return summary.path_count.toLocaleString('zh-CN')
})
const obstacleCount = computed(() => (stats.value?.loop_count || 0) + (stats.value?.dead_end_count || 0)
  + (stats.value?.fallback_jump_count || 0))
const gapCount = computed(() => stats.value
  ? stats.value.node_total - stats.value.node_visited + stats.value.gated_choice_count + stats.value.locked_scene_count : 0)
const sections = computed(() => [
  { key: 'endings', label: '结局路线', count: stats.value?.ending_total || 0 },
  { key: 'obstacles', label: '卡点与回路', count: obstacleCount.value },
  { key: 'gaps', label: '未覆盖内容', count: gapCount.value },
] as const)
const section = ref<'endings' | 'obstacles' | 'gaps'>('endings')
const countLabel = (shown: number, total = shown) => shown < total ? `${total}（展示前 ${shown} 条）` : String(total)
const endingScene = (e: RegressionEnding) => e.scene_id ?? (e.content_id ? props.nodeSceneMap[e.content_id] : undefined)
const locate = (sceneId?: number, contentId?: number | null) => {
  if (!sceneId) return
  visibleModel.value = false
  emit('locate', Number(sceneId), contentId ?? null)
}
watch([() => props.visible, () => props.projectId], ([open]) => {
  if (open) {
    section.value = 'endings'
    void run()
  }
}, { immediate: true })
</script>

<style scoped lang="scss" src="./healthRegressionDialog.scss"></style>
