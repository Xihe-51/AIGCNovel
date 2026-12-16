<template>
  <!-- 大项目只挂载可见选项。保留不变的数字 ID，便于跨场景选择。 -->
  <el-select-v2
    v-if="options.length > 60" v-bind="$attrs" :options="options"
    :model-value="modelValue" filterable size="small" @change="emit('change', $event)"
  />
  <el-select
    v-else v-bind="$attrs" :model-value="modelValue" filterable size="small"
    @change="emit('change', $event)"
  >
    <el-option v-for="item in options" :key="item.value" :label="item.label" :value="item.value" />
  </el-select>
</template>

<script setup lang="ts">
defineOptions({ inheritAttrs: false })
defineProps<{ options: { label: string; value: number }[]; modelValue?: number | string | null }>()
const emit = defineEmits<{ (e: 'change', value: any): void }>()
</script>
