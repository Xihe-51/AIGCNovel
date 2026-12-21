<template>
  <div ref="rootRef" class="sge-root" :inert="saving || undefined">
    <!-- 工具栏 -->
    <div class="sge-toolbar">
      <div class="sge-info">
        节点级剧情图 · <b>{{ displayNodes.length }}</b>
        <span v-if="sceneFilter" class="sge-filter-total">/ {{ nodes.length }}</span>
        个剧情节点 · <b>{{ displayEdgeCount }}</b> 条分支
        <span v-if="dirty" class="sge-dirty">（有未保存改动）</span>
      </div>
      <div class="sge-tools">
        <el-select
          :model-value="sceneFilter"
          size="small"
          clearable
          placeholder="全部场景"
          class="sge-scene-filter"
          :teleported="false"
          @update:model-value="setSceneFilter"
        >
          <el-option
            v-for="s in sceneOptions"
            :key="s.scene_id"
            :label="`${s.order}. ${s.title}`"
            :value="s.scene_id"
          />
        </el-select>
        <button class="sge-btn" @click="autoLayout">自动布局</button>
        <button class="sge-btn" :disabled="!history.length" title="撤销上一步拓扑/位置调整（Ctrl+Z）" @click="undoTopology">撤销</button>
        <button class="sge-btn" :disabled="!future.length" title="重做（Ctrl+Shift+Z）" @click="redoTopology">重做</button>
        <button class="sge-btn" title="把全部节点缩放平移到可视区域" @click="zoomToFit">适配视图</button>
        <button
          class="sge-btn"
          :disabled="!selectedEdge && !selectedNodeIds.length"
          title="复制选中连线；或复制选中节点的全部出边（Ctrl+C）"
          @click="copyBranches"
        >复制分支</button>
        <button
          class="sge-btn"
          :disabled="!clipboardBranches.length || !selectedNodeId"
          title="把复制的分支挂到当前选中节点（Ctrl+V）"
          @click="pasteBranches"
        >粘贴到节点</button>
        <button class="sge-btn" aria-label="缩小" title="缩小" @click="zoom(-0.1)"><Minus :size="14" aria-hidden="true" /></button>
        <span class="sge-zoom">{{ Math.round(scale * 100) }}%</span>
        <button class="sge-btn" aria-label="放大" title="放大" @click="zoom(0.1)"><Plus :size="14" aria-hidden="true" /></button>
        <button class="sge-btn" @click="resetView">重置视图</button>
        <button class="sge-btn" :disabled="loading || saving" @click="reload">刷新</button>
        <button class="sge-btn primary" :disabled="!dirty || saving" @click="saveTopology">
          {{ saving ? '保存中…' : '保存拓扑' }}
        </button>
      </div>
    </div>

    <div class="sge-body">
      <!-- 画布 -->
      <div
        ref="canvasRef"
        class="sge-canvas"
        @wheel.prevent="onWheel"
        @mousedown="onCanvasDown"
        @mousemove="onCanvasMove"
        @mouseup="onCanvasUp"
        @mouseleave="onCanvasUp"
      >
        <div v-if="loading" class="sge-status">正在加载剧情节点…</div>
        <div v-else-if="!nodes.length" class="sge-status">
          该项目还没有剧情节点，请先在「场景编辑」中创建内容后再打开本编辑器。
        </div>

        <div v-else class="sge-inner" :style="innerStyle">
          <svg class="sge-svg" :width="canvasSize.width" :height="canvasSize.height">
            <g v-for="e in renderEdges" :key="e.key">
              <path
                v-if="e.kind === 'branch'"
                class="sge-edge-hit" :d="e.route.d" fill="none"
                @mousedown.stop @click.stop="selectRenderEdge(e)"
              />
              <path
                :class="['sge-edge', e.kind]"
                :d="e.route.d" fill="none"
                :stroke-dasharray="e.kind === 'sequence' ? '6 4' : ''"
                :marker-end="'url(#' + marker + e.kind + ')'"
              />
            </g>
            <!-- 标签独占上层，穿过此处的其他线段不能盖住或截获点击。 -->
            <template v-for="e in renderEdges" :key="'label-' + e.key">
              <g v-if="e.caption" class="sge-edge-caption" role="button" tabindex="0"
                :aria-label="e.label + (e.caption.locked ? ' · 条件解锁' : '')"
                :transform="`translate(${e.route.x} ${e.route.y})`"
                @keydown.enter.stop.prevent="selectRenderEdge(e)"
                @keydown.space.stop.prevent="selectRenderEdge(e)"
                @mousedown.stop @click.stop="selectRenderEdge(e)">
                <title>{{ e.label }}{{ e.caption.locked ? ' · 条件解锁' : '' }}</title>
                <rect :x="-e.caption.width / 2" y="-10.5" :width="e.caption.width" height="21" rx="10.5" />
                <LockKeyhole v-if="e.caption.locked" :x="6 - e.caption.width / 2" :y="-6" :size="12" aria-hidden="true" />
                <text :x="e.caption.locked ? 7 : 0" y="0.5" text-anchor="middle" dominant-baseline="central" font-size="11">
                  {{ e.caption.label }}
                </text>
              </g>
            </template>

            <line
              v-if="connecting"
              class="sge-edge connect-temp"
              :x1="connectFrom.x" :y1="connectFrom.y"
              :x2="connecting.x" :y2="connecting.y"
              :marker-end="'url(#' + marker + 'branch)'"
            />

            <defs>
              <marker :id="marker + 'branch'" viewBox="0 0 9 7" markerWidth="4.5" markerHeight="3.5" refX="9" refY="3.5" orient="auto">
                <polygon points="0 0, 9 3.5, 0 7" fill="var(--mk-accent, #c9553f)" />
              </marker>
              <marker :id="marker + 'sequence'" markerWidth="9" markerHeight="7" refX="9" refY="3.5" orient="auto">
                <polygon points="0 0, 9 3.5, 0 7" fill="var(--mk-c-d8cbbd, #d8cbbd)" />
              </marker>
            </defs>
          </svg>

          <div
            v-for="n in displayNodes"
            :key="n.content_id"
            class="sge-node"
            role="button"
            tabindex="0"
            :aria-label="`节点 #${n.content_id}`"
            :class="[nodeToneClass(n.content_type), {
              selected: isNodeSelected(n.content_id),
              primary: selectedNodeId === n.content_id,
              hovered: connecting && connecting.hoverId === n.content_id,
            }]"
            :style="{ left: n._x + 'px', top: n._y + 'px', width: NODE_W + 'px' }"
            @mousedown.stop="onNodeDown($event, n)"
            @click.stop="selectByEvent(n, $event)"
            @keydown.enter.prevent="selectByEvent(n, $event)"
            @keydown.space.prevent="selectByEvent(n, $event)"
          >
            <div class="sge-node-head">
              <span class="sge-node-type">
                <component :is="n.content_type === '选择' ? Split : n.content_type === '对话' ? MessageSquareText : BookOpenText" :size="13" aria-hidden="true" />
                {{ n.content_type }}
              </span>
              <span class="sge-node-id">#{{ n.content_id }}</span>
            </div>
            <div class="sge-node-text">{{ snippetText(n.content_text) }}</div>
            <div class="sge-node-meta">{{ n.scene_title }}</div>
            <span
              class="sge-handle"
              title="按住并拖到另一个节点，即可建立分支连线"
              @mousedown.stop.prevent="startConnect($event, n)"
            ></span>
          </div>
        </div>
      </div>

      <!-- 属性 / 编辑面板 -->
      <div class="sge-panel">
        <template v-if="panelMode === 'edge' && selectedEdge">
          <h4 class="sge-panel-title">分支连线</h4>
          <div class="sge-field">
            <label>起点</label>
            <div class="sge-read">{{ nodeLabel(selectedEdge.source_content_id) }}</div>
          </div>
          <div class="sge-field">
            <label>终点</label>
            <div class="sge-read">{{ nodeLabel(selectedEdge.target_content_id) }}</div>
          </div>
          <div class="sge-field">
            <label>选项文案</label>
            <el-input v-model="edgeForm.choice_text" size="small"
              :placeholder="sourceNotChoice ? '留空时自动跳转' : '玩家看到的选项文字（可空）'" />
          </div>
          <div class="sge-field">
            <label>显示条件</label>
            <div v-if="edgeGroupLock" class="sge-read" style="margin-bottom: 6px">
              该连线使用多条件组（{{ selectedEdge.conditions.mode === 'or' ? '任一满足' : '全部满足' }}，{{ (selectedEdge.conditions.items || []).length }} 条）
              —— 请到场景编辑器的「选择项」里修改
            </div>
            <el-select
              v-model="edgeForm.variable"
              size="small"
              clearable
              placeholder="无条件（始终显示）"
              :disabled="edgeGroupLock"
              style="width: 100%"
            >
              <el-option v-for="v in variables" :key="v.variable_id" :label="v.label" :value="v.name" />
            </el-select>
          </div>
          <div v-if="edgeForm.variable" class="sge-cond-row">
            <el-select v-model="edgeForm.op" size="small" style="width: 78px">
              <el-option label="≥" value=">=" />
              <el-option label=">" value=">" />
              <el-option label="≤" value="<=" />
              <el-option label="<" value="<" />
              <el-option label="=" value="==" />
              <el-option label="≠" value="!=" />
            </el-select>
            <el-input-number v-model="edgeForm.value" size="small" :step="1" :controls="false" style="width: 96px" />
            <span class="sge-cond-tip">{{ sourceNotChoice ? '仅当条件成立才自动跳转' : '仅当条件成立才显示该选项' }}</span>
          </div>
          <p v-if="sourceNotChoice" class="sge-warn">{{ edgeForm.choice_text.trim()
            ? '这条连线有选项文案，播放器会跳过它。清空文案即可启用自动跳转。'
            : '播放完该节点后，播放器会沿第一条满足条件且文案为空的连线自动跳转。' }}</p>
          <div class="sge-panel-actions">
            <button class="sge-btn danger" @click="deleteEdge(selectedEdge)">删除连线</button>
            <button class="sge-btn" @click="closePanel">完成</button>
          </div>
        </template>

        <template v-else-if="panelMode === 'node' && selectedNode">
          <h4 class="sge-panel-title">
            {{ selectedNode.content_type }} #{{ selectedNode.content_id }}
          </h4>
          <div class="sge-field">
            <label>所属场景</label>
            <div class="sge-read">{{ selectedNode.scene_title }}（第 {{ selectedNode.scene_order }} 幕）</div>
          </div>
          <div class="sge-field">
            <label>内容</label>
            <div class="sge-read sge-read-text">{{ selectedNode.content_text || '（空）' }}</div>
          </div>
          <div class="sge-field">
            <label>出边 {{ nodeOutEdges.length }} 条</label>
            <div v-if="nodeOutEdges.length" class="sge-edge-list">
              <button type="button" v-for="(e, i) in nodeOutEdges" :key="'oe' + i" class="sge-edge-item" @click="selectEdge(e)">
                <ArrowRight class="sge-edge-arrow" :size="15" aria-hidden="true" />
                <span class="sge-edge-target">{{ nodeLabel(e.target_content_id) }}</span>
                <LockKeyhole v-if="e.conditions" class="sge-edge-cond" :size="13" role="img" aria-label="条件解锁" />
                <span v-if="!e.choice_text?.trim()" class="sge-edge-note">{{ selectedNode.content_type === '选择' ? '无文案' : '自动跳转' }}</span>
              </button>
            </div>
            <div v-else class="sge-read sge-muted">暂无出边（按顺序播放到下一个节点）</div>
          </div>
          <p v-if="selectedNode.content_type !== '选择' && nodeOutEdges.length" class="sge-warn">
            旁白和对话只沿文案为空且满足条件的连线自动跳转，未命中时按顺序播放。
          </p>
          <div class="sge-panel-actions">
            <button class="sge-btn primary" @click="locateInScript(selectedNode)">在脚本中编辑</button>
            <button class="sge-btn" @click="playFromNode(selectedNode)">从此节点试玩</button>
            <button class="sge-btn danger" @click="deleteNodeEdges(selectedNode)">清空该节点出边</button>
            <button class="sge-btn" @click="closePanel">完成</button>
          </div>
        </template>

        <template v-else>
          <h4 class="sge-panel-title">操作提示</h4>
          <div class="sge-help">
            <p>· 拖拽节点可调整位置，位置会自动记忆；按住 Ctrl/Shift 点击可多选并整组拖动。</p>
            <p>· 按住节点右侧的圆点，拖到另一个节点即可新建分支。</p>
            <p>· 点击实线可编辑「选项文案」与「显示条件」，或删除连线。</p>
            <p>· Ctrl+C 复制选中连线/节点的出边，选中目标节点后 Ctrl+V 粘贴为新分支。</p>
            <p>· Ctrl+Z 撤销、Ctrl+Shift+Z 重做；「适配视图」会把全部节点缩放到可视野。</p>
            <p>· 虚线是自然顺序播放（自动生成，不可编辑）。</p>
            <p>· 改完记得点右上角「保存拓扑」写回服务器。</p>
          </div>
          <div class="sge-stats">
            <div><span>节点</span><b>{{ nodes.length }}</b></div>
            <div><span>分支</span><b>{{ edges.length }}</b></div>
            <div><span>场景</span><b>{{ sceneCount }}</b></div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ArrowRight, BookOpenText, LockKeyhole, MessageSquareText, Minus, Plus, Split } from '@lucide/vue'
import { computed, ref, useId } from 'vue'
import { useStoryGraphEditor } from '@/composables/storyGraph/useStoryGraphEditor'
import { NODE_W, nodeToneClass, snippetText } from '@/utils/storyGraph'

const props = withDefaults(defineProps<{ projectId: number; focusContentId?: number | null; active?: boolean }>(), { active: true })

const emit = defineEmits<{
  (e: 'locate', sceneId: number, contentId: number | null): void
  (e: 'saved'): void
}>()

const rootRef = ref<HTMLElement | null>(null)
const marker = 'sge-' + useId() + '-'
const canvasRef = ref<HTMLElement | null>(null)

const controller = useStoryGraphEditor({
  active: () => props.active,
  onSaved: () => emit('saved'),
  projectId: () => props.projectId,
  focusContentId: () => props.focusContentId,
  rootRef,
  getCanvasRect: () => {
    const rect = canvasRef.value?.getBoundingClientRect()
    return rect ? { left: rect.left, top: rect.top } : null
  },
  getViewportSize: () => ({
    width: canvasRef.value?.clientWidth || 0,
    height: canvasRef.value?.clientHeight || 0,
  }),
  locate: (sceneId, contentId) => emit('locate', sceneId, contentId),
})

const {
  nodes,
  edges,
  variables,
  sceneFilter,
  setSceneFilter,
  sceneOptions,
  displayNodes,
  displayEdgeCount,
  sceneCount,
  selectedNode,
  nodeOutEdges,
  sourceNotChoice,
  renderEdges,
  canvasSize,
  connectFrom,
  nodeLabel,
  loading,
  saving,
  dirty,
  selectedNodeId,
  selectedNodeIds,
  selectedEdge,
  panelMode,
  isNodeSelected,
  selectByEvent,
  closePanel,
  history,
  future,
  clipboardBranches,
  edgeForm,
  edgeGroupLock,
  scale,
  innerStyle,
  zoom,
  onWheel,
  zoomToFit,
  resetView,
  connecting,
  onCanvasDown,
  onCanvasMove,
  onCanvasUp,
  onNodeDown,
  startConnect,
  selectRenderEdge,
  autoLayout,
  undoTopology,
  redoTopology,
  copyBranches,
  pasteBranches,
  selectEdge,
  deleteEdge,
  deleteNodeEdges,
  locateInScript,
  playFromNode,
  reload,
  saveTopology,
} = controller

defineExpose({ reload, pending: dirty, busy: computed(() => saving.value || loading.value), savePending: saveTopology })
</script>

<style scoped lang="scss" src="./storyGraphEditor.scss"></style>
