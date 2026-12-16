<template>
  <el-dialog
    v-model="visibleModel" :title="dialogTitle" width="min(600px, 94vw)"
    class="ai-dialog" :close-on-click-modal="false" append-to-body
  >
    <div class="ai-dialog-content">
      <div>
        <el-radio-group v-model="mode" size="small" :disabled="loading" aria-label="写作方式">
          <el-radio-button value="continue">续写</el-radio-button>
          <el-radio-button value="polish" :disabled="!original.trim()">润色原文</el-radio-button>
        </el-radio-group>
        <p class="ai-scope" v-if="mode === 'polish'">参考前文和当前原文，保留原意。</p>
        <p class="ai-scope" v-else>{{ index === 0 ? '从开场写起，不读取后面的台词。' : '只参考本场景中这条之前的台词，包括未保存的修改。' }}</p>
        <blockquote v-if="original" class="ai-original">{{ original }}</blockquote>
      </div>
      <div class="ai-question-section">
        <h4>创作要求</h4>
        <el-input
          v-model="questionModel" type="textarea" :rows="3" :disabled="loading"
          :placeholder="mode === 'polish' ? '例如，让语气更克制，保留停顿' : '例如，让她用一句玩笑掩饰紧张'"
          @keydown.ctrl.enter.prevent="send" @keydown.meta.enter.prevent="send"
        />
      </div>
      <div v-if="count" class="ai-answer-section">
        <div class="ai-candidate-nav">
          <h4>候选稿 {{ selected + 1 }} / {{ count }}</h4>
          <div v-if="count > 1">
            <el-button size="small" :disabled="!selected" @click="emit('choose', selected - 1)">上一稿</el-button>
            <el-button size="small" :disabled="selected + 1 >= count" @click="emit('choose', selected + 1)">下一稿</el-button>
          </div>
        </div>
        <div v-if="refs.length || recent != null" class="ai-refs">
          <span class="ai-refs-label" v-if="recent != null">参考 {{ recent }} 条近期原文{{ summarized ? '和较早剧情' : '' }}</span>
          <el-tag v-for="r in refs" :key="r.character_id" size="small" effect="plain" class="ai-ref-tag">{{ r.name }}</el-tag>
        </div>
        <el-input
          type="textarea" :autosize="{ minRows: 3, maxRows: 7 }" :model-value="answer"
          aria-label="候选稿正文" placeholder="可直接编辑候选稿"
          @update:model-value="emit('update:answer', $event)"
        />
        <p v-if="hasJump" class="ai-scope">当前条有分支或跳转。插入下一条后，原有连线会保留，请在剧情图中检查新台词能否播放。</p>
        <div class="answer-actions">
          <el-button size="small" :disabled="loading || !answer.trim()" @click="emit('apply', 'insert')">插入下一条</el-button>
          <el-button size="small" type="success" :disabled="loading || !answer.trim()" @click="emit('apply', 'replace')">
            {{ original ? '替换当前原文' : '填入当前条' }}
          </el-button>
        </div>
      </div>
      <div v-if="loading" class="ai-loading" role="status">
        <span class="ui-spinner ui-spinner-sm"></span>{{ stage || '正在生成…' }}
      </div>
    </div>
    <template #footer>
      <div class="dialog-footer">
        <el-button @click="visibleModel = false">{{ loading ? '停止等待' : '关闭' }}</el-button>
        <el-button type="primary" :loading="loading" :disabled="!question.trim()" @click="send">
          <el-icon><Promotion /></el-icon>{{ count ? '再生成一稿' : '生成候选稿' }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Promotion } from '@element-plus/icons-vue'

const props = defineProps<{
  visible: boolean
  index: number | null
  question: string
  answer: string
  refs: any[]
  loading: boolean
  stage: string
  original: string
  hasJump: boolean
  count: number
  selected: number
  recent?: number
  summarized: boolean
}>()
const emit = defineEmits<{
  (e: 'update:visible', value: boolean): void
  (e: 'update:question', value: string): void
  (e: 'update:answer', value: string): void
  (e: 'choose', value: number): void
  (e: 'send', mode: 'continue' | 'polish'): void
  (e: 'apply', mode: 'replace' | 'insert'): void
}>()
const visibleModel = computed({
  get: () => props.visible,
  set: value => emit('update:visible', value),
})
const questionModel = computed({
  get: () => props.question,
  set: value => emit('update:question', value),
})
const mode = ref<'continue' | 'polish'>('continue')
watch(() => props.visible, visible => { if (visible) mode.value = 'continue' })
const dialogTitle = computed(() => 'AI 写作' + (props.index === null ? '' : ' · 第 ' + (props.index + 1) + ' 条'))
function send() {
  if (!props.loading && props.question.trim()) emit('send', mode.value)
}
</script>

<style src="./aiAssistDialog.css"></style>
