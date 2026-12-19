/**
 * AI4Research 前端数据类型。
 * 与后端 API 契约保持一致：JSON 字段统一使用 snake_case。
 */

export type EntityId = string | number

export type UserRole = 'USER' | 'ADMIN'

export type TaskStatus =
  | 'PENDING'
  | 'PLANNING'
  | 'SEARCHING'
  | 'READING'
  | 'OUTLINING'
  | 'AWAITING_CONFIRM'
  | 'WRITING'
  | 'VERIFYING'
  | 'COMPLETED'
  | 'FAILED'
  | 'RETRYING'
  | 'CANCELLED'

export interface User {
  id: EntityId
  username: string
  display_name: string | null
  email: string | null
  /** 仅在有邮箱时有验证意义；旧响应缺少该字段时按未验证处理。 */
  email_verified?: boolean
  role: UserRole
  enabled: boolean
  created_at: string
}

export interface Quota {
  limit: number
  used: number
  remaining: number
  date: string
  resets_at: string
}

export interface AdminUser extends User {
  quota: Quota
}

export interface AuthResponse {
  /** 要求邮箱验证的注册流程可能只返回待验证状态，此时 token 为 null。 */
  token: string | null
  user: User
  quota: Quota
  /** 有邮箱但邮箱尚未验证时为 true。 */
  email_verification_pending?: boolean
}

export interface MessageResponse {
  message: string
}

export interface MeResponse {
  user: User
  quota: Quota
}

export interface Task {
  id: EntityId
  question: string
  keywords: string[]
  status: TaskStatus
  progress: number
  current_node: string | null
  current_agent: string | null
  error: string | null
  run_id: string | null
  created_at: string
  updated_at: string | null
  started_at: string | null
  finished_at: string | null
}

export interface PageResponse<T> {
  items: T[]
  page: number
  size: number
  total: number
}

export type TaskListResponse = PageResponse<Task>
export type AdminUserListResponse = PageResponse<AdminUser>

export interface TaskCreatePayload {
  question: string
  keywords?: string[]
  options?: Record<string, unknown>
}

export interface TaskCreateResponse {
  task: Task
  quota: Quota
}

export interface TaskEventData {
  progress?: number
  task_status?: TaskStatus
  message?: string
  warning?: string
  /** outline.ready / run.awaiting_confirmation 事件携带的待确认大纲。 */
  outline?: string
  [key: string]: unknown
}

export interface TaskEvent {
  schema_version: number | string
  run_id: string | null
  task_id: EntityId
  seq: number
  node: string | null
  agent: string | null
  type: string
  status: string | null
  data: TaskEventData
  ts: string
}

export interface TaskUsageItem {
  node?: string | null
  kind?: string | null
  model?: string | null
  prompt_tokens?: number | null
  completion_tokens?: number | null
  total_tokens?: number | null
}

export interface TaskUsageResponse {
  task_id?: string | null
  items?: TaskUsageItem[] | null
  prompt_tokens?: number | null
  completion_tokens?: number | null
  total_tokens?: number | null
  /** 0 表示未设置预算上限；此时 remaining_tokens 通常为 -1。 */
  token_limit?: number | null
  remaining_tokens?: number | null
  budget_exceeded?: boolean | null
}

export interface Paper {
  index: number
  paper_id: string
  title: string
  authors: string[] | string | null
  year: number | string | null
  venue: string | null
  doi: string | null
  source: string | null
  url: string | null
  abstract: string | null
  cited?: boolean
  verified?: boolean
  /** 证据来源级别：fulltext 表示已解析开放获取全文，abstract 表示回退到摘要。 */
  evidence_level?: string | null
  /** 已解析全文的字符数；仅部分结果提供。 */
  fulltext_chars?: number | string | null
}

export interface CitationReportItem {
  index: number
  paper_id: string
  title: string
  cited: boolean
  verified: boolean
}

export interface ReviewResult {
  schema_version: number | string
  question: string
  keywords: string[]
  queries: unknown[]
  papers: Paper[]
  citation_report: CitationReportItem[]
  warnings?: string[]
}

export interface ReviewResponse {
  report_markdown: string
  result: ReviewResult
}

export interface AdminUserPatch {
  enabled?: boolean
  role?: UserRole
}

export interface ApiErrorPayload {
  code?: string
  message?: string
  details?: unknown
}
