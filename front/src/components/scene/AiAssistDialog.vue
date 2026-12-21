<template>
  <el-dialog
    v-model="visibleModel" :title="dialogTitle" width="min(600px, 94vw)"
    class="ai-dialog" :close-on-click-modal="false" align-center append-to-body
  >
    <template #header="{ titleId, titleClass }">
      <div class="ai-dialog-heading" :id="titleId" :class="titleClass">
        <Feather :size="18" aria-hidden="true" />{{ dialogTitle }}
      </div>
    </template>
    <div class="ai-dialog-content">
      <div>
        <el-radio-group v-model="mode" size="small" :disabled="loading" aria-label="写作方式">
          <el-radio-button value="continue">续写</el-radio-button>
          <el-radio-button value="polish" :disabled="!original.trim()">润色原文</el-radio-button>
        </el-radio-group>
        <p class="ai-scope" v-if="mode === 'polish'">参考前文和当前原文，保留原意。</p>
        <p class="ai-scope" v-else>{{ index === 0 ? '从开场写起，不读取后面的台词。' : '使用本句之前的台词，包含未保存的修改。' }}</p>
        <blockquote v-if="original" class="ai-original">{{ original }}</blockquote>
      </div>
      <section v-if="preview" class="ai-source-panel" aria-label="写作参考">
        <div class="ai-source-options" role="group" aria-label="随前文发送给模型的参考资料">
          <label v-for="item in sources" :key="item.key" :class="{ 'is-checked': referenceOptions[item.key] }">
            <input type="checkbox" :checked="referenceOptions[item.key]" :disabled="loading"
              @change="toggle(item.key)" />
            <component :is="item.icon" :size="15" aria-hidden="true" />{{ item.label }}
          </label>
        </div>
        <details>
          <summary>场景信息与勾选的资料将发给文本模型</summary>
          <ul>
            <li>使用当前场景标题和说明{{ preview.sceneClipped ? '（仅前 800 字）' : '' }}。</li>
            <li v-if="referenceOptions.characters">
              {{ preview.names.length ? '优先参考' + preview.names.join('、') + '。' : '' }}可在创作要求中写出角色全名。含检索补充在内，最多参考 4 位。
            </li>
            <li v-if="referenceOptions.terms">根据创作要求、前文和场景匹配术语及别名，最多 6 条。</li>
            <template v-if="referenceOptions.branches">
              <li v-for="(item, n) in preview.constraints" :key="n">{{ item }}</li>
              <li v-if="!preview.constraints.length && !preview.omittedRules">当前条没有分支或变量规则。</li>
            </template>
          </ul>
        </details>
        <p v-if="referenceOptions.branches && preview.omittedRules" class="ai-source-warning">
          部分分支规则过长、超出数量限制或未加载，本次将略过。
        </p>
      </section>
      <div class="ai-question-section">
        <h4><label for="ai-instructions">创作要求</label></h4>
        <el-input
          id="ai-instructions" v-model="questionModel" type="textarea" :rows="2" :disabled="loading"
          :placeholder="mode === 'polish' ? '例如，让语气更克制，保留停顿' : '例如，让她用一句玩笑掩饰紧张'"
          @keydown.ctrl.enter.prevent="send" @keydown.meta.enter.prevent="send"
        />
      </div>
      <div v-if="count" ref="answerSection" class="ai-answer-section">
        <div class="ai-candidate-nav">
          <h4>候选稿 {{ selected + 1 }} / {{ count }}</h4>
          <div v-if="count > 1">
            <el-button size="small" :disabled="!selected" @click="emit('choose', selected - 1)">上一稿</el-button>
            <el-button size="small" :disabled="selected + 1 >= count" @click="emit('choose', selected + 1)">下一稿</el-button>
          </div>
        </div>
        <div v-if="refs.length || recent != null || references" class="ai-refs" aria-label="本稿参考资料">
          <span class="ai-refs-label" v-if="recent != null">参考 {{ recent }} 条近期原文{{ summarized ? '和较早剧情' : '' }}</span>
          <span v-for="r in refs" :key="r.character_id" class="ai-ref-tag" :title="r.source === 'rag' ? '检索补充的角色' : '参考角色'">
            <UsersRound aria-hidden="true" :size="13" />{{ r.name }}
          </span>
          <span v-for="term in references?.terms" :key="term" class="ai-ref-tag is-term" title="作品术语">
            <BookOpen aria-hidden="true" :size="13" />{{ term }}
          </span>
          <details v-if="references?.constraints.length" class="ai-ref-rules" :key="selected">
            <summary>本稿参考的 {{ references.constraints.length }} 条规则</summary>
            <ul><li v-for="(rule, n) in references.constraints" :key="n">{{ rule }}</li></ul>
          </details>
        </div>
        <el-input
          type="textarea" :autosize="{ minRows: 3, maxRows: 7 }" :model-value="answer"
          aria-label="候选稿正文" placeholder="可直接编辑候选稿"
          @update:model-value="emit('update:answer', $event)"
        />
        <p v-if="hasJump" class="ai-scope">当前条有分支或跳转。插入下一条后，原有连线会保留，请在剧情图中检查新台词能否播放。</p>
      </div>
      <div v-if="loading" class="ai-loading" role="status">
        <span class="ui-spinner ui-spinner-sm"></span>{{ stage || '正在生成…' }}
      </div>
    </div>
    <template #footer>
      <div class="answer-actions">
        <el-button v-if="!count || loading" @click="visibleModel = false">{{ loading ? '停止等待' : '关闭' }}</el-button>
        <el-button :type="count ? 'default' : 'primary'" :loading="loading" :disabled="!question.trim()" @click="send">
          <el-icon v-if="!loading"><RefreshCw v-if="count" aria-hidden="true" /><Send v-else aria-hidden="true" /></el-icon>
          <span>{{ count ? '再生成一稿' : '生成候选稿' }}</span>
        </el-button>
        <template v-if="count && !loading">
          <el-button :disabled="!answer.trim()" @click="emit('apply', 'insert')">插入下一条</el-button>
          <el-button type="primary" :disabled="!answer.trim()" @click="emit('apply', 'replace')">
            {{ original ? '替换当前原文' : '填入当前条' }}
          </el-button>
        </template>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { BookOpen, Feather, GitBranch, RefreshCw, Send, UsersRound } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import type { ContinueStoryResult, StoryReferences } from '@/api/ai'
import type { ReferenceOptions, ReferencePreview } from '@/composables/scene/sceneAiContext'

const props = defineProps<{
  visible: boolean
  index: number | null
  question: string
  answer: string
  refs: ContinueStoryResult['persona_hits']
  referenceOptions: ReferenceOptions
  preview?: ReferencePreview
  references?: StoryReferences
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
  (e: 'update:referenceOptions', value: ReferenceOptions): void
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
const answerSection = ref<HTMLElement>()
const sources = [
  { key: 'characters', label: '角色设定', icon: UsersRound },
  { key: 'terms', label: '项目术语', icon: BookOpen },
  { key: 'branches', label: '分支与变量', icon: GitBranch },
] as const
function toggle(key: keyof ReferenceOptions) {
  emit('update:referenceOptions', { ...props.referenceOptions, [key]: !props.referenceOptions[key] })
}
watch(() => props.count, async (count, old) => {
  if (count > old) {
    await nextTick()
    answerSection.value?.scrollIntoView({ block: 'nearest' })
  }
})
watch(() => props.visible, visible => { if (visible) mode.value = 'continue' })
const dialogTitle = computed(() => 'AI 写作' + (props.index === null ? '' : ' · 第 ' + (props.index + 1) + ' 条'))
function send() {
  if (!props.loading && props.question.trim()) emit('send', mode.value)
}
</script>

<style src="./aiAssistDialog.css"></style>
