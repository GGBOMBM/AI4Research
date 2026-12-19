<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowLeft,
  ArrowRight,
  CircleCloseFilled,
  InfoFilled,
  Refresh,
  WarningFilled,
} from '@element-plus/icons-vue'
import QuotaCard from '@/components/QuotaCard.vue'
import { createTask } from '@/api/tasks'
import { useAuthStore } from '@/stores/auth'
import type { TaskCreatePayload } from '@/types'
import { formatQuotaReset } from '@/utils/datetime'
import {
  getErrorMessage,
  getErrorStatus,
  isUnauthorizedError,
  isUncertainRequestError,
} from '@/utils/errors'
import { parseKeywordInput } from '@/utils/format'
import { createIdempotencyKey } from '@/utils/idempotency'

const MAX_QUESTION_LENGTH = 2000
const MIN_QUESTION_LENGTH = 3
const MAX_KEYWORDS = 20
const MAX_KEYWORD_LENGTH = 100
const REFERENCE_COUNT_MIN = 2
const REFERENCE_COUNT_MAX = 200

interface ExamplePrompt {
  title: string
  question: string
  keywords: string
}

const examples: ExamplePrompt[] = [
  {
    title: '检索增强生成在学术综述中的可靠性',
    question:
      '检索增强生成（RAG）在学术文献综述中的可靠性如何？请梳理其证据支撑、方法局限与改进方向。',
    keywords: '检索增强生成, 大语言模型, 文献综述, 引用核验',
  },
  {
    title: '多模态大模型的可解释性研究进展',
    question:
      '多模态大模型在医学影像诊断中的可解释性研究进展如何？现有方法在临床可信度方面还存在哪些不足？',
    keywords: '多模态大模型, 医学影像, 可解释性',
  },
  {
    title: 'AI 辅助写作对科研诚信的影响',
    question:
      '生成式人工智能辅助学术写作对科研诚信有哪些影响？现有文献提出了哪些治理与声明规范？',
    keywords: '生成式人工智能, 学术写作, 科研诚信',
  },
]

const router = useRouter()
const auth = useAuthStore()

const question = ref('')
const keywordInput = ref('')
const referenceCountInput = ref('')
const questionError = ref('')
const submitError = ref('')
const submitting = ref(false)
const quotaBlocked = ref(false)
const quotaLoading = ref(true)
const quotaError = ref('')
const idempotencyKey = ref<string | null>(null)
const idempotencySignature = ref<string | null>(null)

const parsedKeywords = computed(() => parseKeywordInput(keywordInput.value))

const keywordError = computed(() => {
  if (parsedKeywords.value.length > MAX_KEYWORDS) {
    return `关键词最多 ${MAX_KEYWORDS} 个，请精简后重试。`
  }
  const tooLong = parsedKeywords.value.find((keyword) => keyword.length > MAX_KEYWORD_LENGTH)
  if (tooLong) {
    return `单个关键词请控制在 ${MAX_KEYWORD_LENGTH} 个字符以内。`
  }
  return ''
})

const quotaExhausted = computed(() => quotaBlocked.value || auth.quota?.remaining === 0)
const quotaLimit = computed(() => {
  const raw = auth.quota?.limit
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw <= 0) return 3
  return Math.floor(raw)
})
const resetText = computed(() => formatQuotaReset(auth.quota?.resets_at))

const referenceCountError = computed(() => {
  const raw = referenceCountInput.value.trim()
  if (!raw) return ''
  if (!/^\d+$/.test(raw)) return '请输入整数。'
  const value = Number(raw)
  if (value < REFERENCE_COUNT_MIN || value > REFERENCE_COUNT_MAX) {
    return `参考文献数量需要在 ${REFERENCE_COUNT_MIN} 到 ${REFERENCE_COUNT_MAX} 之间。`
  }
  return ''
})

const selectedReferenceCount = computed<number | undefined>(() => {
  if (referenceCountError.value) return undefined
  const raw = referenceCountInput.value.trim()
  return raw ? Number(raw) : undefined
})

watch([question, keywordInput, referenceCountInput], () => {
  questionError.value = ''
  submitError.value = ''
  idempotencyKey.value = null
  idempotencySignature.value = null
})

async function loadQuota(): Promise<void> {
  const wasQuotaBlocked = quotaBlocked.value
  quotaLoading.value = true
  quotaError.value = ''
  try {
    await auth.refreshQuota()
    if (auth.quota && auth.quota.remaining > 0) {
      quotaBlocked.value = false
      if (wasQuotaBlocked) submitError.value = ''
    }
  } catch (error) {
    if (isUnauthorizedError(error)) return
    quotaError.value = getErrorMessage(error, '无法获取今日额度，请稍后重试。')
  } finally {
    quotaLoading.value = false
  }
}

function focusQuestion(): void {
  void nextTick(() => {
    const element = document.getElementById('question')
    if (element instanceof HTMLElement) element.focus()
  })
}

function goBack(): void {
  if (submitting.value) return
  void router.push({ name: 'dashboard' })
}

function useExample(example: ExamplePrompt): void {
  if (submitting.value) return
  question.value = example.question
  keywordInput.value = example.keywords
  submitError.value = ''
  questionError.value = ''
  focusQuestion()
}

async function handleSubmit(): Promise<void> {
  if (submitting.value) return
  submitError.value = ''

  if (quotaExhausted.value) {
    submitError.value = `今日研究额度已用完，请于 ${resetText.value}（北京时间）后重试。`
    return
  }

  const trimmedQuestion = question.value.trim()
  if (!trimmedQuestion) {
    questionError.value = '请输入研究问题后再提交。'
    focusQuestion()
    return
  }
  if (trimmedQuestion.length < MIN_QUESTION_LENGTH) {
    questionError.value = `研究问题至少需要 ${MIN_QUESTION_LENGTH} 个字符，请把问题描述得更具体一些。`
    focusQuestion()
    return
  }
  if (keywordError.value) {
    submitError.value = keywordError.value
    return
  }
  if (referenceCountError.value) {
    submitError.value = referenceCountError.value
    return
  }

  const payload: TaskCreatePayload = {
    question: trimmedQuestion,
    ...(parsedKeywords.value.length ? { keywords: parsedKeywords.value } : {}),
    ...(selectedReferenceCount.value !== undefined
      ? { options: { reference_count: selectedReferenceCount.value } }
      : {}),
  }

  // 同一次提交（包括网络失败后的重试）复用同一个幂等键；输入变化时 watch 会重置。
  const signature = JSON.stringify(payload)
  let key = idempotencyKey.value
  if (!key || idempotencySignature.value !== signature) {
    key = createIdempotencyKey()
    idempotencyKey.value = key
    idempotencySignature.value = signature
  }

  submitting.value = true
  try {
    const response = await createTask(payload, key)
    if (response.quota) {
      auth.setQuota(response.quota)
    } else {
      void loadQuota()
    }
    idempotencyKey.value = null
    idempotencySignature.value = null
    ElMessage.success('研究任务已创建，正在进入研究进程。')
    await router.push({ name: 'task-detail', params: { id: String(response.task.id) } })
  } catch (error) {
    if (getErrorStatus(error) === 429) {
      quotaBlocked.value = true
      submitError.value = getErrorMessage(error)
      void loadQuota()
    } else if (isUnauthorizedError(error)) {
      // 全局 401 处理器会清理登录态并跳转登录页。
    } else {
      submitError.value = getErrorMessage(error, '创建研究任务失败，请稍后重试。')
    }
    // 网络结果未知或服务端 5xx 时，任务可能已经创建；保留幂等键供重试复用，避免重复扣额度。
    // 只有明确的 4xx（如参数错误、额度不足）才重置键。
    const status = getErrorStatus(error)
    const mayHaveCreatedTask = isUncertainRequestError(error) || (status !== null && status >= 500)
    if (!mayHaveCreatedTask) {
      idempotencyKey.value = null
      idempotencySignature.value = null
    }
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void loadQuota()
})
</script>

<template>
  <div class="new-task-page">
    <nav class="page-back" aria-label="返回工作台">
      <RouterLink to="/" class="text-link">
        <el-icon aria-hidden="true"><ArrowLeft /></el-icon>
        <span>返回工作台</span>
      </RouterLink>
    </nav>

    <header class="page-heading">
      <p class="eyebrow">
        <span class="eyebrow-dot" aria-hidden="true"></span>
        <span>新建研究</span>
      </p>
      <h1>今天想研究什么？</h1>
      <p class="page-lede">
        把问题描述清楚，其余的检索、阅读、写作与核验交给 AI4Research。完成后你会得到一篇带来源与引用核验的文献综述。
      </p>
    </header>

    <div class="new-task-grid">
      <section class="panel form-panel" aria-labelledby="new-task-form-title">
        <div class="form-head">
          <h2 id="new-task-form-title" class="form-title">描述你的研究问题</h2>
          <span class="form-step" aria-hidden="true">STEP 01</span>
        </div>

        <form
          class="task-form"
          novalidate
          :aria-busy="submitting ? 'true' : 'false'"
          @submit.prevent="handleSubmit"
        >
          <div class="field-block">
            <div class="field-label-row">
              <label for="question" class="field-label">
                研究问题
                <span class="required-mark" aria-hidden="true">*</span>
                <span class="visually-hidden">（必填）</span>
              </label>
              <span class="char-count" aria-hidden="true">
                {{ question.length }} / {{ MAX_QUESTION_LENGTH }}
              </span>
            </div>
            <el-input
              id="question"
              v-model="question"
              type="textarea"
              :rows="6"
              resize="vertical"
              :maxlength="MAX_QUESTION_LENGTH"
              placeholder="例如：检索增强生成（RAG）在学术文献综述中的可靠性如何？主要局限有哪些？"
              :aria-invalid="questionError ? 'true' : undefined"
              aria-describedby="question-hint"
              class="question-input"
            />
            <p id="question-hint" class="field-hint">
              至少 {{ MIN_QUESTION_LENGTH }} 个字符；尽量说明研究对象、范围与希望回答的核心问题。问题越具体，检索与综述越聚焦。
            </p>
            <p v-if="questionError" class="field-error" role="alert">{{ questionError }}</p>
          </div>

          <div class="field-block">
            <div class="field-label-row">
              <label for="keywords" class="field-label">
                关键词
                <span class="optional-mark">选填</span>
              </label>
              <span class="char-count" aria-hidden="true">
                {{ parsedKeywords.length }} / {{ MAX_KEYWORDS }}
              </span>
            </div>
            <el-input
              id="keywords"
              v-model="keywordInput"
              maxlength="2100"
              placeholder="用逗号分隔，例如：大语言模型, 文献综述, 引用核验"
              :aria-invalid="keywordError ? 'true' : undefined"
              aria-describedby="keywords-hint"
            />
            <p id="keywords-hint" class="field-hint">
              可以使用中文或英文逗号分隔，最多 {{ MAX_KEYWORDS }} 个，单个关键词不超过 {{ MAX_KEYWORD_LENGTH }} 个字符。关键词用于辅助锁定检索方向。
            </p>
            <p v-if="keywordError" class="field-error" role="alert">{{ keywordError }}</p>

            <div
              v-if="parsedKeywords.length && !keywordError"
              class="keyword-preview"
              aria-label="已解析的关键词"
            >
              <span class="keyword-preview-label">将使用：</span>
              <span v-for="keyword in parsedKeywords" :key="keyword" class="keyword-chip">
                {{ keyword }}
              </span>
            </div>
          </div>

          <div class="field-block">
            <div class="field-label-row">
              <label for="reference-count" class="field-label">
                参考文献数量
                <span class="optional-mark">选填</span>
              </label>
            </div>
            <el-input
              id="reference-count"
              v-model="referenceCountInput"
              type="number"
              min="2"
              max="200"
              step="1"
              inputmode="numeric"
              placeholder="使用系统默认"
              :aria-invalid="referenceCountError ? 'true' : undefined"
              aria-describedby="reference-count-hint"
              class="reference-count-input"
            />
            <p id="reference-count-hint" class="field-hint">
              可填 2–200 的整数；只影响当前任务最终纳入的参考文献数量，不填则使用系统默认值。实际数量可能少于上限，设置越大检索与生成耗时、token 消耗越高。
            </p>
            <p v-if="referenceCountError" class="field-error" role="alert">
              {{ referenceCountError }}
            </p>
          </div>

          <div v-if="submitError" class="submit-error" role="alert">
            <el-icon aria-hidden="true"><CircleCloseFilled /></el-icon>
            <div>
              <p>{{ submitError }}</p>
              <p v-if="quotaExhausted" class="submit-error-hint">
                额度按北京时间每日重置，你也可以稍后刷新额度再试。
              </p>
            </div>
          </div>

          <div class="form-actions">
            <el-button
              type="primary"
              size="large"
              native-type="submit"
              :loading="submitting"
              :disabled="submitting || quotaExhausted"
            >
              <span>{{ submitting ? '正在创建研究任务…' : '开始研究' }}</span>
              <el-icon v-if="!submitting" aria-hidden="true"><ArrowRight /></el-icon>
            </el-button>
            <el-button size="large" :disabled="submitting" @click="goBack">取消</el-button>
          </div>

          <p class="submit-note">
            <el-icon aria-hidden="true"><InfoFilled /></el-icon>
            <span>提交后将消耗 1 次今日额度；任务创建后可在详情页实时查看检索与写作进度。</span>
          </p>
        </form>
      </section>

      <aside class="new-task-aside" aria-label="额度和研究示例">
        <QuotaCard
          :quota="auth.quota"
          :loading="quotaLoading"
          :error="quotaError"
          @retry="loadQuota"
        />

        <div v-if="quotaExhausted" class="panel exhausted-panel" role="status">
          <span class="exhausted-icon" aria-hidden="true">
            <el-icon><WarningFilled /></el-icon>
          </span>
          <div class="exhausted-copy">
            <h2>今日额度已用完</h2>
            <p>研究额度每天 {{ quotaLimit }} 次，将于 {{ resetText }}（北京时间）重置。可以先回顾已有研究，或稍后刷新额度。</p>
          </div>
          <button type="button" class="text-button" @click="loadQuota">
            <el-icon aria-hidden="true"><Refresh /></el-icon>
            <span>刷新额度</span>
          </button>
        </div>

        <section class="panel examples-panel" aria-labelledby="examples-title">
          <p class="eyebrow">没有思路？</p>
          <h2 id="examples-title" class="examples-title">试试这些研究问题</h2>

          <button
            v-for="example in examples"
            :key="example.question"
            type="button"
            class="example-item"
            @click="useExample(example)"
          >
            <span class="example-copy">
              <span class="example-title">{{ example.title }}</span>
              <span class="example-keywords">{{ example.keywords }}</span>
            </span>
            <el-icon aria-hidden="true"><ArrowRight /></el-icon>
          </button>
        </section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.new-task-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(300px, 0.85fr);
  gap: 24px;
  align-items: start;
}

.form-panel {
  min-width: 0;
  padding: 26px 28px 22px;
}

.form-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 20px;
  padding-bottom: 15px;
  border-bottom: 1px solid var(--line-soft);
}

.form-title {
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 21px;
  line-height: 1.35;
}

.form-step {
  flex: 0 0 auto;
  color: var(--gold-600);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.field-block + .field-block {
  margin-top: 22px;
}

.reference-count-input {
  width: 180px;
}

.field-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.field-label {
  color: var(--ink);
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.4;
}

.required-mark {
  margin-left: 2px;
  color: var(--danger-500);
}

.optional-mark {
  margin-left: 6px;
  color: var(--muted-soft);
  font-size: 11px;
  font-weight: 500;
}

.char-count {
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
}

.question-input :deep(.el-textarea__inner) {
  min-height: 164px;
  padding: 14px 15px;
  font-size: 14.5px;
  line-height: 1.85;
}

.keyword-preview {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 12px;
}

.keyword-preview-label {
  color: var(--muted-soft);
  font-size: 11.5px;
}

.submit-error {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-top: 20px;
  padding: 12px 14px;
  border: 1px solid #efd2cb;
  border-radius: 14px;
  background: var(--danger-50);
  color: #8d392f;
  font-size: 13px;
  line-height: 1.7;
}

.submit-error > .el-icon {
  flex: 0 0 auto;
  margin-top: 3px;
  font-size: 16px;
}

.submit-error-hint {
  margin-top: 3px;
  font-size: 12px;
  opacity: 0.85;
}

.form-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 24px;
}

.form-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.form-actions :deep(.el-button) {
  min-width: 118px;
}

.form-actions :deep(.el-button:first-child) {
  min-width: 156px;
}

.submit-note {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 16px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}

.submit-note .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--teal-600);
  font-size: 13px;
}

.new-task-aside {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.exhausted-panel {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 10px 12px;
  padding: 16px 18px;
  border-color: #eeddc3;
  background: var(--warning-50);
}

.exhausted-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  border-radius: 11px;
  background: rgba(192, 138, 73, 0.14);
  color: var(--warning-600);
  font-size: 16px;
}

.exhausted-copy {
  flex: 1;
  min-width: 168px;
}

.exhausted-copy h2 {
  margin: 0;
  color: #7a511f;
  font-family: var(--font-sans);
  font-size: 14px;
  font-weight: 700;
  line-height: 1.5;
}

.exhausted-copy p {
  margin-top: 4px;
  color: #85561f;
  font-size: 12px;
  line-height: 1.65;
}

.exhausted-panel .text-button {
  align-self: center;
  margin-left: auto;
}

.examples-panel {
  min-width: 0;
  padding: 20px 20px 10px;
}

.examples-title {
  margin-top: 4px;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 19px;
  line-height: 1.4;
}

.example-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  margin-top: 12px;
  padding: 13px 0;
  border: 0;
  border-top: 1px solid var(--line-soft);
  background: transparent;
  color: var(--ink);
  text-align: left;
  cursor: pointer;
}

.example-item:first-of-type {
  margin-top: 12px;
}

.example-copy {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.example-title {
  font-family: var(--font-serif);
  font-size: 14px;
  font-weight: 700;
  line-height: 1.5;
  transition: color 0.18s ease;
}

.example-keywords {
  color: var(--muted-soft);
  font-size: 11px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.example-item > .el-icon {
  flex: 0 0 auto;
  color: var(--line-strong);
  font-size: 14px;
  transition: color 0.18s ease, transform 0.18s ease;
}

.example-item:hover .example-title {
  color: var(--teal-700);
}

.example-item:hover > .el-icon {
  color: var(--teal-700);
  transform: translateX(3px);
}

@media (max-width: 1160px) {
  .new-task-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .new-task-aside {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: start;
  }

  .exhausted-panel,
  .examples-panel {
    grid-column: 1 / -1;
  }
}

@media (max-width: 720px) {
  .form-panel {
    padding: 20px 17px 18px;
  }

  .new-task-aside {
    display: flex;
  }

  .form-actions :deep(.el-button) {
    flex: 1 1 140px;
  }

  .form-title {
    font-size: 19px;
  }
}
</style>
