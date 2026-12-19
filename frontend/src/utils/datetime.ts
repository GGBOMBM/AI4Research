const TIME_ZONE = 'Asia/Shanghai'

const DATE_ONLY_PATTERN = /^\d{4}-\d{2}-\d{2}$/
const NAIVE_DATETIME_PATTERN = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?$/

/**
 * 后端 LocalDateTime 序列化为不带时区的字符串，其语义是 Asia/Shanghai 本地时间。
 * 显式补上 +08:00，避免用户在非中国时区时把它误当作浏览器本地时间。
 */
function toDate(value: string | number | Date): Date {
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (DATE_ONLY_PATTERN.test(trimmed)) {
      return new Date(`${trimmed}T00:00:00+08:00`)
    }
    if (NAIVE_DATETIME_PATTERN.test(trimmed)) {
      return new Date(`${trimmed.replace(' ', 'T')}+08:00`)
    }
    return new Date(trimmed)
  }
  return value instanceof Date ? value : new Date(value)
}

function parseDate(value: string | number | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null
  const date = toDate(value)
  return Number.isNaN(date.getTime()) ? null : date
}

function partsMap(date: Date, options: Intl.DateTimeFormatOptions): Record<string, string> {
  const formatter = new Intl.DateTimeFormat('zh-CN', { timeZone: TIME_ZONE, ...options })
  const result: Record<string, string> = {}
  for (const part of formatter.formatToParts(date)) {
    if (part.type !== 'literal') result[part.type] = part.value
  }
  return result
}

/** 以北京时间显示为 2026-12-18 20:05；无法解析时返回占位符。 */
export function formatDateTime(
  value: string | number | Date | null | undefined,
  fallback = '—',
): string {
  const date = parseDate(value)
  if (!date) return fallback
  try {
    const parts = partsMap(date, {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    })
    return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`
  } catch {
    return fallback
  }
}

/** 仅显示时分，用于列表中的紧凑时间。 */
export function formatDate(value: string | number | Date | null | undefined, fallback = '—'): string {
  const date = parseDate(value)
  if (!date) return fallback
  try {
    const parts = partsMap(date, {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    })
    return `${parts.year}-${parts.month}-${parts.day}`
  } catch {
    return fallback
  }
}

/** 事件流时间：HH:mm:ss（北京时间）。 */
export function formatClock(
  value: string | number | Date | null | undefined,
  fallback = '--:--:--',
): string {
  const date = parseDate(value)
  if (!date) return fallback
  try {
    const parts = partsMap(date, {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    })
    return `${parts.hour}:${parts.minute}:${parts.second}`
  } catch {
    return fallback
  }
}

/** 额度重置时间：12月19日 00:00；调用方按语境补充「（北京时间）」。 */
export function formatQuotaReset(value: string | null | undefined): string {
  const date = parseDate(value)
  if (!date) return '每日 00:00'
  try {
    // 注意：zh-CN 的 formatToParts 会把「月」作为 literal 拆出，month 本身只有数字。
    const parts = partsMap(date, {
      month: 'numeric',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    })
    return `${parts.month}月${parts.day}日 ${parts.hour}:${parts.minute}`
  } catch {
    return '每日 00:00'
  }
}

/** 工作台页头使用的问候语与日期，按北京时间计算。 */
export function getShanghaiGreeting(now = new Date()): { greeting: string; dateLine: string } {
  try {
    const time = partsMap(now, { hour: '2-digit', hourCycle: 'h23' })
    const date = partsMap(now, { month: 'numeric', day: 'numeric', weekday: 'long' })
    const hour = Number(time.hour)
    let greeting = '晚上好'
    if (hour < 5) greeting = '夜深了'
    else if (hour < 9) greeting = '早上好'
    else if (hour < 12) greeting = '上午好'
    else if (hour < 14) greeting = '中午好'
    else if (hour < 18) greeting = '下午好'
    return {
      greeting,
      dateLine: `${date.month}月${date.day}日 · ${date.weekday}`,
    }
  } catch {
    return { greeting: '你好', dateLine: '' }
  }
}

export function clampProgress(value: unknown): number {
  const numeric = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(numeric)) return 0
  return Math.min(100, Math.max(0, numeric))
}
