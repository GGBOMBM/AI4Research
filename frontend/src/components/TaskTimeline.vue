<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch, type Component } from 'vue'
import {
  Check,
  CircleCheck,
  Clock,
  Close,
  Collection,
  EditPen,
  Loading,
  Notebook,
  Reading,
  Refresh,
  Search,
  Sort,
  WarningFilled,
} from '@element-plus/icons-vue'
import type { Task, TaskEvent } from '@/types'
import { formatClock } from '@/utils/datetime'
import {
  deriveStages,
  countCompletedStages,
  getAgentLabel,
  getEventSummary,
  getEventTone,
  getNodeLabel,
  type StageKey,
  type StageProgress,
  type StageState,
} from '@/utils/stages'
import type { StreamConnectionState } from '@/utils/sse'

const props = withDefaults(
  defineProps<{
    task: Task
    events: TaskEvent[]
    connection: StreamConnectionState
    compact?: boolean
    streamError?: string
    reconnectAttempt?: number
    maxReconnectAttempts?: number
  }>(),
  {
    compact: false,
    streamError: '',
    reconnectAttempt: 0,
    maxReconnectAttempts: 4,
  },
)

const emit = defineEmits<{ retry: [] }>()

const stageIconMap: Record<StageKey, Component> = {
  search: Search,
  rank: Sort,
  extract: Reading,
  recall: Collection,
  outline: Notebook,
  write: EditPen,
  verify: CircleCheck,
}

function stageIcon(key: StageKey): Component {
  return stageIconMap[key]
}

function stateIcon(state: StageState): Component | null {
  switch (state) {
    case 'completed':
      return Check
    case 'error':
    case 'cancelled':
      return Close
    case 'paused':
      return Clock
    default:
      return null
  }
}

function stageStateLabel(state: StageState): string {
  switch (state) {
    case 'active':
      return '进行中'
    case 'completed':
      return '已完成'
    case 'error':
      return '失败'
    case 'paused':
      return '等待确认'
    case 'cancelled':
      return '已取消'
    default:
      return ''
  }
}

const stages = computed<StageProgress[]>(() => deriveStages(props.task, props.events))
const completedCount = computed(() => countCompletedStages(stages.value))
const visibleEvents = computed(() => props.events.slice(-100))
const feedRef = ref<HTMLElement | null>(null)

const awaitingConfirm = computed(() => props.task.status === 'AWAITING_CONFIRM')

/** AWAITING_CONFIRM 时大纲阶段仍是当前活跃阶段，但用“等待确认”的图标与文案提示用户。 */
function stageIsAwaiting(stage: StageProgress): boolean {
  return awaitingConfirm.value && stage.key === 'outline'
}

function visualState(stage: StageProgress): StageState {
  return stageIsAwaiting(stage) ? 'paused' : stage.state
}

const connectionLabel = computed(() => {
  switch (props.connection) {
    case 'connecting':
      return '正在连接'
    case 'live':
      return '实时连接中'
    case 'reconnecting':
      return `重新连接中 · 第 ${Math.max(1, props.reconnectAttempt)} / ${props.maxReconnectAttempts} 次`
    case 'ended':
      return '进度流已结束'
    case 'error':
      return '连接中断'
    default:
      return '未连接'
  }
})

const showStreamBanner = computed(
  () =>
    !props.compact &&
    (props.connection === 'error' ||
      (props.connection === 'reconnecting' && Boolean(props.streamError))),
)

const bannerIsError = computed(() => props.connection === 'error')
const retryLabel = computed(() => (bannerIsError.value ? '重新连接' : '立即重试'))

function feedNodeLabel(event: TaskEvent): string {
  return getNodeLabel(event.node) || getAgentLabel(event.agent) || '任务'
}

function feedAgentLabel(event: TaskEvent): string {
  if (!getNodeLabel(event.node)) return ''
  return getAgentLabel(event.agent)
}

async function scrollFeedToBottom(): Promise<void> {
  await nextTick()
  const element = feedRef.value
  if (element) element.scrollTop = element.scrollHeight
}

watch(
  () => props.events.length,
  () => {
    if (!props.compact) void scrollFeedToBottom()
  },
)

watch(
  () => props.compact,
  (isCompact) => {
    if (!isCompact) void scrollFeedToBottom()
  },
)

onMounted(() => {
  if (!props.compact) void scrollFeedToBottom()
})
</script>

<template>
  <section class="process-panel panel" :class="{ 'is-compact': compact }" aria-label="研究进程">
    <header class="process-head">
      <div class="process-heading">
        <p v-if="!compact" class="eyebrow">
          <span class="eyebrow-dot" aria-hidden="true"></span>
          <span>研究进程</span>
        </p>
        <h2 class="process-title">{{ compact ? '研究阶段' : '智能体如何推进这项研究' }}</h2>
        <p v-if="compact" class="process-sub">
          {{ completedCount }} / {{ stages.length }} 个阶段已完成
        </p>
      </div>

      <span
        v-if="!compact"
        class="stream-badge"
        :class="`tone-${connection}`"
        role="status"
        aria-live="polite"
      >
        <span class="stream-dot" aria-hidden="true"></span>
        <span>{{ connectionLabel }}</span>
      </span>
    </header>

    <div v-if="showStreamBanner" class="stream-banner" :class="{ 'is-error': bannerIsError }" role="alert">
      <el-icon aria-hidden="true">
        <WarningFilled v-if="bannerIsError" />
        <Loading v-else class="spin" />
      </el-icon>
      <div class="stream-banner-copy">
        <p v-if="bannerIsError">{{ streamError || '实时进度连接中断，任务可能仍在后台运行。' }}</p>
        <template v-else>
          <p>实时连接中断，正在自动重连（第 {{ reconnectAttempt }} / {{ maxReconnectAttempts }} 次）…</p>
          <p v-if="streamError" class="stream-banner-detail">{{ streamError }}</p>
        </template>
      </div>
      <button type="button" class="text-button stream-retry" @click="emit('retry')">
        <el-icon aria-hidden="true"><Refresh /></el-icon>
        <span>{{ retryLabel }}</span>
      </button>
    </div>

    <div v-if="!compact" class="process-body">
      <ol class="stage-list" aria-label="研究阶段">
        <li
          v-for="(stage, index) in stages"
          :key="stage.key"
          class="stage-item"
          :class="[`is-${stage.state}`, { 'is-awaiting': stageIsAwaiting(stage) }]"
          :aria-current="stage.state === 'active' || stage.state === 'paused' || stage.state === 'error' ? 'step' : undefined"
        >
          <span class="stage-node" aria-hidden="true">
            <component :is="stageIcon(stage.key)" class="stage-base-icon" />
            <span v-if="stage.state === 'active'" class="stage-pulse"></span>
            <span v-if="stateIcon(visualState(stage))" class="stage-state-badge">
              <component :is="stateIcon(visualState(stage))" />
            </span>
          </span>
          <div class="stage-copy">
            <div class="stage-heading">
              <span class="stage-number" aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>
              <h3>{{ stage.label }}</h3>
              <span v-if="stageStateLabel(visualState(stage))" class="stage-state-text">
                {{ stageStateLabel(visualState(stage)) }}
              </span>
            </div>
            <p>{{ stage.description }}</p>
          </div>
        </li>
      </ol>

      <div class="feed-column">
        <div class="feed-head">
          <h3>实时动态</h3>
          <span v-if="events.length" class="feed-count">{{ events.length }} 条</span>
        </div>
        <div
          ref="feedRef"
          class="event-feed"
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          aria-label="任务实时动态"
        >
          <p
            v-if="visibleEvents.length === 0"
            class="feed-empty"
            :class="{ 'is-idle': connection === 'error' || connection === 'ended' }"
          >
            <span v-if="connection === 'error'">暂时没有收到进度事件。</span>
            <span v-else-if="connection === 'ended'">进度流已结束。</span>
            <span v-else>正在等待智能体事件，检索与阅读进展会实时显示在这里。</span>
          </p>
          <template v-else>
            <div
              v-for="event in visibleEvents"
              :key="event.seq"
              class="feed-item"
              :class="`tone-${getEventTone(event)}`"
            >
              <time class="feed-time" :datetime="event.ts || undefined">{{ formatClock(event.ts) }}</time>
              <div class="feed-content">
                <div class="feed-meta">
                  <span class="feed-node">{{ feedNodeLabel(event) }}</span>
                  <span v-if="feedAgentLabel(event)" class="feed-agent">{{ feedAgentLabel(event) }}</span>
                </div>
                <p class="feed-text">{{ getEventSummary(event) }}</p>
              </div>
            </div>
          </template>
        </div>
      </div>
    </div>

    <ol v-else class="compact-stages" aria-label="研究阶段">
      <li
        v-for="stage in stages"
        :key="stage.key"
        class="compact-stage"
        :class="[`is-${stage.state}`, { 'is-awaiting': stageIsAwaiting(stage) }]"
        :title="`${stage.label}：${stageStateLabel(visualState(stage)) || '待开始'}`"
      >
        <span class="compact-dot" aria-hidden="true">
          <component v-if="stateIcon(visualState(stage))" :is="stateIcon(visualState(stage))" />
          <component v-else :is="stageIcon(stage.key)" />
        </span>
        <span class="compact-label">{{ stage.label }}</span>
        <span class="visually-hidden">：{{ stageStateLabel(visualState(stage)) || '待开始' }}</span>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.process-panel {
  padding: 24px 26px;
}

.process-panel.is-compact {
  padding: 17px 22px;
}

.process-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px 18px;
  margin-bottom: 20px;
}

.is-compact .process-head {
  align-items: center;
  margin-bottom: 13px;
}

.process-heading {
  min-width: 0;
}

.process-title {
  margin-top: 7px;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 22px;
  font-weight: 700;
  line-height: 1.32;
}

.is-compact .process-title {
  margin-top: 0;
  font-family: var(--font-sans);
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.01em;
}

.process-sub {
  margin-top: 3px;
  color: var(--muted);
  font-size: 11.5px;
}

.stream-badge {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  flex: 0 0 auto;
  padding: 5px 11px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
}

.stream-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}

.stream-badge.tone-live {
  border-color: #c8e4de;
  background: var(--teal-50);
  color: var(--teal-700);
}

.stream-badge.tone-live .stream-dot {
  background: var(--teal-500);
  animation: stream-pulse 1.9s ease-out infinite;
}

.stream-badge.tone-connecting,
.stream-badge.tone-reconnecting {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.stream-badge.tone-reconnecting .stream-dot {
  animation: stream-blink 1s ease-in-out infinite;
}

.stream-badge.tone-error {
  border-color: #efd2cb;
  background: var(--danger-50);
  color: var(--danger-600);
}

.stream-badge.tone-ended {
  border-color: var(--line);
  background: #f5f0e7;
  color: var(--muted);
}

/* ---------- 连接异常提示 ---------- */

.stream-banner {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 18px;
  padding: 11px 14px;
  border: 1px solid #eeddc3;
  border-radius: 14px;
  background: var(--warning-50);
  color: #7a511f;
  font-size: 12.5px;
  line-height: 1.65;
}

.stream-banner.is-error {
  border-color: #efd2cb;
  background: var(--danger-50);
  color: #8d392f;
}

.stream-banner > .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  font-size: 15px;
}

.stream-banner-copy {
  flex: 1;
  min-width: 0;
}

.stream-banner-copy p + p {
  margin-top: 2px;
}

.stream-banner-detail {
  color: inherit;
  font-size: 11.5px;
  opacity: 0.82;
}

.stream-retry {
  flex: 0 0 auto;
  align-self: center;
  padding: 5px 11px;
  border-color: currentColor;
  background: transparent;
  color: inherit;
}

.stream-retry:hover {
  background: rgba(255, 255, 255, 0.5);
  border-color: currentColor;
  color: inherit;
}

/* ---------- 阶段时间线 ---------- */

.process-body {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr);
  gap: 28px;
  align-items: start;
}

.stage-list {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.stage-item {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding-bottom: 22px;
}

.stage-item:last-child {
  padding-bottom: 0;
}

.stage-item:not(:last-child)::before {
  content: "";
  position: absolute;
  top: 43px;
  bottom: 2px;
  left: 20px;
  width: 1.5px;
  background: var(--line);
  border-radius: 999px;
}

.stage-item.is-completed:not(:last-child)::before {
  background: linear-gradient(180deg, var(--teal-300), var(--line));
}

.stage-node {
  position: relative;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 41px;
  height: 41px;
  flex: 0 0 auto;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--surface-soft);
  color: var(--muted-soft);
  font-size: 18px;
  transition:
    background-color 0.25s ease,
    border-color 0.25s ease,
    color 0.25s ease,
    box-shadow 0.25s ease;
}

.stage-base-icon {
  width: 18px;
  height: 18px;
}

.stage-item.is-active .stage-node {
  border-color: var(--teal-600);
  background: var(--teal-700);
  color: #f8f3e8;
  box-shadow: 0 12px 22px -14px rgba(15, 118, 110, 0.7);
}

/* 等待人工确认：保持活跃阶段的视觉重心，同时用琥珀色提示“等待确认”。 */
.stage-item.is-awaiting .stage-node {
  box-shadow:
    0 0 0 3px rgba(192, 138, 73, 0.2),
    0 12px 22px -14px rgba(15, 118, 110, 0.7);
}

.stage-item.is-awaiting .stage-pulse {
  border-color: rgba(192, 138, 73, 0.55);
}

.stage-pulse {
  position: absolute;
  inset: -5px;
  border: 1px solid rgba(15, 118, 110, 0.4);
  border-radius: 18px;
  animation: stage-pulse 1.9s ease-out infinite;
  pointer-events: none;
}

.stage-item.is-completed .stage-node {
  border-color: #bfe0d9;
  background: var(--teal-50);
  color: var(--teal-700);
}

.stage-item.is-paused .stage-node {
  border-color: var(--gold-300);
  background: var(--warning-50);
  color: var(--warning-600);
}

.stage-item.is-error .stage-node {
  border-color: #e8c2ba;
  background: var(--danger-50);
  color: var(--danger-600);
}

.stage-item.is-cancelled .stage-node {
  border-color: var(--line);
  background: #f1eee8;
  color: #777d76;
}

.stage-state-badge {
  position: absolute;
  right: -5px;
  bottom: -5px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border: 2px solid var(--surface);
  border-radius: 50%;
  background: var(--teal-600);
  color: #fff;
  font-size: 10px;
}

.stage-state-badge svg {
  width: 9px;
  height: 9px;
}

.stage-item.is-error .stage-state-badge {
  background: var(--danger-600);
}

.stage-item.is-paused .stage-state-badge,
.stage-item.is-awaiting .stage-state-badge {
  background: var(--warning-600);
}

.stage-item.is-cancelled .stage-state-badge {
  background: #7d837c;
}

.stage-copy {
  min-width: 0;
  flex: 1;
}

.stage-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  min-height: 41px;
}

.stage-number {
  color: var(--gold-600);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.stage-heading h3 {
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 14.5px;
  font-weight: 700;
  letter-spacing: 0;
  line-height: 1.4;
}

.stage-item.is-pending .stage-heading h3 {
  color: var(--muted);
}

.stage-state-text {
  padding: 1px 8px;
  border: 1px solid var(--line-soft);
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.6;
  white-space: nowrap;
}

.stage-item.is-active .stage-state-text {
  border-color: #c8e4de;
  background: var(--teal-50);
  color: var(--teal-700);
}

.stage-item.is-awaiting .stage-state-text {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.stage-item.is-completed .stage-state-text {
  border-color: #d3e9e0;
  background: var(--success-50);
  color: var(--success-600);
}

.stage-item.is-paused .stage-state-text {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.stage-item.is-error .stage-state-text {
  border-color: #efd2cb;
  background: var(--danger-50);
  color: var(--danger-600);
}

.stage-copy > p {
  margin-top: 1px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.65;
}

/* ---------- 实时动态 ---------- */

.feed-column {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--line-soft);
  border-radius: 16px;
  background: var(--surface-soft);
}

.feed-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 16px 11px;
  border-bottom: 1px solid var(--line-soft);
}

.feed-head h3 {
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 12.5px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.feed-count {
  color: var(--muted-soft);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.event-feed {
  height: 346px;
  max-height: 52vh;
  padding: 9px 14px 13px;
  overflow-y: auto;
  overscroll-behavior: contain;
  scroll-behavior: smooth;
}

.feed-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  height: 100%;
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
  text-align: center;
}

.feed-empty::before {
  content: "";
  width: 24px;
  height: 24px;
  border: 2px solid var(--teal-100);
  border-top-color: var(--teal-500);
  border-radius: 50%;
  animation: spin 1.15s linear infinite;
}

.feed-empty.is-idle::before {
  display: none;
}

.feed-item {
  display: flex;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px dashed var(--line);
}

.feed-item:last-child {
  padding-bottom: 2px;
  border-bottom: 0;
}

.feed-time {
  flex: 0 0 auto;
  padding-top: 2px;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
  line-height: 1.6;
  white-space: nowrap;
}

.feed-content {
  flex: 1;
  min-width: 0;
}

.feed-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  margin-bottom: 2px;
}

.feed-node {
  color: var(--ink-soft);
  font-size: 11.5px;
  font-weight: 700;
  line-height: 1.5;
}

.feed-agent {
  padding-left: 8px;
  border-left: 1px solid var(--line);
  color: var(--muted-soft);
  font-size: 10.5px;
  line-height: 1.5;
}

.feed-text {
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.feed-item.tone-success .feed-node {
  color: var(--success-600);
}

.feed-item.tone-warning .feed-text {
  color: var(--warning-600);
}

.feed-item.tone-warning .feed-node {
  color: var(--warning-600);
}

.feed-item.tone-danger .feed-text,
.feed-item.tone-danger .feed-node {
  color: var(--danger-600);
}

/* ---------- 紧凑阶段条 ---------- */

.compact-stages {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 8px;
}

.compact-stage {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid var(--line-soft);
  border-radius: 12px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
}

.compact-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  flex: 0 0 auto;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--surface);
  color: var(--muted-soft);
  font-size: 12px;
}

.compact-dot svg {
  width: 13px;
  height: 13px;
}

.compact-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.compact-stage.is-completed {
  border-color: #d9e8e3;
  background: var(--teal-50);
  color: var(--ink-soft);
}

.compact-stage.is-completed .compact-dot {
  border-color: var(--teal-600);
  background: var(--teal-700);
  color: #fff;
}

.compact-stage.is-active {
  border-color: #c8e4de;
  background: #f4fbf9;
  color: var(--teal-800);
}

.compact-stage.is-active .compact-dot {
  border-color: var(--teal-600);
  background: var(--teal-700);
  color: #fff;
}

.compact-stage.is-awaiting {
  border-color: #e3c396;
  background: linear-gradient(180deg, #fffaf3, #fbf1e2);
  color: #7a511f;
}

.compact-stage.is-awaiting .compact-dot {
  border-color: var(--teal-600);
  background: var(--teal-700);
  color: #fff;
}

.compact-stage.is-paused {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.compact-stage.is-paused .compact-dot {
  border-color: var(--gold-300);
  background: var(--warning-50);
  color: var(--warning-600);
}

.compact-stage.is-error {
  border-color: #efd2cb;
  background: var(--danger-50);
  color: var(--danger-600);
}

.compact-stage.is-error .compact-dot {
  border-color: #e8c2ba;
  background: var(--danger-50);
  color: var(--danger-600);
}

.compact-stage.is-cancelled {
  border-color: var(--line);
  background: #f5f0e7;
  color: var(--muted);
}

.compact-stage.is-cancelled .compact-dot {
  color: var(--muted);
}

@keyframes stage-pulse {
  0% {
    opacity: 0.8;
    transform: scale(0.95);
  }
  75%,
  100% {
    opacity: 0;
    transform: scale(1.18);
  }
}

@keyframes stream-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(24, 140, 130, 0.4);
  }
  70% {
    box-shadow: 0 0 0 6px rgba(24, 140, 130, 0);
  }
  100% {
    box-shadow: 0 0 0 0 rgba(24, 140, 130, 0);
  }
}

@keyframes stream-blink {
  50% {
    opacity: 0.35;
  }
}

@media (max-width: 1180px) {
  .process-body {
    grid-template-columns: minmax(0, 1fr);
    gap: 22px;
  }

  .event-feed {
    height: 250px;
    max-height: 42vh;
  }
}

@media (max-width: 1279px) {
  .compact-stages {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .compact-stages {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .process-panel {
    padding: 20px 18px;
  }

  .process-panel.is-compact {
    padding: 16px 16px;
  }

  .process-title {
    font-size: 20px;
  }

  .is-compact .process-title {
    font-size: 14px;
  }

  .stream-banner {
    flex-wrap: wrap;
  }

  .stream-retry {
    margin-left: 25px;
  }

  .stage-heading {
    min-height: 36px;
  }

  .stage-item:not(:last-child)::before {
    top: 38px;
    left: 18px;
  }

  .stage-node {
    width: 37px;
    height: 37px;
    border-radius: 12px;
    font-size: 16px;
  }

  .stage-base-icon {
    width: 16px;
    height: 16px;
  }
}

@media (max-width: 430px) {
  .compact-stages {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .process-head {
    gap: 8px;
  }
}
</style>
