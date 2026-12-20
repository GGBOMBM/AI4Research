import type {
  ApiErrorPayload,
  EntityId,
  ReviewResponse,
  Task,
  TaskCreatePayload,
  TaskCreateResponse,
  TaskEvent,
  TaskEventData,
  TaskListResponse,
  TaskUsageResponse,
} from '@/types'
import { parseContentDispositionFilename } from '@/utils/download'
import { resolveErrorMessage } from '@/utils/errors'
import { SseParser, isAbortError, type SseFrame } from '@/utils/sse'
import http, { notifyUnauthorized } from './http'

const API_BASE = '/api'

/** SSE 请求层错误，retriable 标记是否值得用指数退避重连。 */
export class SseRequestError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
    readonly retriable: boolean,
  ) {
    super(message)
    this.name = 'SseRequestError'
  }
}

export interface TaskStreamOptions {
  token: string
  lastEventId?: string | null
  signal: AbortSignal
  /** 收到 2xx 且响应体可用时触发。 */
  onOpen?: () => void
  onEvent: (event: TaskEvent, meta: { id: string | null }) => void
}

export interface ConfirmOutlinePayload {
  outline: string
}

export type TaskExportFormat = 'md' | 'docx' | 'pdf'

export interface TaskExportDownload {
  blob: Blob
  filename: string
}

export async function createTask(
  payload: TaskCreatePayload,
  idempotencyKey: string,
): Promise<TaskCreateResponse> {
  const { data } = await http.post<TaskCreateResponse>('/tasks', payload, {
    headers: {
      'Idempotency-Key': idempotencyKey,
    },
  })
  return data
}

export async function listTasks(page = 0, size = 20): Promise<TaskListResponse> {
  const { data } = await http.get<TaskListResponse>('/tasks', { params: { page, size } })
  return data
}

export async function getTask(id: EntityId): Promise<Task> {
  const { data } = await http.get<Task>(`/tasks/${encodeURIComponent(String(id))}`)
  return data
}

export async function getTaskUsage(id: EntityId): Promise<TaskUsageResponse> {
  const { data } = await http.get<TaskUsageResponse>(
    `/tasks/${encodeURIComponent(String(id))}/usage`,
  )
  return data
}

/** 确认（或提交编辑后的）综述大纲；大纲为空表示接受智能体最初生成的内容。 */
export async function confirmTaskOutline(id: EntityId, outline: string): Promise<Task> {
  const payload: ConfirmOutlinePayload = { outline }
  const { data } = await http.post<Task>(
    `/tasks/${encodeURIComponent(String(id))}/confirm`,
    payload,
  )
  return data
}

/** 失败任务从最近 Checkpoint 恢复；返回当前 TaskView。 */
export async function retryTask(id: EntityId): Promise<Task> {
  const { data } = await http.post<Task>(`/tasks/${encodeURIComponent(String(id))}/retry`)
  return data
}

/** 基于已取消任务的问题、关键词和 options 创建一个全新的研究任务。 */
export async function rerunTask(
  id: EntityId,
  idempotencyKey: string,
): Promise<TaskCreateResponse> {
  const { data } = await http.post<TaskCreateResponse>(
    `/tasks/${encodeURIComponent(String(id))}/rerun`,
    undefined,
    { headers: { 'Idempotency-Key': idempotencyKey } },
  )
  return data
}

/** 取消任务；后端立即记录取消并返回当前 TaskView。 */
export async function cancelTask(id: EntityId): Promise<Task> {
  const { data } = await http.post<Task>(`/tasks/${encodeURIComponent(String(id))}/cancel`)
  return data
}

function exportFallbackFilename(id: EntityId, format: TaskExportFormat): string {
  const safeId = String(id).replace(/[^A-Za-z0-9_-]/g, '') || 'task'
  return `ai4research-review-${safeId}.${format}`
}

/**
 * 下载已完成综述的导出文件。
 * 使用 blob 响应保留鉴权请求头；DOCX/PDF 由服务端按需生成，因此给足生成时间。
 */
export async function downloadTaskExport(
  id: EntityId,
  format: TaskExportFormat,
): Promise<TaskExportDownload> {
  const response = await http.get<Blob>(
    `/tasks/${encodeURIComponent(String(id))}/exports/${format}`,
    {
      responseType: 'blob',
      // 导出接口返回 Markdown/DOCX/PDF，覆盖 http 实例默认的 Accept: application/json。
      headers: { Accept: '*/*' },
      // 比服务端默认的 120 秒 Pandoc 超时略长，优先让后端返回 EXPORT_TIMEOUT 文案。
      timeout: 150000,
    },
  )
  const rawHeader = response.headers['content-disposition']
  const contentDisposition = typeof rawHeader === 'string' ? rawHeader : null
  return {
    blob: response.data,
    filename: parseContentDispositionFilename(
      contentDisposition,
      exportFallbackFilename(id, format),
    ),
  }
}

export async function getTaskReview(id: EntityId): Promise<ReviewResponse> {
  const { data } = await http.get<ReviewResponse>(
    `/tasks/${encodeURIComponent(String(id))}/review`,
  )
  return data
}

function asNullableString(value: unknown): string | null {
  if (typeof value === 'string') return value
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return null
}

function toFiniteNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const numeric = Number(value)
    if (Number.isFinite(numeric)) return numeric
  }
  return null
}

/** 将一条 SSE 帧解析为 TaskEvent；无法解析或缺少 seq 的帧会被忽略。 */
function parseTaskEventFrame(
  frame: SseFrame,
  fallbackTaskId: EntityId,
  fallbackRunId: string | null,
  fallbackSchemaVersion: number | string,
): TaskEvent | null {
  const raw = frame.data.trim()
  if (!raw) return null

  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    console.warn('[AI4Research] 忽略无法解析为 JSON 的 SSE 事件。')
    return null
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null

  const record = parsed as Record<string, unknown>
  const seq = toFiniteNumber(record.seq) ?? toFiniteNumber(frame.id)
  if (seq === null) {
    console.warn('[AI4Research] 忽略缺少 seq 的 SSE 事件。')
    return null
  }

  const rawData = record.data
  const data: TaskEventData =
    rawData && typeof rawData === 'object' && !Array.isArray(rawData)
      ? (rawData as TaskEventData)
      : {}

  const schemaVersion = record.schema_version
  const rawTaskId = record.task_id
  const taskId: EntityId =
    typeof rawTaskId === 'string' || typeof rawTaskId === 'number' ? rawTaskId : fallbackTaskId

  return {
    schema_version:
      typeof schemaVersion === 'string' || typeof schemaVersion === 'number'
        ? schemaVersion
        : fallbackSchemaVersion,
    run_id: asNullableString(record.run_id) ?? fallbackRunId,
    task_id: taskId,
    seq,
    node: asNullableString(record.node),
    agent: asNullableString(record.agent),
    type: typeof record.type === 'string' && record.type.trim() ? record.type : 'message',
    status: asNullableString(record.status),
    data,
    ts: typeof record.ts === 'string' ? record.ts : '',
  }
}

async function readErrorPayload(response: Response): Promise<ApiErrorPayload | null> {
  try {
    const text = await response.text()
    if (!text) return null
    const parsed: unknown = JSON.parse(text)
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as ApiErrorPayload
    }
    return null
  } catch {
    return null
  }
}

/**
 * 使用 fetch + ReadableStream 消费任务 SSE 流。
 * 必须用 fetch 才能附带 Authorization；支持 Last-Event-ID 续传。
 * 流自然结束时 resolve；网络失败 / 非 2xx 时抛出 SseRequestError。
 */
export async function streamTaskEvents(
  taskId: EntityId,
  options: TaskStreamOptions,
): Promise<void> {
  const headers: Record<string, string> = {
    Accept: 'text/event-stream',
    Authorization: `Bearer ${options.token}`,
  }
  if (options.lastEventId) headers['Last-Event-ID'] = options.lastEventId

  let response: Response
  try {
    response = await fetch(
      `${API_BASE}/tasks/${encodeURIComponent(String(taskId))}/events`,
      {
        method: 'GET',
        headers,
        cache: 'no-store',
        signal: options.signal,
      },
    )
  } catch (error) {
    if (isAbortError(error)) throw error
    throw new SseRequestError('无法连接实时进度服务，请检查网络后重试。', null, true)
  }

  if (response.status === 401) {
    notifyUnauthorized()
    throw new SseRequestError('登录状态已失效，请重新登录。', 401, false)
  }

  if (!response.ok) {
    const payload = await readErrorPayload(response)
    const message = resolveErrorMessage(
      response.status,
      payload,
      '无法获取实时进度，请稍后重试。',
    )
    const retriable =
      response.status === 408 ||
      response.status === 425 ||
      response.status === 429 ||
      response.status >= 500
    throw new SseRequestError(message, response.status, retriable)
  }

  const contentType = response.headers.get('content-type')
  if (contentType && !contentType.toLowerCase().includes('text/event-stream')) {
    throw new SseRequestError('实时进度服务返回了无法识别的内容，请稍后重试。', response.status, true)
  }

  if (!response.body) {
    throw new SseRequestError('服务未返回可读取的实时进度流。', response.status, true)
  }

  options.onOpen?.()

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  const parser = new SseParser(options.lastEventId ?? null)

  // 后端可能不回传 schema_version / run_id / task_id，用任务快照中的已知值兜底。
  let fallbackSchemaVersion: number | string = 1
  let fallbackRunId: string | null = null
  let fallbackTaskId: EntityId = taskId

  const handleFrame = (frame: SseFrame): void => {
    if (!frame.data.trim()) return
    // 仅用于兜底：从已经成功解析的记录里记住 schema_version / run_id。
    try {
      const peek = JSON.parse(frame.data) as Record<string, unknown>
      if (typeof peek.schema_version === 'string' || typeof peek.schema_version === 'number') {
        fallbackSchemaVersion = peek.schema_version
      }
      if (typeof peek.run_id === 'string') fallbackRunId = peek.run_id
      if (typeof peek.task_id === 'string' || typeof peek.task_id === 'number') {
        fallbackTaskId = peek.task_id
      }
    } catch {
      // parseTaskEventFrame 会再次解析并忽略错误。
    }

    const event = parseTaskEventFrame(frame, fallbackTaskId, fallbackRunId, fallbackSchemaVersion)
    if (!event) return
    try {
      options.onEvent(event, { id: frame.id })
    } catch (callbackError) {
      // 页面渲染异常不应中断 SSE 消费。
      console.error('[AI4Research] 处理 SSE 事件时发生异常。', callbackError)
    }
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      if (value) {
        const chunk = decoder.decode(value, { stream: true })
        for (const frame of parser.feed(chunk)) handleFrame(frame)
      }
    }
    const tail = decoder.decode()
    for (const frame of parser.feed(tail)) handleFrame(frame)
    for (const frame of parser.flush()) handleFrame(frame)
  } finally {
    if (options.signal.aborted) {
      try {
        await reader.cancel()
      } catch {
        // 连接已经中断，无需处理。
      }
    }
    try {
      reader.releaseLock()
    } catch {
      // releaseLock 在仍有 pending read 的极少数环境下可能抛错，忽略即可。
    }
  }
}
