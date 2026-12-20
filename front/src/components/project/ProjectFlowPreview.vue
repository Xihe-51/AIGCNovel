<template>
  <el-dialog v-model="visibleModel" title="可视化剧情树" width="min(960px, 96vw)" top="6vh"
    class="custom-dialog story-preview" :close-on-click-modal="false" @opened="resetCanvas">
    <div class="feature-preview-content">
      <div class="canvas-toolbar">
        <div class="toolbar-title">
          <span class="project-name" :title="projectTitle">{{ projectTitle || '未命名' }}</span>
          <span class="scene-count">{{ cards.length }} 个场景</span>
        </div>
        <div class="toolbar-actions">
          <div class="zoom-group" role="group" aria-label="画布缩放">
            <button type="button" aria-label="缩小" title="缩小" :disabled="scale <= MIN_SCALE" @click="zoom(scale - 0.1)">
              <ZoomOut :size="17" aria-hidden="true" />
            </button>
            <button class="zoom-value" type="button" title="恢复原始比例" @click="zoom(1)">{{ Math.round(scale * 100) }}%</button>
            <button type="button" aria-label="放大" title="放大" :disabled="scale >= MAX_SCALE" @click="zoom(scale + 0.1)">
              <ZoomIn :size="17" aria-hidden="true" />
            </button>
          </div>
          <button type="button" class="tool-btn" title="重置布局并适配视图" aria-label="重置布局" @click="resetCanvas">
            <Scan :size="16" aria-hidden="true" />重置
          </button>
          <button type="button" class="tool-btn" aria-label="刷新" title="刷新" :disabled="loading" @click="loadFlow()">
            <RefreshCw :class="{ 'is-loading': loading }" :size="15" aria-hidden="true" />刷新
          </button>
          <button type="button" class="tool-btn primary" @click="emit('open-node-editor')">
            <Workflow :size="16" aria-hidden="true" />节点级编辑
          </button>
        </div>
      </div>
      <div ref="canvas" class="flow-canvas-wrapper" :aria-busy="loading"
        :style="{ '--node-w': CARD_W + 'px', '--node-h': CARD_H + 'px' }"
        @wheel.prevent="handleWheel" @pointerdown="beginDrag($event)" @pointermove="onMove"
        @pointerup="endDrag" @pointercancel="endDrag" @lostpointercapture="endDrag">
        <div v-if="loading" class="canvas-status" role="status">
          <LoaderCircle class="is-loading" :size="26" aria-hidden="true" />正在加载剧情树…
        </div>
        <div v-else-if="!cards.length" class="canvas-status" role="status">
          <BookOpenText :size="30" aria-hidden="true" />
          {{ failed ? '场景读取失败，请刷新重试' : '暂无场景，请先在场景编辑中新建场景' }}
        </div>
        <div v-else class="flow-canvas-inner"
          :style="{ transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})` }">
          <svg class="flow-svg" width="1" height="1" aria-hidden="true">
            <defs>
              <marker v-for="kind in ['branch', 'sequence']" :key="kind" :id="marker + kind"
                markerWidth="7" markerHeight="8" refX="6" refY="4" orient="auto">
                <path d="M1 1 L5.5 4 L1 7" :class="['arrow', kind]" />
              </marker>
            </defs>
            <g v-for="edge in paths" :key="edge.key">
              <path :d="edge.d" :class="['link', edge.kind]" :marker-end="'url(#' + marker + edge.kind + ')'" />
              <text v-if="edge.label" :x="edge.x" :y="edge.y" text-anchor="middle">
                <title>{{ edge.label }}</title>{{ edge.label.length > 6 ? edge.label.slice(0, 5) + '…' : edge.label }}
              </text>
            </g>
          </svg>
          <button v-for="node in cards" :key="node.id" type="button" class="flow-node"
            :class="[node.kind, { selected: selected?.id === node.id, unreachable: node.unreachable }]"
            :aria-pressed="selected?.id === node.id" :title="node.title + ' · ' + sceneLabels[node.kind]"
            :style="{ left: node.x + 'px', top: node.y + 'px' }"
            @pointerdown.stop="beginDrag($event, node)" @click.stop="selected = node">
            <span class="node-icon"><component :is="icons[node.kind]" :size="21" aria-hidden="true" /></span>
            <span class="node-text">
              <span class="node-heading"><span class="node-label">{{ node.title }}</span><span class="node-order">#{{ node.order }}</span></span>
              <span class="node-kind">{{ sceneLabels[node.kind] }}<span v-if="node.unreachable"> · 未走到</span></span>
            </span>
          </button>
        </div>
      </div>
      <div class="flow-legend">
        <span><i class="legend-stroke branch"></i>玩家选择</span>
        <span><i class="legend-stroke"></i>顺序播放</span>
        <span v-if="fallback" class="fallback">暂时按场景顺序展示</span>
        <span class="flow-hint">拖动画布或场景，点击查看详情</span>
      </div>
      <div v-if="selected" class="node-props-panel" aria-live="polite">
        <component :is="icons[selected.kind]" :size="18" aria-hidden="true" />
        <strong>{{ selected.title }}</strong>
        <span>第 {{ selected.order }} 幕 · 场景 ID {{ selected.id }}</span>
        <span>{{ selected.detail }}</span>
        <button type="button" aria-label="关闭详情" @click="selected = null"><X :size="16" aria-hidden="true" /></button>
      </div>
      <div v-if="validation" class="story-check-panel">
        <div class="check-head">
          <span class="check-title">剧情链校验</span>
          <el-tag :type="validation.ok ? (validation.warnings.length ? 'warning' : 'success') : 'danger'" size="small">
            {{ validation.errors.length ? validation.errors.length + ' 个问题' : validation.warnings.length ? validation.warnings.length + ' 条提醒' : '结构正常' }}
          </el-tag>
          <span class="check-stats">
            节点 {{ validation.summary.nodes }} · 分支 {{ validation.summary.edges }} ·
            结局 {{ validation.summary.endings }} · 路径 {{ validation.summary.path_count < 0 ? '—' : validation.summary.path_count }} ·
            覆盖率 {{ Math.round((validation.summary.coverage || 0) * 100) }}%
          </span>
        </div>
        <div v-for="(issue, i) in validation.errors" :key="'err'+i" class="check-item error">{{ issue.message }}</div>
        <div v-for="(issue, i) in validation.warnings" :key="'warn'+i" class="check-item warn">{{ issue.message }}</div>
        <div v-if="!validation.errors.length && !validation.warnings.length" class="check-ok">
          <CircleCheck :size="15" aria-hidden="true" />未发现死循环、孤立节点或未配置分支的选择节点
        </div>
      </div>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, useId, watch } from 'vue'
import { BookOpenText, CircleCheck, Clapperboard, Flag, LoaderCircle, RefreshCw, Scan, Split, Workflow, X, ZoomIn, ZoomOut } from '@lucide/vue'
import { getScenes } from '@/api/scenes'
import { getStoryGraph, type StoryValidation } from '@/api/branch'
import { buildSceneFlow, CARD_H, CARD_W, flowPath, layoutCards, sceneLabels, type SceneCard } from '@/utils/sceneFlow'
import { MAX_SCALE, MIN_SCALE } from '@/utils/storyGraph'

const props = defineProps<{ visible: boolean; projectId: number; projectTitle: string }>()
const emit = defineEmits<{ (e: 'update:visible', value: boolean): void; (e: 'open-node-editor'): void }>()
const visibleModel = computed({ get: () => props.visible, set: value => emit('update:visible', value) })
const marker = 'story-' + useId() + '-'
const icons = { start: Clapperboard, middle: BookOpenText, branch: Split, ending: Flag }
const canvas = ref<HTMLElement>()
const selected = ref<SceneCard | null>(null)
const cards = ref<SceneCard[]>([])
const links = shallowRef<ReturnType<typeof buildSceneFlow>['links']>([])
const paths = computed(() => {
  const byId = new Map(cards.value.map(card => [card.id, card]))
  return links.value.map(link => ({
    key: link.from + '-' + link.to, kind: link.branch ? 'branch' : 'sequence',
    label: link.choices.join(' / '),
    ...flowPath(byId.get(link.from)!, byId.get(link.to)!),
  }))
})
const loading = ref(false)
const failed = ref(false)
const fallback = ref(false)
const validation = shallowRef<StoryValidation>()
const scale = ref(1)
const offset = ref({ x: 0, y: 0 })

function zoom(target: number, x = (canvas.value?.clientWidth ?? 0) / 2, y = (canvas.value?.clientHeight ?? 0) / 2) {
  const value = Math.max(MIN_SCALE, Math.min(MAX_SCALE, target))
  const ratio = value / scale.value
  offset.value = { x: x - (x - offset.value.x) * ratio, y: y - (y - offset.value.y) * ratio }
  scale.value = value
}
function handleWheel(e: WheelEvent) {
  const rect = canvas.value!.getBoundingClientRect()
  zoom(scale.value * Math.exp(-e.deltaY * 0.001), e.clientX - rect.left, e.clientY - rect.top)
}

let drag: { id: number; x: number; y: number; node?: SceneCard } | null = null
function beginDrag(e: PointerEvent, node?: SceneCard) {
  if (e.button !== 0 || drag) return
  const point = node || offset.value
  const factor = node ? scale.value : 1
  drag = { id: e.pointerId, x: e.clientX - point.x * factor, y: e.clientY - point.y * factor, node }
  const target = e.currentTarget as HTMLElement
  target.setPointerCapture?.(e.pointerId)
}
function onMove(e: PointerEvent) {
  if (!drag || drag.id !== e.pointerId) return
  const point = drag.node || offset.value
  const factor = drag.node ? scale.value : 1
  point.x = (e.clientX - drag.x) / factor
  point.y = (e.clientY - drag.y) / factor
}
function endDrag(e: PointerEvent) {
  if (drag?.id === e.pointerId) drag = null
}
function resetCanvas() {
  selected.value = null
  drag = null
  if (!canvas.value || !cards.value.length) return
  const { clientWidth: w, clientHeight: h } = canvas.value
  const cols = Math.min(cards.value.length, w < 476 ? 1 : w < 700 ? 2 : 3)
  layoutCards(cards.value, cols)
  const width = cards.value[cols - 1].x + CARD_W
  const height = cards.value[cards.value.length - 1].y + CARD_H
  scale.value = Math.max(cols === 1 ? 0.94 : 0.72, Math.min(1, (w - 40) / width, (h - 46) / height))
  offset.value = { x: (w - width * scale.value) / 2, y: Math.max(44, (h - height * scale.value) / 2) }
}
let requestId = 0
async function loadFlow() {
  const id = ++requestId
  loading.value = true
  failed.value = false
  validation.value = undefined
  selected.value = null
  try {
    const [scenes, graph] = await Promise.all([getScenes(props.projectId), getStoryGraph(props.projectId).catch(() => null)])
    if (id !== requestId) return
    const flow = buildSceneFlow(scenes, graph)
    cards.value = flow.cards
    links.value = flow.links
    fallback.value = !graph
    validation.value = graph?.validation
  } catch {
    if (id !== requestId) return
    cards.value = []
    links.value = []
    failed.value = true
  } finally {
    if (id === requestId) {
      loading.value = false
      await nextTick()
      if (id === requestId) resetCanvas()
    }
  }
}
watch([() => props.visible, () => props.projectId], ([open]) => {
  if (open) void loadFlow()
  else requestId++
}, { immediate: true })
let observer: ResizeObserver | undefined
watch(canvas, el => {
  observer?.disconnect()
  if (el && typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(resetCanvas)
    observer.observe(el)
  }
})
onBeforeUnmount(() => { requestId++; observer?.disconnect() })
</script>

<style scoped lang="scss" src="./projectFlowPreview.scss"></style>
