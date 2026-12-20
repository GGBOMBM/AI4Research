<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowLeft,
  CircleClose,
  CircleCloseFilled,
  CopyDocument,
  DocumentAdd,
  Download,
  InfoFilled,
  Loading,
  Plus,
  Reading,
  Refresh,
  WarningFilled,
} from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'
import MarkdownReport from '@/components/MarkdownReport.vue'
import PaperCard from '@/components/PaperCard.vue'
import TaskStatusBadge from '@/components/TaskStatusBadge.vue'
import TaskTimeline from '@/components/TaskTimeline.vue'
import TaskUsagePanel from '@/components/TaskUsagePanel.vue'
import {
  SseRequestError,
  cancelTask,
  confirmTaskOutline,
  downloadTaskExport,
  getTask,
  getTaskReview,
  getTaskUsage,
  rerunTask,
  retryTask,
  streamTaskEvents,
  type TaskExportFormat,
} from '@/api/tasks'
import { useAuthStore } from '@/stores/auth'
import type {
  CitationReportItem,
  Paper,
  ReviewResponse,
  Task,
  TaskEvent,
  TaskEventData,
  TaskUsageResponse,
} from '@/types'
import { copyText } from '@/utils/clipboard'
import { clampProgress, formatDateTime } from '@/utils/datetime'
import { triggerBlobDownload } from '@/utils/download'
import {
  getDownloadErrorMessage,
  getErrorMessage,
  getErrorStatus,
  isUnauthorizedError,
} from '@/utils/errors'
import { normalizeKeywords, normalizeTask } from '@/utils/format'
import { createIdempotencyKey } from '@/utils/idempotency'
import { isAbortError, type StreamConnectionState } from '@/utils/sse'
import { getAgentLabel, getNodeLabel, deriveStages } from '@/utils/stages'
import {
  getTaskStatusMeta,
  isTaskStatus,
  isTerminalStatus,
} from '@/utils/taskStatus'

const MAX_RECONNECT_ATTEMPTS = 4
const RECONNECT_BASE_DELAY = 1000
const RECONNECT_MAX_DELAY = 8000
// 连接稳定存活超过该时长后，下一次断线会重新获得完整的重连次数。
const STABLE_CONNECTION_MS = 10000
const OUTLINE_MAX_LENGTH = 8000
// 等待大纲事件超过该时长后展示空状态与“重新获取大纲”，避免无限加载。
const OUTLINE_WAIT_MS = 6000
const RING_RADIUS = 52
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS

interface ExportOption {
  format: TaskExportFormat
  label: string
  ariaLabel: string
  displayName: string
}

const EXPORT_OPTIONS: readonly ExportOption[] = [
  {
    format: 'md',
    label: 'Markdown',
    ariaLabel: '下载 Markdown 文件（.md）',
    displayName: 'Markdown 文件',
  },
  {
    format: 'docx',
    label: 'DOCX',
    ariaLabel: '下载 DOCX 文档（.docx）',
    displayName: 'DOCX 文档',
  },
  {
    format: 'pdf',
    label: 'PDF',
    ariaLabel: '下载 PDF 文件（.pdf）',
    displayName: 'PDF 文件',
  },
]

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const taskId = computed(() => {
  const value = route.params.id
  return Array.isArray(value) ? (value[0] ?? '') : String(value ?? '')
})

const task = ref<Task | null>(null)
const loading = ref(true)
const loadError = ref('')
const loadErrorStatus = ref<number | null>(null)

const events = ref<TaskEvent[]>([])
const seenSeqs = new Set<number>()
let highestSequence = -1
const lastEventId = ref<string | null>(null)
const connection = ref<StreamConnectionState>('idle')
const streamError = ref('')
const reconnectAttempt = ref(0)

// 人工确认大纲：outline.ready / run.awaiting_confirmation 都可能携带 outline，按事件 seq 取最新值。
const outlineMarkdown = ref('')
const outlineDraft = ref('')
const outlineReceived = ref(false)
const outlineDirty = ref(false)
const outlineWaitExpired = ref(false)
const outlineError = ref('')
const outlineConfirmationSubmitted = ref(false)
const confirmingOutline = ref(false)
const cancellingTask = ref(false)
const retryingTask = ref(false)
const rerunningTask = ref(false)
let outlineSequence = -1
let outlineWaitTimer: number | null = null

const review = ref<ReviewResponse | null>(null)
const reviewLoading = ref(false)
const reviewError = ref('')
const copying = ref(false)
const exportingFormat = ref<TaskExportFormat | null>(null)

const taskUsage = ref<TaskUsageResponse | null>(null)
const usageLoading = ref(false)
const usageError = ref('')
let usageRequestSequence = 0

let controller: AbortController | null = null
let reconnectTimer: number | null = null
let liveStartedAt: number | null = null
let generation = 0
let unmounted = false

const isComplete = computed(() => task.value?.status === 'COMPLETED')
const isFailed = computed(() => task.value?.status === 'FAILED')
const isCancelled = computed(() => task.value?.status === 'CANCELLED')
const isAwaitingConfirm = computed(() => task.value?.status === 'AWAITING_CONFIRM')
const isTerminal = computed(() => isTerminalStatus(task.value?.status))
const actionInFlight = computed(
  () =>
    confirmingOutline.value ||
    cancellingTask.value ||
    retryingTask.value ||
    rerunningTask.value,
)

const statusMeta = computed(() => getTaskStatusMeta(task.value?.status))
const questionText = computed(() => task.value?.question ?? '')
const keywords = computed(() => normalizeKeywords(task.value?.keywords))
const createdAtText = computed(() => formatDateTime(task.value?.created_at))

const displayProgress = computed(() => {
  if (!task.value) return 0
  if (task.value.status === 'COMPLETED') return 100
  return Math.round(clampProgress(task.value.progress))
})
const ringDashOffset = computed(
  () => RING_CIRCUMFERENCE * (1 - displayProgress.value / 100),
)
const ringTone = computed(() => {
  switch (task.value?.status) {
    case 'COMPLETED':
      return 'is-success'
    case 'FAILED':
      return 'is-danger'
    case 'CANCELLED':
      return 'is-muted'
    case 'AWAITING_CONFIRM':
      return 'is-warning'
    default:
      return ''
  }
})

const stageProgress = computed(() => deriveStages(task.value, events.value))
const currentStage = computed(
  () =>
    stageProgress.value.find(
      (stage) =>
        stage.state === 'active' ||
        stage.state === 'paused' ||
        stage.state === 'error' ||
        stage.state === 'cancelled',
    ) ?? null,
)
const currentStageLabel = computed(() => {
  const current = task.value
  if (!current) return ''
  if (current.status === 'COMPLETED') return '全部阶段已完成'
  if (current.status === 'PENDING') return '等待开始'
  if (currentStage.value) return currentStage.value.label
  if (current.current_node) return getNodeLabel(current.current_node)
  return getTaskStatusMeta(current.status).label
})
const currentAgentLabel = computed(() => {
  if (!task.value || isTerminal.value) return ''
  return getAgentLabel(task.value.current_agent)
})

const reviewWarnings = computed<string[]>(() => {
  const warnings = review.value?.result?.warnings
  if (!Array.isArray(warnings)) return []
  return warnings.filter((warning): warning is string => typeof warning === 'string' && warning.trim().length > 0)
})

const papers = computed<Paper[]>(() => {
  const raw = review.value?.result?.papers
  if (!Array.isArray(raw)) return []
  return [...raw].sort((left, right) => Number(left.index ?? 0) - Number(right.index ?? 0))
})

const citationReport = computed<CitationReportItem[]>(() => {
  const raw = review.value?.result?.citation_report
  return Array.isArray(raw) ? raw : []
})

const citationStats = computed(() => {
  const items = citationReport.value
  const cited = items.filter((item) => Boolean(item.cited)).length
  const verified = items.filter((item) => Boolean(item.cited) && Boolean(item.verified)).length
  return {
    cited,
    verified,
    unverified: Math.max(0, cited - verified),
  }
})

const citationMap = computed(() => {
  const map = new Map<string, CitationReportItem>()
  for (const item of citationReport.value) {
    if (!item) continue
    if (item.paper_id) map.set(`id:${item.paper_id}`, item)
    if (item.index !== undefined && item.index !== null) map.set(`idx:${item.index}`, item)
  }
  return map
})

const reportMarkdown = computed(() => review.value?.report_markdown ?? '')
const hasReport = computed(() => reportMarkdown.value.trim().length > 0)
const canExportReview = computed(
  () => isComplete.value && Boolean(review.value) && hasReport.value,
)

const loadErrorTitle = computed(() =>
  loadErrorStatus.value === 404 ? '未找到这项研究' : '研究任务加载失败',
)

function citationFor(paper: Paper): CitationReportItem | null {
  if (paper.paper_id) {
    const byId = citationMap.value.get(`id:${paper.paper_id}`)
    if (byId) return byId
  }
  if (paper.index !== undefined && paper.index !== null) {
    return citationMap.value.get(`idx:${paper.index}`) ?? null
  }
  return null
}

function clearReconnectTimer(): void {
  if (reconnectTimer !== null) {
    window.clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
}

function stopActiveStream(): void {
  clearReconnectTimer()
  liveStartedAt = null
  if (controller) {
    const active = controller
    controller = null
    active.abort()
  }
}

function clearOutlineWaitTimer(): void {
  if (outlineWaitTimer !== null) {
    window.clearTimeout(outlineWaitTimer)
    outlineWaitTimer = null
  }
}

function armOutlineWaitTimer(gen: number): void {
  clearOutlineWaitTimer()
  if (outlineReceived.value) {
    outlineWaitExpired.value = false
    return
  }
  outlineWaitExpired.value = false
  outlineWaitTimer = window.setTimeout(() => {
    outlineWaitTimer = null
    if (
      gen === generation &&
      !unmounted &&
      isAwaitingConfirm.value &&
      !outlineReceived.value
    ) {
      outlineWaitExpired.value = true
    }
  }, OUTLINE_WAIT_MS)
}

function resetTaskState(): void {
  stopActiveStream()
  clearOutlineWaitTimer()
  events.value = []
  seenSeqs.clear()
  highestSequence = -1
  lastEventId.value = null
  connection.value = 'idle'
  streamError.value = ''
  reconnectAttempt.value = 0
  outlineMarkdown.value = ''
  outlineDraft.value = ''
  outlineReceived.value = false
  outlineDirty.value = false
  outlineWaitExpired.value = false
  outlineError.value = ''
  outlineConfirmationSubmitted.value = false
  confirmingOutline.value = false
  cancellingTask.value = false
  retryingTask.value = false
  outlineSequence = -1
  review.value = null
  reviewLoading.value = false
  reviewError.value = ''
  exportingFormat.value = null
  resetUsageState()
  task.value = null
  loading.value = true
  loadError.value = ''
  loadErrorStatus.value = null
}

function wait(milliseconds: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, milliseconds)
  })
}

function isReviewRetryable(error: unknown): boolean {
  const status = getErrorStatus(error)
  if (status === null) return !isUnauthorizedError(error)
  return (
    status === 404 ||
    status === 408 ||
    status === 409 ||
    status === 425 ||
    status === 429 ||
    status >= 500
  )
}

async function loadReview(gen: number, retries = 0): Promise<void> {
  if (gen !== generation || unmounted) return
  if (reviewLoading.value || review.value) return
  if (task.value?.status !== 'COMPLETED') return

  reviewLoading.value = true
  reviewError.value = ''
  let lastError: unknown = null

  try {
    for (let attempt = 0; attempt <= retries; attempt += 1) {
      try {
        const result = await getTaskReview(taskId.value)
        if (gen !== generation || unmounted) return
        review.value = result
        lastError = null
        return
      } catch (error) {
        lastError = error
        if (attempt >= retries || !isReviewRetryable(error)) break
        await wait(650 * (attempt + 1))
        if (gen !== generation || unmounted) return
      }
    }

    if (gen !== generation || unmounted) return
    if (lastError && !isUnauthorizedError(lastError)) {
      reviewError.value = getErrorMessage(lastError, '综述与引用信息加载失败，请稍后重试。')
    }
  } finally {
    if (gen === generation) reviewLoading.value = false
  }
}

function retryReview(): void {
  if (!task.value || task.value.status !== 'COMPLETED' || reviewLoading.value) return
  review.value = null
  reviewError.value = ''
  void loadReview(generation, 0)
}

function resetUsageState(): void {
  usageRequestSequence += 1
  taskUsage.value = null
  usageLoading.value = false
  usageError.value = ''
}

async function loadTaskUsage(gen: number): Promise<void> {
  if (gen !== generation || unmounted) return
  const currentId = taskId.value
  if (!currentId || !task.value || task.value.status !== 'COMPLETED') return
  if (usageLoading.value) return

  const requestSequence = ++usageRequestSequence
  usageLoading.value = true
  usageError.value = ''
  try {
    const result = await getTaskUsage(currentId)
    if (
      gen !== generation ||
      unmounted ||
      requestSequence !== usageRequestSequence ||
      taskId.value !== currentId ||
      task.value?.status !== 'COMPLETED'
    ) {
      return
    }
    taskUsage.value = result
  } catch (error) {
    if (
      gen !== generation ||
      unmounted ||
      requestSequence !== usageRequestSequence ||
      taskId.value !== currentId ||
      task.value?.status !== 'COMPLETED'
    ) {
      return
    }
    if (isUnauthorizedError(error)) return
    taskUsage.value = null
    usageError.value = getErrorMessage(error, '模型用量加载失败，请稍后重试。')
  } finally {
    if (gen === generation && requestSequence === usageRequestSequence) {
      usageLoading.value = false
    }
  }
}

function retryUsage(): void {
  if (usageLoading.value) return
  void loadTaskUsage(generation)
}

async function handleCopy(): Promise<void> {
  if (!hasReport.value || copying.value) return
  copying.value = true
  try {
    await copyText(reportMarkdown.value)
    ElMessage.success('综述 Markdown 已复制到剪贴板。')
  } catch {
    ElMessage.error('复制失败，请手动选择正文复制。')
  } finally {
    copying.value = false
  }
}

async function handleExport(format: TaskExportFormat): Promise<void> {
  if (!canExportReview.value || exportingFormat.value !== null) return
  const gen = generation
  const id = taskId.value
  exportingFormat.value = format
  try {
    const { blob, filename } = await downloadTaskExport(id, format)
    if (gen !== generation || unmounted) return
    triggerBlobDownload(blob, filename)
    const displayName =
      EXPORT_OPTIONS.find((option) => option.format === format)?.displayName ?? '综述文件'
    ElMessage.success(`${displayName}已开始下载。`)
  } catch (error) {
    if (gen !== generation || unmounted) return
    if (isUnauthorizedError(error)) return
    const message = await getDownloadErrorMessage(error, '导出综述文件失败，请稍后重试。')
    if (gen !== generation || unmounted) return
    ElMessage.error(message)
  } finally {
    if (gen === generation) exportingFormat.value = null
  }
}

function settleTerminal(gen: number, reviewRetries = 0): void {
  if (gen !== generation) return
  clearReconnectTimer()
  if (controller) {
    const active = controller
    controller = null
    active.abort()
  }
  connection.value = 'ended'
  streamError.value = ''
  reconnectAttempt.value = 0
  liveStartedAt = null
  if (
    task.value?.status === 'COMPLETED' &&
    !review.value &&
    !reviewLoading.value &&
    !reviewError.value
  ) {
    void loadReview(gen, reviewRetries)
  }
}

async function reconcileTerminalTask(gen: number): Promise<void> {
  try {
    const latest = await getTask(taskId.value)
    if (gen !== generation || unmounted) return
    if (!isTerminalStatus(latest.status)) return
    task.value = normalizeTask(latest)
    if (latest.status === 'COMPLETED' && !review.value && !reviewLoading.value && !reviewError.value) {
      void loadReview(gen, 1)
    }
  } catch (error) {
    if (isUnauthorizedError(error)) return
    // 本地已由 SSE 判定为终态，详情补拉失败不影响主流程。
  }
}

function finishFromEvent(gen: number): void {
  if (gen !== generation) return
  clearReconnectTimer()
  if (controller) {
    const active = controller
    controller = null
    active.abort()
  }
  connection.value = 'ended'
  streamError.value = ''
  reconnectAttempt.value = 0
  liveStartedAt = null

  if (task.value?.status === 'COMPLETED') {
    void loadReview(gen, 2)
    void reconcileTerminalTask(gen)
  } else {
    void reconcileTerminalTask(gen)
  }
}

function readEventMessage(data: TaskEventData): string {
  const message = typeof data.message === 'string' ? data.message.trim() : ''
  const warning = typeof data.warning === 'string' ? data.warning.trim() : ''
  return message || warning
}

/** 从事件数据中恢复/更新待确认大纲；同一 seq 不会重复处理，较旧 seq 不会覆盖较新大纲。 */
function applyOutlineFromEvent(seq: number, data: TaskEventData): void {
  if (typeof data.outline !== 'string') return
  if (seq < outlineSequence) return
  outlineSequence = seq
  outlineMarkdown.value = data.outline
  outlineReceived.value = true
  if (!outlineDirty.value) {
    outlineDraft.value = data.outline
  } else {
    outlineDirty.value = outlineDraft.value !== outlineMarkdown.value
  }
  outlineWaitExpired.value = false
  clearOutlineWaitTimer()
}

function handleOutlineInput(): void {
  outlineDirty.value = outlineDraft.value !== outlineMarkdown.value
  if (outlineError.value) outlineError.value = ''
}

function retryOutline(): void {
  if (actionInFlight.value) return
  outlineError.value = ''
  // 重新初始化会先中止旧事件流并清空事件，再从 seq 0 回放，因此能重新恢复大纲。
  void initializeTask()
}

/**
 * 操作响应与 SSE 事件可能交错：只接受不倒退的 TaskView 快照。
 * 例如 SSE 已经推进到 WRITING 后，迟到的确认响应不应把任务改回 AWAITING_CONFIRM。
 */
function shouldApplyActionSnapshot(next: Task, phase: 'confirm' | 'cancel'): boolean {
  const local = task.value
  if (!local) return true
  if (isTerminalStatus(local.status) && !isTerminalStatus(next.status)) return false
  if (phase === 'confirm' && next.status === 'AWAITING_CONFIRM') {
    // 用户点击确认时本地一定是 AWAITING_CONFIRM；若 SSE 已推进到更后阶段（甚至是 OUTLINING），
    // 不接受滞后的确认响应把任务状态改回去。
    return local.status === 'AWAITING_CONFIRM'
  }
  return true
}

async function handleConfirmOutline(): Promise<void> {
  if (actionInFlight.value || outlineConfirmationSubmitted.value) return
  const current = task.value
  if (!current || current.status !== 'AWAITING_CONFIRM') return
  outlineError.value = ''

  const draft = outlineDraft.value
  if (draft.length > OUTLINE_MAX_LENGTH) {
    outlineError.value = `大纲内容不能超过 ${OUTLINE_MAX_LENGTH} 个字符，请精简后再确认。`
    return
  }

  const gen = generation
  const id = taskId.value
  confirmingOutline.value = true
  try {
    // 空字符串是被允许的：后端会接受智能体最初生成的大纲。
    const updated = await confirmTaskOutline(id, draft)
    if (gen !== generation || unmounted) return

    if (shouldApplyActionSnapshot(updated, 'confirm')) {
      task.value = normalizeTask(updated)
    }

    const statusAfter = task.value?.status
    if (statusAfter && isTerminalStatus(statusAfter)) {
      settleTerminal(gen)
      outlineConfirmationSubmitted.value = false
      ElMessage.info(
        statusAfter === 'COMPLETED' ? '大纲已确认，综述已完成。' : '大纲已确认，任务已经结束。',
      )
    } else if (statusAfter === 'AWAITING_CONFIRM') {
      // 后端已经受理 resume，但状态可能还未随事件流更新；避免用户重复提交确认。
      outlineConfirmationSubmitted.value = true
      ElMessage.success('大纲已提交确认，正在继续撰写。')
    } else {
      outlineConfirmationSubmitted.value = false
      ElMessage.success('大纲已确认，继续撰写综述。')
    }
  } catch (error) {
    if (gen !== generation || unmounted) return
    if (!isUnauthorizedError(error)) {
      const message = getErrorMessage(error, '确认大纲失败，请稍后重试。')
      if (isAwaitingConfirm.value) {
        outlineError.value = message
      } else {
        // 面板可能已被 SSE 推进到后续阶段并隐藏，此时用 toast 保证错误仍可见。
        ElMessage.error(message)
      }
    }
  } finally {
    if (gen === generation) confirmingOutline.value = false
  }
}

async function handleCancelTask(): Promise<void> {
  if (actionInFlight.value) return
  const current = task.value
  if (!current || isTerminalStatus(current.status)) return
  const gen = generation
  const id = taskId.value

  try {
    await ElMessageBox.confirm(
      '确定要取消这项研究吗？取消后任务会立即停止，不会生成正式综述；已产生的中间进度会保留在任务记录中。',
      '取消研究任务',
      {
        confirmButtonText: '确认取消',
        cancelButtonText: '继续研究',
        type: 'warning',
        closeOnClickModal: false,
        distinguishCancelAndClose: true,
      },
    )
  } catch {
    return
  }

  if (gen !== generation || unmounted) return

  cancellingTask.value = true
  try {
    const updated = await cancelTask(id)
    if (gen !== generation || unmounted) return

    if (shouldApplyActionSnapshot(updated, 'cancel')) {
      task.value = normalizeTask(updated)
    }

    const statusAfter = task.value?.status
    if (statusAfter && isTerminalStatus(statusAfter)) {
      // 取消接口返回终态时立即收尾，避免依赖可能尚未到达的 run.cancelled 事件。
      settleTerminal(gen)
    }

    if (statusAfter === 'CANCELLED') {
      ElMessage.success('研究任务已取消。')
    } else if (statusAfter === 'COMPLETED') {
      ElMessage.info('任务已经完成，无法再取消，正在展示综述结果。')
    } else if (statusAfter === 'FAILED') {
      ElMessage.info('任务已经结束，无需取消。')
    } else {
      ElMessage.info('取消请求已提交，正在等待任务停止。')
    }
  } catch (error) {
    if (gen !== generation || unmounted) return
    if (!isUnauthorizedError(error)) {
      // 如果 SSE 已经先把任务推进到终态，迟到的取消请求错误不再提示为失败。
      if (task.value && isTerminalStatus(task.value.status)) return
      ElMessage.error(getErrorMessage(error, '取消研究任务失败，请稍后重试。'))
    }
  } finally {
    if (gen === generation) cancellingTask.value = false
  }
}

async function handleRerunTask(): Promise<void> {
  if (actionInFlight.value) return
  try {
    await ElMessageBox.confirm(
      '重新运行会使用原任务的问题、关键词和参考文献数量创建一个新任务，并消耗 1 次今日额度；原取消任务会保留。',
      '重新运行这项研究',
      {
        confirmButtonText: '确认重新运行',
        cancelButtonText: '取消',
        type: 'info',
        closeOnClickModal: false,
      },
    )
  } catch {
    return
  }

  const id = taskId.value
  rerunningTask.value = true
  try {
    const response = await rerunTask(id, createIdempotencyKey())
    if (response.quota) auth.setQuota(response.quota)
    ElMessage.success('已创建新的研究任务，正在开始运行。')
    await router.push({ name: 'task-detail', params: { id: String(response.task.id) } })
  } catch (error) {
    if (!isUnauthorizedError(error)) {
      ElMessage.error(getErrorMessage(error, '重新运行任务失败，请稍后重试。'))
    }
  } finally {
    rerunningTask.value = false
  }
}

async function handleRetryTask(): Promise<void> {
  if (!task.value || !isFailed.value) return
  const gen = generation
  const id = taskId.value
  try {
    await ElMessageBox.confirm(
      '将从上次失败的节点继续执行，已完成的检索、证据与大纲会保留；重试可能继续消耗模型 token。',
      '重试这项研究',
      {
        confirmButtonText: '继续重试',
        cancelButtonText: '暂不重试',
        type: 'warning',
        closeOnClickModal: false,
        distinguishCancelAndClose: true,
      },
    )
  } catch {
    return
  }
  if (gen !== generation || unmounted) return

  retryingTask.value = true
  try {
    await retryTask(id)
    if (gen !== generation || unmounted) return
    retryingTask.value = false
    ElMessage.success('已从失败处恢复执行，正在重新连接研究进度。')
    await initializeTask()
  } catch (error) {
    if (gen !== generation || unmounted) return
    retryingTask.value = false
    if (!isUnauthorizedError(error)) {
      ElMessage.error(getErrorMessage(error, '重试任务失败，请稍后重试。'))
    }
  }
}

function handleEvent(gen: number, event: TaskEvent, meta: { id: string | null }): void {
  if (gen !== generation || unmounted || !task.value) return
  if (typeof event.seq !== 'number' || !Number.isFinite(event.seq)) return
  if (seenSeqs.has(event.seq)) return
  if (
    event.task_id !== undefined &&
    event.task_id !== null &&
    String(event.task_id) !== taskId.value
  ) {
    return
  }

  seenSeqs.add(event.seq)
  if (event.seq > highestSequence) {
    highestSequence = event.seq
    lastEventId.value = meta.id !== null && meta.id !== '' ? meta.id : String(event.seq)
  }
  events.value = [...events.value, event]

  const current = task.value
  if (!current) return
  const data: TaskEventData =
    event.data && typeof event.data === 'object' ? event.data : {}
  applyOutlineFromEvent(event.seq, data)
  const wasTerminal = isTerminalStatus(current.status)

  if (typeof data.progress === 'number' && Number.isFinite(data.progress)) {
    current.progress = clampProgress(data.progress)
  }
  if (isTaskStatus(data.task_status)) {
    current.status = data.task_status
  }

  const type = (event.type ?? '').toLowerCase()
  if (type === 'run.retried') {
    current.status = 'RETRYING'
    current.error = null
    current.finished_at = null
  }
  if (!isTerminalStatus(current.status)) {
    if (type === 'run.completed' || type === 'task.completed' || type === 'run.finished') {
      current.status = 'COMPLETED'
      current.progress = 100
    } else if (type === 'run.failed' || type === 'task.failed') {
      current.status = 'FAILED'
      if (!current.error) current.error = readEventMessage(data) || '任务执行失败。'
    } else if (
      type === 'run.cancelled' ||
      type === 'run.canceled' ||
      type === 'task.cancelled' ||
      type === 'task.canceled'
    ) {
      current.status = 'CANCELLED'
    } else if (type === 'interrupt') {
      current.status = 'AWAITING_CONFIRM'
    }
  }

  if (!isTerminalStatus(current.status)) {
    if (event.node) current.current_node = event.node
    if (event.agent) current.current_agent = event.agent
  }

  if (isTerminalStatus(current.status)) {
    if (current.status === 'COMPLETED' && current.progress < 100) current.progress = 100
    if (current.status === 'FAILED' && !current.error) {
      current.error = readEventMessage(data) || '任务执行失败，请稍后重新创建研究任务。'
    }
    if (!wasTerminal) finishFromEvent(gen)
  }
}

function scheduleReconnect(gen: number, message: string): void {
  if (gen !== generation || unmounted) return
  if (task.value && isTerminalStatus(task.value.status)) {
    settleTerminal(gen)
    return
  }

  // 只有连接稳定存活过一段时间，才重置重连计数；避免“连上即断”造成无限重连。
  if (liveStartedAt !== null) {
    if (Date.now() - liveStartedAt >= STABLE_CONNECTION_MS) reconnectAttempt.value = 0
    liveStartedAt = null
  }

  if (reconnectAttempt.value >= MAX_RECONNECT_ATTEMPTS) {
    connection.value = 'error'
    streamError.value = `${message} 已自动重连 ${MAX_RECONNECT_ATTEMPTS} 次仍未成功，任务可能仍在后台运行。请稍后点击“重新连接”或刷新页面。`
    return
  }

  clearReconnectTimer()
  reconnectAttempt.value += 1
  const attempt = reconnectAttempt.value
  const delay = Math.min(RECONNECT_BASE_DELAY * 2 ** (attempt - 1), RECONNECT_MAX_DELAY)
  connection.value = 'reconnecting'
  streamError.value = message
  reconnectTimer = window.setTimeout(() => {
    reconnectTimer = null
    void reconnectNow(gen)
  }, delay)
}

async function handleStreamClosed(gen: number): Promise<void> {
  if (gen !== generation || unmounted) return
  clearReconnectTimer()
  connection.value = 'ended'

  try {
    const latest = await getTask(taskId.value)
    if (gen !== generation || unmounted) return
    task.value = normalizeTask(latest)
    if (isTerminalStatus(latest.status)) {
      settleTerminal(gen)
      return
    }
  } catch (error) {
    if (gen !== generation || unmounted) return
    if (isUnauthorizedError(error)) {
      connection.value = 'error'
      streamError.value = getErrorMessage(error, '登录状态已失效，请重新登录。')
      return
    }
    if (getErrorStatus(error) === 404) {
      connection.value = 'error'
      streamError.value = '研究任务不存在或已被删除。'
      return
    }
    // 读取任务快照失败（可能是网络抖动），仍继续尝试恢复事件流。
  }

  if (task.value && isTerminalStatus(task.value.status)) {
    settleTerminal(gen)
    return
  }
  scheduleReconnect(gen, '实时进度连接已意外结束。')
}

async function reconnectNow(gen: number): Promise<void> {
  if (gen !== generation || unmounted || !task.value) return
  if (isTerminalStatus(task.value.status)) {
    settleTerminal(gen)
    return
  }

  connection.value = 'reconnecting'

  // 断线期间任务可能已完成：先读取快照，避免对终态任务继续重连。
  try {
    const latest = await getTask(taskId.value)
    if (gen !== generation || unmounted) return
    task.value = normalizeTask(latest)
    if (isTerminalStatus(latest.status)) {
      settleTerminal(gen)
      return
    }
  } catch (error) {
    if (gen !== generation || unmounted) return
    if (isUnauthorizedError(error)) {
      connection.value = 'error'
      streamError.value = getErrorMessage(error, '登录状态已失效，请重新登录。')
      return
    }
    if (getErrorStatus(error) === 404) {
      connection.value = 'error'
      streamError.value = '研究任务不存在或已被删除。'
      return
    }
    // 网络仍未恢复：继续尝试打开事件流，失败后由退避逻辑继续计数。
  }

  if (gen !== generation || unmounted || !task.value || isTerminalStatus(task.value.status)) return
  startStream(gen, false)
}

function startStream(gen: number, initialConnection: boolean): void {
  if (gen !== generation || unmounted) return
  const token = auth.token
  if (!task.value || isTerminalStatus(task.value.status)) return
  if (!token) {
    connection.value = 'error'
    streamError.value = '登录状态已失效，请重新登录。'
    return
  }

  clearReconnectTimer()
  if (controller) {
    const previous = controller
    controller = null
    previous.abort()
  }

  const streamController = new AbortController()
  controller = streamController
  connection.value = initialConnection ? 'connecting' : 'reconnecting'
  if (initialConnection) streamError.value = ''

  const id = taskId.value
  void (async () => {
    try {
      await streamTaskEvents(id, {
        token,
        lastEventId: lastEventId.value,
        signal: streamController.signal,
        onOpen: () => {
          if (gen !== generation || unmounted || streamController.signal.aborted) return
          connection.value = 'live'
          streamError.value = ''
          liveStartedAt = Date.now()
        },
        onEvent: (event, meta) => {
          if (gen !== generation || unmounted || streamController.signal.aborted) return
          handleEvent(gen, event, meta)
        },
      })

      if (gen !== generation || unmounted || streamController.signal.aborted) return
      if (controller === streamController) controller = null
      await handleStreamClosed(gen)
    } catch (error) {
      if (gen !== generation || unmounted || streamController.signal.aborted) return
      if (controller === streamController) controller = null
      if (isAbortError(error)) return

      if (error instanceof SseRequestError) {
        if (error.status === 401) {
          connection.value = 'error'
          streamError.value = error.message
          return
        }
        if (error.retriable) {
          scheduleReconnect(gen, error.message)
          return
        }
        connection.value = 'error'
        streamError.value = error.message
        return
      }

      if (isUnauthorizedError(error)) {
        connection.value = 'error'
        streamError.value = getErrorMessage(error, '登录状态已失效，请重新登录。')
        return
      }
      scheduleReconnect(gen, getErrorMessage(error, '实时进度连接中断，请稍后重试。'))
    }
  })()
}

function retryStream(): void {
  if (!task.value) return
  if (isTerminalStatus(task.value.status)) {
    if (task.value.status === 'COMPLETED' && !review.value && !reviewLoading.value) {
      reviewError.value = ''
      void loadReview(generation, 0)
    }
    return
  }

  clearReconnectTimer()
  if (controller) {
    const active = controller
    controller = null
    active.abort()
  }
  reconnectAttempt.value = 0
  liveStartedAt = null
  streamError.value = ''
  connection.value = 'reconnecting'
  void reconnectNow(generation)
}

async function initializeTask(): Promise<void> {
  const gen = ++generation
  resetTaskState()
  const id = taskId.value

  if (!id) {
    loading.value = false
    loadErrorStatus.value = 404
    loadError.value = '无效的研究任务编号，请返回工作台重新选择任务。'
    return
  }

  try {
    const fetched = await getTask(id)
    if (gen !== generation || unmounted) return
    task.value = normalizeTask(fetched)
    loading.value = false

    if (isTerminalStatus(task.value.status)) {
      connection.value = 'ended'
      if (task.value.status === 'COMPLETED') {
        void loadReview(gen, 0)
        void loadTaskUsage(gen)
      }
      return
    }

    startStream(gen, true)
  } catch (error) {
    if (gen !== generation || unmounted) return
    loading.value = false
    const status = getErrorStatus(error)
    loadErrorStatus.value = status
    loadError.value =
      status === 404
        ? '研究任务不存在或已被删除，请返回工作台查看其他任务。'
        : getErrorMessage(error, '无法加载研究任务，请稍后重试。')
  }
}

function goDashboard(): void {
  void router.push({ name: 'dashboard' })
}

function goNewTask(): void {
  void router.push({ name: 'task-new' })
}

watch(isAwaitingConfirm, (awaiting) => {
  if (awaiting) {
    outlineConfirmationSubmitted.value = false
    outlineError.value = ''
    if (outlineReceived.value) {
      outlineWaitExpired.value = false
      clearOutlineWaitTimer()
    } else {
      armOutlineWaitTimer(generation)
    }
  } else {
    clearOutlineWaitTimer()
    outlineWaitExpired.value = false
    outlineConfirmationSubmitted.value = false
    outlineError.value = ''
  }
})

watch(isComplete, (completed) => {
  if (completed) {
    void loadTaskUsage(generation)
  } else {
    resetUsageState()
  }
})

onMounted(() => {
  void initializeTask()
})

onBeforeUnmount(() => {
  unmounted = true
  generation += 1
  clearOutlineWaitTimer()
  stopActiveStream()
})

watch(taskId, () => {
  if (!unmounted) void initializeTask()
})
</script>

<template>
  <div class="task-page">
    <nav class="page-back" aria-label="返回工作台">
      <RouterLink to="/" class="text-link">
        <el-icon aria-hidden="true"><ArrowLeft /></el-icon>
        <span>返回工作台</span>
      </RouterLink>
    </nav>

    <!-- 加载骨架 -->
    <div
      v-if="loading"
      class="task-loading"
      aria-busy="true"
      aria-label="正在加载研究任务"
    >
      <div class="panel task-loading-hero" aria-hidden="true">
        <div class="skeleton skeleton-eyebrow"></div>
        <div class="skeleton skeleton-title"></div>
        <div class="skeleton skeleton-title short"></div>
        <div class="task-loading-tags">
          <div class="skeleton skeleton-chip"></div>
          <div class="skeleton skeleton-chip"></div>
          <div class="skeleton skeleton-chip"></div>
        </div>
        <div class="task-loading-ring">
          <div class="skeleton skeleton-ring"></div>
        </div>
      </div>
      <div class="panel task-loading-panel" aria-hidden="true">
        <div class="task-loading-column">
          <div v-for="line in 5" :key="line" class="task-loading-row">
            <div class="skeleton skeleton-dot"></div>
            <div class="task-loading-row-copy">
              <div class="skeleton skeleton-line large"></div>
              <div class="skeleton skeleton-line"></div>
            </div>
          </div>
        </div>
        <div class="skeleton skeleton-feed"></div>
      </div>
    </div>

    <!-- 加载失败 -->
    <section v-else-if="loadError" class="panel task-error-panel" aria-live="polite">
      <EmptyState :title="loadErrorTitle" :description="loadError">
        <template #icon><WarningFilled /></template>
        <el-button type="primary" @click="goDashboard">返回工作台</el-button>
        <el-button v-if="loadErrorStatus !== 404" @click="initializeTask">
          <el-icon aria-hidden="true"><Refresh /></el-icon>
          <span>重新加载</span>
        </el-button>
      </EmptyState>
    </section>

    <template v-else-if="task">
      <!-- 任务头部 -->
      <header class="task-hero panel">
        <div class="task-hero-top">
          <div class="task-hero-copy">
            <p class="eyebrow">
              <span class="eyebrow-dot" aria-hidden="true"></span>
              <span>研究任务</span>
              <span class="task-hero-sep" aria-hidden="true">·</span>
              <span>创建于 {{ createdAtText }}</span>
            </p>
            <h1 class="task-question">{{ questionText }}</h1>
            <div class="task-hero-tags">
              <TaskStatusBadge :status="task.status" />
              <span v-for="keyword in keywords" :key="keyword" class="keyword-chip">
                {{ keyword }}
              </span>
            </div>
          </div>

          <div
            class="task-progress"
            role="progressbar"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-valuenow="displayProgress"
            :aria-label="`研究进度 ${displayProgress}%`"
          >
            <svg class="progress-ring" viewBox="0 0 120 120" aria-hidden="true">
              <circle class="ring-track" cx="60" cy="60" :r="RING_RADIUS" />
              <circle
                class="ring-value"
                :class="ringTone"
                cx="60"
                cy="60"
                :r="RING_RADIUS"
                :stroke-dasharray="RING_CIRCUMFERENCE"
                :stroke-dashoffset="ringDashOffset"
              />
            </svg>
            <div class="progress-center" aria-hidden="true">
              <strong>{{ displayProgress }}<span>%</span></strong>
              <span class="progress-caption">研究进度</span>
            </div>
          </div>
        </div>

        <div class="task-hero-footer">
          <div class="task-hero-footer-top">
            <div class="task-stage-line">
              <span class="stage-label">当前阶段</span>
              <strong>{{ currentStageLabel }}</strong>
              <span v-if="currentAgentLabel" class="stage-agent">{{ currentAgentLabel }}</span>
            </div>
            <button
              v-if="!isTerminal"
              type="button"
              class="task-cancel-button"
              :disabled="actionInFlight"
              @click="handleCancelTask"
            >
              <el-icon aria-hidden="true">
                <Loading v-if="cancellingTask" class="spin" />
                <CircleClose v-else />
              </el-icon>
              <span>{{ cancellingTask ? '正在取消…' : '取消任务' }}</span>
            </button>
          </div>
          <div class="task-linear-track" aria-hidden="true">
            <span :style="{ width: `${displayProgress}%` }"></span>
          </div>
        </div>

        <div v-if="isAwaitingConfirm" class="task-hero-notice" role="status">
          <el-icon aria-hidden="true"><InfoFilled /></el-icon>
          <span>
            任务已暂停并等待你确认大纲。请在下方查看、编辑大纲后确认继续撰写，或取消本次任务；确认后的进度会实时更新。
          </span>
        </div>
      </header>

      <!-- 人工确认大纲 -->
      <section
        v-if="isAwaitingConfirm"
        class="panel outline-panel"
        aria-labelledby="outline-panel-title"
      >
        <header class="outline-head">
          <div class="outline-head-copy">
            <p class="eyebrow">
              <span class="eyebrow-dot" aria-hidden="true"></span>
              <span>人工确认</span>
            </p>
            <h2 id="outline-panel-title" class="panel-title">确认综述大纲</h2>
            <p class="panel-subtitle">
              智能体已根据证据生成综述大纲。你可以直接确认，或先编辑大纲再继续撰写。
            </p>
          </div>
          <span class="outline-chip" :class="{ 'is-submitted': outlineConfirmationSubmitted }">
            <span class="outline-chip-dot" aria-hidden="true"></span>
            <span>{{ outlineConfirmationSubmitted ? '已提交确认' : '等待确认' }}</span>
          </span>
        </header>

        <div
          v-if="!outlineReceived && !outlineWaitExpired"
          class="outline-state"
          role="status"
          aria-live="polite"
          aria-busy="true"
        >
          <span class="outline-state-icon" aria-hidden="true">
            <el-icon class="spin"><Loading /></el-icon>
          </span>
          <div class="outline-state-copy">
            <h3>正在获取待确认的大纲…</h3>
            <p>任务已暂停在人工确认环节，正在通过事件流读取智能体生成的大纲。</p>
          </div>
        </div>

        <div
          v-else-if="!outlineReceived"
          class="outline-state is-empty"
          role="status"
          aria-live="polite"
        >
          <span class="outline-state-icon" aria-hidden="true">
            <el-icon><DocumentAdd /></el-icon>
          </span>
          <div class="outline-state-copy">
            <h3>还没有收到待确认的大纲</h3>
            <p>
              任务已经暂停，但实时事件里暂未出现大纲内容，可能是事件流尚未送达或连接中断。你可以重新获取大纲，系统会重新回放事件。
            </p>
          </div>
          <el-button
            class="outline-retry"
            :disabled="actionInFlight"
            @click="retryOutline"
          >
            <el-icon aria-hidden="true"><Refresh /></el-icon>
            <span>重新获取大纲</span>
          </el-button>
        </div>

        <template v-else>
          <div class="outline-editor">
            <div class="outline-editor-head">
              <label for="outline-markdown" class="outline-label">大纲内容（Markdown）</label>
              <span
                class="outline-count"
                :class="{ 'is-over': outlineDraft.length > OUTLINE_MAX_LENGTH }"
                aria-hidden="true"
              >
                {{ outlineDraft.length }} / {{ OUTLINE_MAX_LENGTH }}
              </span>
            </div>
            <el-input
              id="outline-markdown"
              v-model="outlineDraft"
              type="textarea"
              :rows="12"
              resize="vertical"
              :maxlength="OUTLINE_MAX_LENGTH"
              :disabled="actionInFlight || outlineConfirmationSubmitted"
              placeholder="可在此编辑综述大纲；留空表示接受智能体最初生成的大纲。"
              aria-describedby="outline-editor-hint"
              class="outline-textarea"
              @input="handleOutlineInput()"
            />
            <p id="outline-editor-hint" class="field-hint outline-hint">
              最多 {{ OUTLINE_MAX_LENGTH }} 个字符。确认后会以当前内容继续撰写；如果清空，将接受智能体最初生成的大纲。
            </p>
          </div>

          <el-alert
            v-if="outlineError"
            class="outline-alert"
            :title="outlineError"
            type="error"
            :closable="false"
            show-icon
            role="alert"
          />
          <el-alert
            v-else-if="outlineConfirmationSubmitted"
            class="outline-alert"
            title="大纲已提交，正在等待后续进度；确认事件到达后此面板会自动关闭。"
            type="success"
            :closable="false"
            show-icon
          />

          <div class="outline-actions">
            <el-button
              type="primary"
              size="large"
              :loading="confirmingOutline"
              :disabled="actionInFlight || outlineConfirmationSubmitted"
              @click="handleConfirmOutline"
            >
              <span>
                {{
                  confirmingOutline
                    ? '正在确认…'
                    : outlineConfirmationSubmitted
                      ? '已提交，等待继续…'
                      : '确认大纲并继续撰写'
                }}
              </span>
            </el-button>
            <el-button
              size="large"
              :loading="cancellingTask"
              :disabled="actionInFlight"
              @click="handleCancelTask"
            >
              <span>{{ cancellingTask ? '正在取消…' : '取消任务' }}</span>
            </el-button>
            <span class="outline-note">确认后将继续撰写综述、核验引用并生成最终结果。</span>
          </div>
        </template>
      </section>

      <!-- 失败 / 取消 -->
      <section
        v-if="isFailed"
        class="panel state-panel is-failed"
        role="alert"
        aria-labelledby="task-failed-title"
      >
        <span class="state-panel-icon" aria-hidden="true">
          <el-icon><CircleCloseFilled /></el-icon>
        </span>
        <div class="state-panel-copy">
          <p class="eyebrow">研究中断</p>
          <h2 id="task-failed-title">这次研究没有完成</h2>
          <p class="state-reason">{{ task.error || '任务执行过程中出现错误，请稍后重新创建研究任务。' }}</p>
          <p class="state-hint">
            {{ statusMeta.description }} 中间结果未作为正式综述展示；你可以从失败处重试，或重新发起研究。
          </p>
          <p class="state-retry-hint">
            重试会从上次失败的 Checkpoint 继续；如果任务没有可恢复的 Checkpoint，系统会提示重新发起研究。
          </p>
        </div>
        <div class="state-panel-actions">
          <el-button
            type="primary"
            :loading="retryingTask"
            :disabled="actionInFlight && !retryingTask"
            @click="handleRetryTask"
          >
            <el-icon aria-hidden="true"><Refresh /></el-icon>
            <span>{{ retryingTask ? '正在恢复…' : '从失败处重试' }}</span>
          </el-button>
          <el-button :disabled="actionInFlight" @click="goNewTask">
            <el-icon aria-hidden="true"><Plus /></el-icon>
            <span>新建研究</span>
          </el-button>
          <el-button :disabled="actionInFlight" @click="goDashboard">返回工作台</el-button>
        </div>
      </section>

      <section
        v-else-if="isCancelled"
        class="panel state-panel is-cancelled"
        role="status"
        aria-labelledby="task-cancelled-title"
      >
        <span class="state-panel-icon" aria-hidden="true">
          <el-icon><InfoFilled /></el-icon>
        </span>
        <div class="state-panel-copy">
          <p class="eyebrow">研究已取消</p>
          <h2 id="task-cancelled-title">这项研究已被取消</h2>
          <p class="state-hint">任务没有生成正式综述。你可以返回工作台，或按原配置重新运行一项新研究。</p>
        </div>
        <div class="state-panel-actions">
          <el-button
            type="primary"
            :loading="rerunningTask"
            :disabled="actionInFlight && !rerunningTask"
            @click="handleRerunTask"
          >
            <el-icon aria-hidden="true"><Refresh /></el-icon>
            <span>{{ rerunningTask ? '正在重新运行…' : '重新运行' }}</span>
          </el-button>
          <el-button :disabled="actionInFlight" @click="goNewTask">
            <el-icon aria-hidden="true"><Plus /></el-icon>
            <span>新建研究</span>
          </el-button>
          <el-button :disabled="actionInFlight" @click="goDashboard">返回工作台</el-button>
        </div>
      </section>

      <!-- 研究进程 -->
      <div class="timeline-wrap">
        <TaskTimeline
          :task="task"
          :events="events"
          :connection="connection"
          :compact="isTerminal"
          :stream-error="streamError"
          :reconnect-attempt="reconnectAttempt"
          :max-reconnect-attempts="MAX_RECONNECT_ATTEMPTS"
          @retry="retryStream"
        />
      </div>

      <!-- 最终产出 -->
      <div v-if="isComplete" class="result-layout">
        <section class="panel report-panel" aria-labelledby="report-title">
          <header class="report-head">
            <div>
              <p class="eyebrow">最终产出</p>
              <h2 id="report-title" class="panel-title">文献综述</h2>
            </div>
            <div class="report-actions">
              <button
                type="button"
                class="text-button copy-button"
                :disabled="!hasReport || copying"
                @click="handleCopy"
              >
                <el-icon aria-hidden="true"><CopyDocument /></el-icon>
                <span>{{ copying ? '正在复制…' : '复制 Markdown' }}</span>
              </button>
              <div
                v-if="canExportReview"
                class="export-group"
                role="group"
                aria-label="下载综述文件"
              >
                <el-button
                  v-for="option in EXPORT_OPTIONS"
                  :key="option.format"
                  size="small"
                  :loading="exportingFormat === option.format"
                  :disabled="exportingFormat !== null"
                  :aria-label="option.ariaLabel"
                  :aria-busy="exportingFormat === option.format"
                  :title="option.ariaLabel"
                  @click="handleExport(option.format)"
                >
                  <el-icon
                    v-if="exportingFormat !== option.format"
                    aria-hidden="true"
                  >
                    <Download />
                  </el-icon>
                  <span>{{ option.label }}</span>
                </el-button>
              </div>
            </div>
          </header>

          <div v-if="reviewWarnings.length" class="review-warnings" role="note">
            <p class="review-warnings-title">
              <el-icon aria-hidden="true"><InfoFilled /></el-icon>
              <span>研究提示</span>
            </p>
            <ul>
              <li v-for="(warning, index) in reviewWarnings" :key="index">{{ warning }}</li>
            </ul>
          </div>

          <div
            v-if="reviewLoading"
            class="review-loading"
            aria-busy="true"
            aria-label="正在加载综述内容"
          >
            <div class="skeleton review-skeleton-title"></div>
            <div v-for="line in 7" :key="line" class="skeleton review-skeleton-line" :class="{ short: line === 3 || line === 6 }"></div>
          </div>

          <div v-else-if="reviewError" class="review-error" role="alert">
            <el-icon aria-hidden="true"><WarningFilled /></el-icon>
            <div class="review-error-copy">
              <h3>综述加载失败</h3>
              <p>{{ reviewError }}</p>
            </div>
            <el-button size="small" @click="retryReview">
              <el-icon aria-hidden="true"><Refresh /></el-icon>
              <span>重试</span>
            </el-button>
          </div>

          <EmptyState
            v-else-if="review && !hasReport"
            title="综述正文为空"
            description="任务已经完成，但服务端没有返回可展示的综述正文。你可以稍后重试，或先查看右侧的来源文献。"
            compact
          >
            <template #icon><DocumentAdd /></template>
            <el-button @click="retryReview">
              <el-icon aria-hidden="true"><Refresh /></el-icon>
              <span>重新加载</span>
            </el-button>
          </EmptyState>

          <MarkdownReport
            v-else-if="review && hasReport"
            :markdown="reportMarkdown"
          />

          <EmptyState
            v-else
            title="暂未获取到综述"
            description="任务状态已完成，但综述内容尚不可用。"
            compact
          >
            <template #icon><DocumentAdd /></template>
            <el-button @click="retryReview">
              <el-icon aria-hidden="true"><Refresh /></el-icon>
              <span>重新加载</span>
            </el-button>
          </EmptyState>

          <footer v-if="review && hasReport" class="report-footnote">
            <el-icon aria-hidden="true"><InfoFilled /></el-icon>
            <span>综述由 AI 生成并经引用核验；请结合原始文献与来源卡片审慎判断。</span>
          </footer>
        </section>

        <aside class="panel sources-panel" aria-labelledby="sources-title">
          <header class="sources-head">
            <p class="eyebrow">证据来源</p>
            <h2 id="sources-title" class="panel-title">来源与核验</h2>
            <div v-if="review" class="source-stats" aria-label="来源与核验统计">
              <span class="source-stat">
                <strong>{{ papers.length }}</strong>
                <span>收录文献</span>
              </span>
              <span class="source-stat">
                <strong>{{ citationStats.cited }}</strong>
                <span>被引文献</span>
              </span>
              <span class="source-stat" :class="{ 'is-warning': citationStats.unverified > 0 }">
                <strong>{{ citationStats.verified }}</strong>
                <span>核验通过</span>
              </span>
            </div>
          </header>

          <div
            v-if="reviewLoading"
            class="sources-loading"
            aria-busy="true"
            aria-label="正在加载来源文献"
          >
            <div v-for="card in 2" :key="card" class="source-skeleton-card" aria-hidden="true">
              <div class="skeleton source-skeleton-badge"></div>
              <div class="skeleton source-skeleton-title"></div>
              <div class="skeleton source-skeleton-line"></div>
              <div class="skeleton source-skeleton-line short"></div>
            </div>
          </div>

          <template v-else-if="review">
            <div v-if="citationStats.unverified > 0" class="citation-warning" role="note">
              <el-icon aria-hidden="true"><WarningFilled /></el-icon>
              <span>有 {{ citationStats.unverified }} 条被引文献未通过核验，请谨慎采信相关表述。</span>
            </div>

            <div v-if="papers.length" class="paper-list">
              <PaperCard
                v-for="paper in papers"
                :key="`${paper.paper_id}-${paper.index}`"
                :paper="paper"
                :citation="citationFor(paper)"
              />
            </div>

            <EmptyState
              v-else
              title="暂无可展示的来源文献"
              description="本次综述没有返回文献列表。"
              compact
            >
              <template #icon><Reading /></template>
            </EmptyState>
          </template>

          <div v-else class="sources-placeholder" role="status">
            <el-icon aria-hidden="true"><InfoFilled /></el-icon>
            <p>
              {{
                reviewError
                  ? '综述加载失败，暂时无法显示来源文献。请先重试加载综述。'
                  : '来源文献将在综述加载成功后显示。'
              }}
            </p>
          </div>
        </aside>
      </div>

      <TaskUsagePanel
        v-if="isComplete"
        :usage="taskUsage"
        :loading="usageLoading"
        :error="usageError"
        @retry="retryUsage"
      />
    </template>

    <section v-else class="panel task-error-panel" aria-live="polite">
      <EmptyState
        title="暂时无法显示这项研究"
        description="页面没有取得任务信息，请重新加载或返回工作台。"
      >
        <template #icon><WarningFilled /></template>
        <el-button type="primary" @click="goDashboard">返回工作台</el-button>
        <el-button @click="initializeTask">
          <el-icon aria-hidden="true"><Refresh /></el-icon>
          <span>重新加载</span>
        </el-button>
      </EmptyState>
    </section>
  </div>
</template>

<style scoped>
.task-hero {
  position: relative;
  margin-bottom: 18px;
  padding: 26px 28px 22px;
  overflow: hidden;
}

.task-hero::before {
  content: "";
  position: absolute;
  top: -150px;
  right: -110px;
  width: 330px;
  height: 330px;
  border: 1px solid rgba(15, 118, 110, 0.07);
  border-radius: 50%;
  box-shadow:
    0 0 0 34px rgba(15, 118, 110, 0.025),
    0 0 0 74px rgba(15, 118, 110, 0.015);
  pointer-events: none;
}

.task-hero-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
}

.task-hero-copy {
  min-width: 0;
  flex: 1;
}

.task-hero-sep {
  color: var(--line-strong);
}

.task-question {
  margin-top: 11px;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: clamp(1.6rem, 2.9vw, 2.35rem);
  font-weight: 700;
  letter-spacing: -0.022em;
  line-height: 1.34;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.task-hero-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px 8px;
  margin-top: 16px;
}

.task-progress {
  position: relative;
  width: 118px;
  height: 118px;
  flex: 0 0 auto;
}

.progress-ring {
  display: block;
  width: 100%;
  height: 100%;
  transform: rotate(-90deg);
}

.ring-track,
.ring-value {
  fill: none;
  stroke-width: 8;
}

.ring-track {
  stroke: #ece5d9;
}

.ring-value {
  stroke: var(--teal-600);
  stroke-linecap: round;
  transition: stroke-dashoffset 0.55s var(--ease), stroke 0.3s ease;
}

.ring-value.is-success {
  stroke: var(--success-600);
}

.ring-value.is-danger {
  stroke: var(--danger-500);
}

.ring-value.is-warning {
  stroke: var(--gold-500);
}

.ring-value.is-muted {
  stroke: #989e97;
}

.progress-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  pointer-events: none;
}

.progress-center strong {
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 29px;
  font-weight: 700;
  letter-spacing: -0.03em;
  line-height: 1;
}

.progress-center strong span {
  margin-left: 1px;
  color: var(--muted);
  font-family: var(--font-sans);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0;
}

.progress-caption {
  color: var(--muted-soft);
  font-size: 10.5px;
  letter-spacing: 0.08em;
}

.task-hero-footer {
  position: relative;
  z-index: 1;
  margin-top: 20px;
  padding-top: 15px;
  border-top: 1px solid var(--line-soft);
}

.task-hero-footer-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 14px;
}

.task-hero-footer-top .task-stage-line {
  flex: 1;
  min-width: 0;
}

.task-cancel-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  flex: 0 0 auto;
  padding: 5px 12px;
  border: 1px solid #ecd4cf;
  border-radius: 999px;
  background: #fffaf8;
  color: var(--danger-600);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
  cursor: pointer;
  transition:
    background-color 0.18s ease,
    border-color 0.18s ease,
    color 0.18s ease;
}

.task-cancel-button:hover:not(:disabled) {
  border-color: #e4b9b1;
  background: var(--danger-50);
  color: #8d392f;
}

.task-cancel-button:disabled {
  cursor: not-allowed;
  opacity: 0.58;
}

.task-cancel-button .el-icon {
  flex: 0 0 auto;
  font-size: 13px;
}

.task-stage-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 9px;
  min-height: 24px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.stage-label {
  color: var(--muted-soft);
  font-size: 11px;
  letter-spacing: 0.04em;
}

.task-stage-line strong {
  color: var(--ink-soft);
  font-size: 12.5px;
  font-weight: 700;
}

.stage-agent {
  padding-left: 9px;
  border-left: 1px solid var(--line);
  color: var(--teal-700);
  font-size: 11.5px;
  font-weight: 600;
}

.task-linear-track {
  height: 5px;
  margin-top: 9px;
  overflow: hidden;
  border-radius: 999px;
  background: #eee7dc;
}

.task-linear-track > span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--teal-600), var(--teal-300));
  transition: width 0.5s var(--ease);
}

.task-hero-notice {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 15px;
  padding: 10px 12px;
  border: 1px solid #eeddc3;
  border-radius: 12px;
  background: var(--warning-50);
  color: #85561f;
  font-size: 12.5px;
  line-height: 1.65;
}

.task-hero-notice .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  font-size: 14px;
}

/* ---------- 人工确认大纲 ---------- */

.outline-panel {
  position: relative;
  margin-bottom: 18px;
  padding: 22px 24px 20px;
  overflow: hidden;
  border-color: #ead6bb;
  background: linear-gradient(180deg, #fffdf8 0%, #fdf9f1 100%);
}

.outline-panel::before {
  content: "";
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 3px;
  background: linear-gradient(90deg, var(--gold-500), rgba(192, 138, 73, 0.14) 42%, transparent 75%);
  pointer-events: none;
}

.outline-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.outline-head-copy {
  min-width: 0;
}

.outline-head .panel-title {
  margin-top: 4px;
}

.outline-head .panel-subtitle {
  max-width: 660px;
}

.outline-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: 0 0 auto;
  padding: 4px 10px;
  border: 1px solid #eeddc3;
  border-radius: 999px;
  background: var(--warning-50);
  color: var(--warning-600);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
}

.outline-chip-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  animation: outline-breathe 1.8s ease-in-out infinite;
}

.outline-chip.is-submitted {
  border-color: #cfe6da;
  background: var(--success-50);
  color: var(--success-600);
}

.outline-chip.is-submitted .outline-chip-dot {
  animation: none;
}

@keyframes outline-breathe {
  50% {
    opacity: 0.35;
  }
}

.outline-state {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px 14px;
  padding: 16px;
  border: 1px dashed var(--line-strong);
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.55);
}

.outline-state-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  flex: 0 0 auto;
  border: 1px solid #ead6bb;
  border-radius: 12px;
  background: var(--surface);
  color: var(--gold-600);
  font-size: 17px;
}

.outline-state.is-empty .outline-state-icon {
  border-color: #cfe3de;
  color: var(--teal-700);
}

.outline-state-copy {
  flex: 1;
  min-width: 190px;
}

.outline-state-copy h3 {
  margin: 0;
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.5;
}

.outline-state-copy p {
  margin-top: 4px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
}

.outline-retry {
  flex: 0 0 auto;
  align-self: center;
}

.outline-editor {
  margin-top: 2px;
}

.outline-editor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 7px;
}

.outline-label {
  color: var(--ink);
  font-size: 13px;
  font-weight: 700;
  line-height: 1.5;
}

.outline-count {
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
}

.outline-count.is-over {
  color: var(--danger-600);
  font-weight: 700;
}

.outline-textarea :deep(.el-textarea__inner) {
  min-height: 250px;
  padding: 13px 15px;
  background-color: #fffefb;
  font-size: 13.5px;
  line-height: 1.85;
}

.outline-hint {
  margin-top: 7px;
}

.outline-alert {
  margin-top: 13px;
}

.outline-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 12px;
  margin-top: 15px;
}

.outline-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.outline-actions :deep(.el-button) {
  min-width: 132px;
}

.outline-note {
  color: var(--muted-soft);
  font-size: 11.5px;
  line-height: 1.65;
}

/* ---------- 失败 / 取消面板 ---------- */

.state-panel {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 18px;
  padding: 20px 22px;
}

.state-panel.is-failed {
  border-color: #efd2cb;
  background: linear-gradient(180deg, #fffaf8, #fffdf8);
}

.state-panel.is-cancelled {
  border-color: var(--line);
  background: linear-gradient(180deg, #fbf8f2, #fffdf8);
}

.state-panel-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  flex: 0 0 auto;
  border-radius: 14px;
  background: var(--danger-50);
  color: var(--danger-600);
  font-size: 20px;
}

.state-panel.is-cancelled .state-panel-icon {
  background: #f1ede5;
  color: #70766f;
}

.state-panel-copy {
  flex: 1;
  min-width: 0;
}

.state-panel-copy .eyebrow {
  color: var(--danger-600);
}

.state-panel.is-cancelled .state-panel-copy .eyebrow {
  color: var(--muted);
}

.state-panel-copy h2 {
  margin-top: 5px;
  font-size: 21px;
  line-height: 1.4;
}

.state-reason {
  margin-top: 8px;
  padding: 10px 12px;
  border: 1px solid #f0d9d3;
  border-radius: 11px;
  background: rgba(251, 236, 232, 0.6);
  color: #7f352c;
  font-size: 13px;
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.state-hint {
  margin-top: 8px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.75;
}

.state-retry-hint {
  margin-top: 4px;
  color: #9a6a52;
  font-size: 12px;
  line-height: 1.7;
}

.state-panel-actions {
  display: flex;
  flex-direction: column;
  flex: 0 0 auto;
  gap: 8px;
  align-items: stretch;
}

.state-panel-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

/* ---------- 时间线包裹 ---------- */

.timeline-wrap {
  margin-bottom: 18px;
}

/* ---------- 结果布局 ---------- */

.result-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(310px, 0.85fr);
  gap: 22px;
  align-items: start;
}

.report-panel {
  min-width: 0;
  padding: 26px 28px 20px;
}

.report-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 20px;
  padding-bottom: 15px;
  border-bottom: 1px solid var(--line-soft);
}

.report-head .panel-title {
  margin-top: 4px;
}

.copy-button {
  flex: 0 0 auto;
  margin-top: 2px;
}

.copy-button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.report-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex: 0 0 auto;
  margin-top: 2px;
}

.report-actions .copy-button {
  margin-top: 0;
}

.export-group {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface-soft);
}

.export-group :deep(.el-button) {
  height: 28px;
  min-width: 0;
  margin: 0;
  padding: 3px 9px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  box-shadow: none;
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
}

.export-group :deep(.el-button + .el-button) {
  margin-left: 0;
}

.export-group :deep(.el-button:hover:not(.is-disabled)) {
  border-color: var(--line-soft);
  background: var(--surface);
  color: var(--teal-700);
}

.export-group :deep(.el-button:focus-visible) {
  border-color: var(--teal-600);
  box-shadow: 0 0 0 2px rgba(15, 118, 110, 0.18);
}

.export-group :deep(.el-button.is-loading) {
  border-color: var(--line-soft);
  background: var(--surface);
  color: var(--teal-700);
  opacity: 1;
}

.export-group :deep(.el-button.is-disabled:not(.is-loading)) {
  opacity: 0.55;
}

.export-group :deep(.el-button .el-icon) {
  font-size: 12px;
}

.review-warnings {
  margin-bottom: 18px;
  padding: 12px 14px;
  border: 1px solid #eeddc3;
  border-radius: 13px;
  background: var(--warning-50);
  color: #85561f;
}

.review-warnings-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.6;
}

.review-warnings-title .el-icon {
  font-size: 13px;
}

.review-warnings ul {
  margin-top: 5px;
  padding-left: 1.25em;
  list-style: disc;
  font-size: 12px;
  line-height: 1.75;
}

.review-warnings li + li {
  margin-top: 3px;
}

.review-loading {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 4px 0 8px;
}

.review-skeleton-title {
  width: 46%;
  height: 24px;
  margin-bottom: 4px;
}

.review-skeleton-line {
  width: 100%;
  height: 12px;
}

.review-skeleton-line.short {
  width: 64%;
}

.review-error {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 14px;
  border: 1px solid #efd2cb;
  border-radius: 14px;
  background: var(--danger-50);
  color: #8d392f;
}

.review-error > .el-icon {
  flex: 0 0 auto;
  margin-top: 3px;
  font-size: 17px;
}

.review-error-copy {
  flex: 1;
  min-width: 0;
}

.review-error-copy h3 {
  margin: 0;
  color: #8d392f;
  font-family: var(--font-sans);
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.5;
}

.review-error-copy p {
  margin-top: 3px;
  font-size: 12.5px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.review-error :deep(.el-button + .el-button) {
  margin-left: 0;
}

.report-footnote {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 22px;
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
  color: var(--muted-soft);
  font-size: 11.5px;
  line-height: 1.7;
}

.report-footnote .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--teal-600);
  font-size: 13px;
}

/* ---------- 来源面板 ---------- */

.sources-panel {
  min-width: 0;
  padding: 24px 20px 20px;
  background: linear-gradient(180deg, #fffdf8, #fbf7ee);
}

.sources-head {
  padding: 0 2px;
  margin-bottom: 14px;
}

.sources-head .panel-title {
  margin-top: 4px;
}

.source-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  margin-top: 14px;
}

.source-stat {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 8px 9px;
  border: 1px solid var(--line-soft);
  border-radius: 11px;
  background: #fffefb;
  min-width: 0;
}

.source-stat strong {
  color: var(--teal-700);
  font-family: var(--font-serif);
  font-size: 19px;
  font-weight: 700;
  line-height: 1.2;
}

.source-stat > span {
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.4;
  white-space: nowrap;
}

.source-stat.is-warning {
  border-color: #eeddc3;
  background: var(--warning-50);
}

.source-stat.is-warning strong {
  color: var(--warning-600);
}

.citation-warning {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #eeddc3;
  border-radius: 12px;
  background: var(--warning-50);
  color: #85561f;
  font-size: 12px;
  line-height: 1.65;
}

.citation-warning .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  font-size: 14px;
}

.paper-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.sources-loading {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.source-skeleton-card {
  padding: 15px;
  border: 1px solid var(--line-soft);
  border-radius: 16px;
  background: #fffefb;
}

.source-skeleton-badge {
  width: 38%;
  height: 14px;
  margin-bottom: 10px;
}

.source-skeleton-title {
  width: 92%;
  height: 18px;
  margin-bottom: 9px;
}

.source-skeleton-line {
  width: 78%;
  height: 11px;
  margin-bottom: 7px;
}

.source-skeleton-line.short {
  width: 48%;
  margin-bottom: 0;
}

.sources-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 9px;
  padding: 28px 16px;
  border: 1px dashed var(--line);
  border-radius: 15px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.75;
  text-align: center;
}

.sources-placeholder .el-icon {
  color: var(--teal-600);
  font-size: 20px;
}

/* ---------- 加载骨架 ---------- */

.task-loading-hero {
  position: relative;
  margin-bottom: 18px;
  padding: 28px;
}

.skeleton-eyebrow {
  width: 150px;
  height: 11px;
  margin-bottom: 18px;
}

.skeleton-title {
  width: 78%;
  height: 28px;
  margin-bottom: 11px;
}

.skeleton-title.short {
  width: 54%;
}

.task-loading-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-top: 18px;
}

.skeleton-chip {
  width: 72px;
  height: 24px;
  border-radius: 999px;
}

.task-loading-ring {
  position: absolute;
  top: 30px;
  right: 30px;
}

.skeleton-ring {
  width: 104px;
  height: 104px;
  border-radius: 50%;
}

.task-loading-panel {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr);
  gap: 28px;
  padding: 26px;
}

.task-loading-column {
  display: flex;
  flex-direction: column;
  gap: 19px;
}

.task-loading-row {
  display: flex;
  align-items: flex-start;
  gap: 13px;
}

.skeleton-dot {
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  border-radius: 13px;
}

.task-loading-row-copy {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 6px;
}

.skeleton-line {
  width: 100%;
  height: 11px;
}

.skeleton-line.large {
  width: 40%;
  height: 15px;
}

.skeleton-feed {
  width: 100%;
  height: 286px;
  border-radius: 16px;
}

.task-error-panel {
  padding: 8px;
}

/* ---------- 响应式 ---------- */

@media (max-width: 1200px) {
  .result-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .sources-panel {
    padding: 22px 20px 20px;
  }
}

@media (max-width: 900px) {
  .task-loading-panel {
    grid-template-columns: minmax(0, 1fr);
  }

  .skeleton-feed {
    height: 180px;
  }
}

@media (max-width: 700px) {
  .task-hero {
    padding: 20px 17px 18px;
  }

  .task-hero-top {
    gap: 14px;
  }

  .task-progress {
    width: 82px;
    height: 82px;
  }

  .progress-center strong {
    font-size: 21px;
  }

  .progress-caption {
    display: none;
  }

  .ring-track,
  .ring-value {
    stroke-width: 9;
  }

  .task-hero-footer {
    margin-top: 16px;
    padding-top: 13px;
  }

  .task-hero-tags {
    margin-top: 12px;
  }

  .outline-panel {
    padding: 19px 17px 17px;
  }

  .outline-head {
    flex-wrap: wrap;
    gap: 10px;
  }

  .outline-state {
    padding: 14px;
  }

  .outline-textarea :deep(.el-textarea__inner) {
    min-height: 220px;
  }

  .outline-actions :deep(.el-button) {
    flex: 1 1 150px;
  }

  .outline-note {
    flex-basis: 100%;
  }

  .state-panel {
    flex-wrap: wrap;
    gap: 12px;
    padding: 17px 16px;
  }

  .state-panel-copy {
    flex: 1 1 220px;
  }

  .state-panel-actions {
    flex-direction: row;
    flex-wrap: wrap;
    width: 100%;
  }

  .state-panel-actions :deep(.el-button) {
    flex: 1 1 120px;
  }

  .report-panel {
    padding: 20px 17px 17px;
  }

  .report-head {
    flex-wrap: wrap;
    gap: 9px;
  }

  .report-actions {
    width: 100%;
    justify-content: flex-start;
  }

  .review-error {
    flex-wrap: wrap;
  }

  .review-error :deep(.el-button) {
    margin-left: 28px;
  }

  .task-loading-hero {
    padding: 22px 18px;
  }

  .task-loading-ring {
    display: none;
  }

  .skeleton-title {
    width: 94%;
    height: 22px;
  }

  .skeleton-title.short {
    width: 70%;
  }

  .task-loading-panel {
    padding: 20px 17px;
  }
}

@media (max-width: 420px) {
  .task-hero-copy .eyebrow {
    flex-wrap: wrap;
  }

  .source-stats {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .task-question {
    margin-top: 9px;
  }
}
</style>
