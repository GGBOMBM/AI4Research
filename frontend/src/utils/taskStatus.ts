import type { TaskStatus } from '@/types'

export type TaskStatusTone = 'neutral' | 'progress' | 'success' | 'warning' | 'danger' | 'muted'

export interface TaskStatusMeta {
  label: string
  tone: TaskStatusTone
  description: string
}

export const TASK_STATUS_META: Record<TaskStatus, TaskStatusMeta> = {
  PENDING: {
    label: '排队中',
    tone: 'neutral',
    description: '任务已创建，等待智能体开始处理。',
  },
  PLANNING: {
    label: '规划中',
    tone: 'progress',
    description: '拆解研究问题，生成检索策略。',
  },
  SEARCHING: {
    label: '检索中',
    tone: 'progress',
    description: '在多个学术来源中检索相关论文。',
  },
  READING: {
    label: '阅读中',
    tone: 'progress',
    description: '解析摘要或可用的开放获取全文，抽取证据片段与笔记。',
  },
  OUTLINING: {
    label: '组织提纲',
    tone: 'progress',
    description: '基于证据生成综述大纲，准备进入人工确认。',
  },
  AWAITING_CONFIRM: {
    label: '等待确认',
    tone: 'warning',
    description: '综述大纲已生成，等待你确认或编辑后继续撰写。',
  },
  WRITING: {
    label: '撰写中',
    tone: 'progress',
    description: '依据证据分节撰写综述。',
  },
  VERIFYING: {
    label: '核验中',
    tone: 'progress',
    description: '回查引用真实性与证据支持。',
  },
  COMPLETED: {
    label: '已完成',
    tone: 'success',
    description: '综述与引用核验结果已生成。',
  },
  FAILED: {
    label: '执行失败',
    tone: 'danger',
    description: '任务执行失败，请查看错误信息。',
  },
  RETRYING: {
    label: '恢复执行',
    tone: 'progress',
    description: '正在从上次失败的 Checkpoint 恢复执行。',
  },
  CANCELLED: {
    label: '已取消',
    tone: 'muted',
    description: '任务已取消。',
  },
}

export const TASK_STATUSES = Object.keys(TASK_STATUS_META) as TaskStatus[]

const TERMINAL_STATUSES = new Set<string>(['COMPLETED', 'FAILED', 'CANCELLED'])

export function isTaskStatus(value: unknown): value is TaskStatus {
  return typeof value === 'string' && (TASK_STATUSES as string[]).includes(value)
}

export function isTerminalStatus(status: unknown): boolean {
  return typeof status === 'string' && TERMINAL_STATUSES.has(status)
}

export function getTaskStatusMeta(status: string | null | undefined): TaskStatusMeta {
  if (isTaskStatus(status)) return TASK_STATUS_META[status]
  return {
    label: status?.trim() || '未知状态',
    tone: 'neutral',
    description: '任务状态暂不可用。',
  }
}

export function getTaskStatusLabel(status: string | null | undefined): string {
  return getTaskStatusMeta(status).label
}
