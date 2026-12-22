<template>
  <div v-if="trace.choices?.length" class="trace" aria-label="按顺序选择">
    <template v-for="(step, index) in trace.choices" :key="index">
      <ChevronRight v-if="index" :size="13" aria-hidden="true" />
      <button
        type="button" :disabled="!source(step)"
        :title="`定位到选择节点 #${step.from}`"
        @click="emit('locate', source(step), step.from)"
      >
        <span>{{ index + 1 }}</span>{{ step.choice_text || '选项 #' + step.path_id }}
      </button>
    </template>
    <small v-if="(trace.choice_count || 0) > trace.choices.length">
      另有 {{ (trace.choice_count || 0) - trace.choices.length }} 次选择
    </small>
  </div>
</template>

<script setup lang="ts">
import { ChevronRight } from '@lucide/vue'
import type { RouteChoice, RouteTrace } from '@/api/patrol'
const props = defineProps<{ trace: RouteTrace; nodeSceneMap: Record<number, number> }>()
const emit = defineEmits<{ (e: 'locate', sceneId: number, contentId: number): void }>()
const source = (step: RouteChoice) => step.scene_id || props.nodeSceneMap[step.from]
</script>

<style scoped>
.trace { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; color: var(--mk-ink-2); margin-top: 10px; }
.trace button {
  display: flex; align-items: center; text-align: start; max-width: 100%; gap: 7px; min-height: 32px;
  border: 1px solid var(--mk-line-2); background: var(--mk-sky-soft); color: var(--mk-indigo-2);
  cursor: pointer; border-radius: 5px; padding: 5px 9px; font: inherit; font-size: 13px; overflow-wrap: anywhere;
}
.trace button:hover { border-color: currentColor; }
.trace button:focus-visible { outline: 2px solid var(--mk-accent); outline-offset: 2px; }
.trace button:disabled { cursor: default; opacity: .7; }
.trace span { font-variant-numeric: tabular-nums; font-size: 11px; opacity: .85; }
</style>
