<script setup lang="ts">
import { computed } from 'vue'
import {
  ArrowDown,
  DataAnalysis,
  Loading,
  Refresh,
  WarningFilled,
} from '@element-plus/icons-vue'
import type { TaskUsageItem, TaskUsageResponse } from '@/types'

const props = defineProps<{
  usage: TaskUsageResponse | null
  loading: boolean
  error: string
}>()

const emit = defineEmits<{ retry: [] }>()

const NODE_LABELS: Record<string, string> = {
  query_expand: '检索策略',
  search: '多源检索',
  dedupe_rank: '去重排序',
  fetch_fulltext: '全文解析',
  extract_notes: '抽取笔记',
  retrieve_evidence: '证据召回',
  outline: '大纲生成',
  confirm_outline: '大纲确认',
  synthesize_outline: '大纲生成',
  write: '综述撰写',
  verify_citations: '引用核验',
  finalize: '归档整理',
  run: '任务编排',
}

const KIND_LABELS: Record<string, string> = {
  chat: '文本生成',
  completion: '文本生成',
  embedding: '向量化',
  rerank: '重排',
}

function readNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const numeric = Number(value)
    if (Number.isFinite(numeric)) return numeric
  }
  return null
}

function readTokenCount(value: unknown): number | null {
  const numeric = readNumber(value)
  return numeric !== null && numeric >= 0 ? numeric : null
}

function nodeLabel(node: string | null | undefined): string {
  const raw = (node ?? '').trim()
  if (!raw) return '未标注节点'
  const normalized = raw
    .toLowerCase()
    .replace(/^(node|stage|step)[._:-]/, '')
    .replace(/[^a-z0-9\u3400-\u9fff]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .replace(/_node$/, '')
  return NODE_LABELS[normalized] ?? raw
}

function kindLabel(kind: string | null | undefined): string {
  const raw = (kind ?? '').trim()
  if (!raw) return ''
  return KIND_LABELS[raw.toLowerCase()] ?? raw
}

function formatTokens(value: number | null): string {
  return value === null ? '—' : value.toLocaleString('zh-CN')
}

function itemTotal(item: TaskUsageItem): number | null {
  const total = readTokenCount(item.total_tokens)
  if (total !== null) return total
  const prompt = readTokenCount(item.prompt_tokens)
  const completion = readTokenCount(item.completion_tokens)
  if (prompt === null && completion === null) return null
  return (prompt ?? 0) + (completion ?? 0)
}

function itemKey(item: TaskUsageItem, index: number): string {
  return `${item.node ?? 'node'}-${item.kind ?? 'kind'}-${item.model ?? 'model'}-${index}`
}

const items = computed<TaskUsageItem[]>(() => {
  const raw = props.usage?.items
  if (!Array.isArray(raw)) return []
  return raw.filter(
    (item): item is TaskUsageItem => Boolean(item) && typeof item === 'object',
  )
})

const totalTokens = computed<number | null>(() => {
  const aggregate = readTokenCount(props.usage?.total_tokens)
  if (aggregate !== null) return aggregate
  let sum = 0
  let found = false
  for (const item of items.value) {
    const total = itemTotal(item)
    if (total !== null) {
      sum += total
      found = true
    }
  }
  return found ? sum : null
})

const promptTokens = computed<number | null>(() => {
  const aggregate = readTokenCount(props.usage?.prompt_tokens)
  if (aggregate !== null) return aggregate
  let sum = 0
  let found = false
  for (const item of items.value) {
    const value = readTokenCount(item.prompt_tokens)
    if (value !== null) {
      sum += value
      found = true
    }
  }
  return found ? sum : null
})

const completionTokens = computed<number | null>(() => {
  const aggregate = readTokenCount(props.usage?.completion_tokens)
  if (aggregate !== null) return aggregate
  let sum = 0
  let found = false
  for (const item of items.value) {
    const value = readTokenCount(item.completion_tokens)
    if (value !== null) {
      sum += value
      found = true
    }
  }
  return found ? sum : null
})

const tokenLimit = computed(() => {
  const limit = readNumber(props.usage?.token_limit)
  return limit !== null && limit > 0 ? limit : 0
})

const remainingTokens = computed<number | null>(() => {
  if (tokenLimit.value <= 0) return null
  const remaining = readNumber(props.usage?.remaining_tokens)
  return remaining !== null && remaining >= 0 ? remaining : null
})

const budgetExceeded = computed(
  () =>
    props.usage?.budget_exceeded === true ||
    (tokenLimit.value > 0 &&
      totalTokens.value !== null &&
      totalTokens.value > tokenLimit.value),
)

const budgetPercent = computed(() => {
  if (tokenLimit.value <= 0 || totalTokens.value === null) return 0
  return Math.min(100, Math.max(0, Math.round((totalTokens.value / tokenLimit.value) * 100)))
})

const visible = computed(
  () => props.loading || Boolean(props.error) || items.value.length > 0,
)

const summaryStatus = computed(() => {
  if (props.loading) return '正在统计…'
  if (props.error) return '加载失败'
  if (totalTokens.value !== null) return `总计 ${formatTokens(totalTokens.value)} tokens`
  return '按节点统计'
})
</script>

<template>
  <details v-if="visible" class="usage-panel panel" open>
    <summary class="usage-summary">
      <span class="usage-summary-main">
        <span class="usage-summary-icon" aria-hidden="true">
          <el-icon><DataAnalysis /></el-icon>
        </span>
        <span class="usage-summary-title">模型用量</span>
        <span class="usage-summary-status">{{ summaryStatus }}</span>
        <span
          v-if="budgetExceeded && !loading && !error"
          class="usage-summary-warning"
        >
          预算超限
        </span>
      </span>
      <el-icon class="usage-chevron" aria-hidden="true"><ArrowDown /></el-icon>
    </summary>

    <div class="usage-content">
      <div v-if="loading" class="usage-state" role="status" aria-live="polite">
        <el-icon class="spin" aria-hidden="true"><Loading /></el-icon>
        <span>正在统计模型用量…</span>
      </div>

      <div v-else-if="error" class="usage-state is-error" role="alert">
        <el-icon aria-hidden="true"><WarningFilled /></el-icon>
        <span class="usage-state-text">{{ error }}</span>
        <el-button size="small" @click="emit('retry')">
          <el-icon aria-hidden="true"><Refresh /></el-icon>
          <span>重试</span>
        </el-button>
      </div>

      <template v-else>
        <div v-if="budgetExceeded" class="usage-warning" role="status">
          <el-icon aria-hidden="true"><WarningFilled /></el-icon>
          <span>本次研究的 token 用量已超出预算上限。</span>
        </div>

        <div class="usage-stats" aria-label="Token 用量汇总">
          <div class="usage-stat is-total">
            <span class="usage-stat-label">总用量</span>
            <strong class="usage-stat-value">{{ formatTokens(totalTokens) }}</strong>
            <span class="usage-stat-unit">tokens</span>
          </div>
          <div class="usage-stat">
            <span class="usage-stat-label">输入（prompt）</span>
            <strong class="usage-stat-value">{{ formatTokens(promptTokens) }}</strong>
            <span class="usage-stat-unit">tokens</span>
          </div>
          <div class="usage-stat">
            <span class="usage-stat-label">输出（completion）</span>
            <strong class="usage-stat-value">{{ formatTokens(completionTokens) }}</strong>
            <span class="usage-stat-unit">tokens</span>
          </div>
        </div>

        <p v-if="tokenLimit <= 0" class="usage-unlimited">当前未设置任务预算上限。</p>
        <div v-else class="usage-budget">
          <div class="usage-budget-head">
            <span class="usage-budget-title">预算使用</span>
            <span class="usage-budget-numbers">
              {{ formatTokens(totalTokens) }} / {{ formatTokens(tokenLimit) }} tokens
            </span>
          </div>
          <div
            class="usage-progress"
            role="progressbar"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-valuenow="budgetPercent"
            :aria-label="`Token 预算已使用 ${budgetPercent}%`"
          >
            <span
              class="usage-progress-value"
              :class="{ 'is-over': budgetExceeded }"
              :style="{ width: `${budgetPercent}%` }"
            ></span>
          </div>
          <div v-if="remainingTokens !== null" class="usage-budget-foot">
            剩余 {{ formatTokens(remainingTokens) }} tokens
          </div>
        </div>

        <div class="usage-breakdown">
          <div class="usage-breakdown-head">
            <h3 class="usage-subtitle">按节点统计</h3>
            <span class="usage-count">{{ items.length }} 条模型调用</span>
          </div>
          <ul class="usage-items">
            <li
              v-for="(item, index) in items"
              :key="itemKey(item, index)"
              class="usage-item"
            >
              <div class="usage-item-main">
                <span class="usage-node">{{ nodeLabel(item.node) }}</span>
                <span v-if="kindLabel(item.kind)" class="usage-kind">
                  {{ kindLabel(item.kind) }}
                </span>
                <span v-if="item.model" class="usage-model">{{ item.model }}</span>
              </div>
              <div class="usage-item-tokens">
                <strong>
                  {{ formatTokens(itemTotal(item)) }}
                  <small>tokens</small>
                </strong>
                <span class="usage-item-split">
                  prompt {{ formatTokens(readTokenCount(item.prompt_tokens)) }} ·
                  completion {{ formatTokens(readTokenCount(item.completion_tokens)) }}
                </span>
              </div>
            </li>
          </ul>
        </div>
      </template>
    </div>
  </details>
</template>

<style scoped>
.usage-panel {
  margin-top: 18px;
  padding: 0;
  overflow: hidden;
  background: linear-gradient(180deg, #fffdf8 0%, #fbf8f1 100%);
}

.usage-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 20px;
  list-style: none;
  cursor: pointer;
  user-select: none;
  transition: background-color 0.18s ease;
}

.usage-summary::-webkit-details-marker {
  display: none;
}

.usage-summary::marker {
  content: "";
}

.usage-summary:hover {
  background: rgba(238, 247, 244, 0.55);
}

.usage-summary-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px 10px;
  min-width: 0;
}

.usage-summary-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  border: 1px solid #cfe3de;
  border-radius: 9px;
  background: var(--teal-50);
  color: var(--teal-700);
  font-size: 14px;
}

.usage-summary-title {
  color: var(--ink);
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.5;
}

.usage-summary-status {
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.6;
  font-variant-numeric: tabular-nums;
}

.usage-summary-warning {
  padding: 1px 8px;
  border: 1px solid #efd2cb;
  border-radius: 999px;
  background: var(--danger-50);
  color: var(--danger-600);
  font-size: 10.5px;
  font-weight: 700;
  line-height: 1.6;
  white-space: nowrap;
}

.usage-chevron {
  flex: 0 0 auto;
  color: var(--muted);
  font-size: 14px;
  transition: transform 0.2s ease;
}

.usage-panel[open] .usage-chevron {
  transform: rotate(180deg);
}

.usage-content {
  padding: 14px 20px 18px;
  border-top: 1px solid var(--line-soft);
}

.usage-state {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.6;
}

.usage-state.is-error {
  flex-wrap: wrap;
  align-items: flex-start;
  padding: 10px 12px;
  border: 1px solid #efd2cb;
  border-radius: 12px;
  background: var(--danger-50);
  color: #8d392f;
}

.usage-state.is-error > .el-icon {
  flex: 0 0 auto;
  margin-top: 3px;
  font-size: 15px;
}

.usage-state-text {
  flex: 1;
  min-width: 160px;
  overflow-wrap: anywhere;
}

.usage-state.is-error :deep(.el-button) {
  flex: 0 0 auto;
  margin-left: 0;
}

.usage-warning {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-bottom: 12px;
  padding: 9px 11px;
  border: 1px solid #efd2cb;
  border-radius: 11px;
  background: var(--danger-50);
  color: #8d392f;
  font-size: 12px;
  line-height: 1.65;
}

.usage-warning .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  font-size: 14px;
}

.usage-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.usage-stat {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--line-soft);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.7);
}

.usage-stat.is-total {
  border-color: #d5e9e3;
  background: linear-gradient(180deg, #f7fcfa, #f1f9f6);
}

.usage-stat-label {
  color: var(--muted);
  font-size: 11px;
  line-height: 1.5;
}

.usage-stat-value {
  margin-top: 2px;
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 18px;
  font-weight: 700;
  line-height: 1.35;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.usage-stat.is-total .usage-stat-value {
  color: var(--teal-800);
}

.usage-stat-unit {
  color: var(--muted-soft);
  font-size: 10px;
  line-height: 1.4;
}

.usage-unlimited {
  margin-top: 11px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.usage-budget {
  margin-top: 13px;
}

.usage-budget-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px 12px;
  margin-bottom: 6px;
  font-size: 12px;
  line-height: 1.5;
}

.usage-budget-title {
  color: var(--ink-soft);
  font-weight: 700;
}

.usage-budget-numbers {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.usage-progress {
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: #eee7dc;
}

.usage-progress-value {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--teal-600), var(--teal-300));
  transition: width 0.45s var(--ease);
}

.usage-progress-value.is-over {
  background: linear-gradient(90deg, var(--danger-600), #d98a76);
}

.usage-budget-foot {
  margin-top: 5px;
  color: var(--muted-soft);
  font-size: 11px;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}

.usage-breakdown {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
}

.usage-breakdown-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px 12px;
  margin-bottom: 8px;
}

.usage-subtitle {
  margin: 0;
  color: var(--ink-soft);
  font-family: var(--font-sans);
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1.5;
}

.usage-count {
  color: var(--muted-soft);
  font-size: 10.5px;
  line-height: 1.5;
}

.usage-items {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.usage-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 9px 11px;
  border: 1px solid var(--line-soft);
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.65);
}

.usage-item-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 8px;
  min-width: 0;
}

.usage-node {
  color: var(--ink-soft);
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1.5;
}

.usage-kind {
  padding: 1px 7px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.6;
  white-space: nowrap;
}

.usage-model {
  color: var(--teal-700);
  font-family: var(--font-mono);
  font-size: 10.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.usage-item-tokens {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  flex: 0 0 auto;
  gap: 2px;
  text-align: right;
}

.usage-item-tokens strong {
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  line-height: 1.4;
}

.usage-item-tokens small {
  color: var(--muted-soft);
  font-family: var(--font-sans);
  font-size: 9.5px;
  font-weight: 400;
}

.usage-item-split {
  color: var(--muted-soft);
  font-size: 10.5px;
  line-height: 1.5;
  white-space: nowrap;
}

@media (max-width: 700px) {
  .usage-summary {
    padding: 13px 16px;
  }

  .usage-content {
    padding: 13px 16px 16px;
  }
}

@media (max-width: 520px) {
  .usage-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .usage-stat.is-total {
    grid-column: 1 / -1;
  }

  .usage-item {
    flex-direction: column;
    align-items: stretch;
    gap: 6px;
  }

  .usage-item-tokens {
    align-items: flex-start;
    text-align: left;
  }

  .usage-item-split {
    white-space: normal;
  }
}
</style>
