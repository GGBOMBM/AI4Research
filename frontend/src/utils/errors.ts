import axios, { type AxiosError } from 'axios'
import type { ApiErrorPayload } from '@/types'

const HTTP_MESSAGES: Record<number, string> = {
  400: '请求参数有误，请检查后重试。',
  401: '登录状态已失效，请重新登录。',
  403: '没有权限执行此操作。',
  404: '请求的内容不存在或已被删除。',
  405: '当前请求方式不被支持。',
  408: '请求超时，请稍后重试。',
  409: '操作发生冲突，请刷新后重试。',
  413: '提交的内容过大，请精简后重试。',
  422: '提交的内容未通过校验，请检查后重试。',
  429: '今日研究额度已用完，请于次日重置后再试。',
  500: '服务器内部错误，请稍后重试。',
  502: '服务暂时不可用，请稍后重试。',
  503: '服务暂时不可用，请稍后重试。',
  504: '服务器响应超时，请稍后重试。',
}

/** 后端错误码的兜底中文文案；后端返回中文 message 时优先使用后端文案。 */
const CODE_MESSAGES: Record<string, string> = {
  BAD_CREDENTIALS: '用户名或密码错误，请检查后重试。',
  INVALID_CREDENTIALS: '用户名或密码错误，请检查后重试。',
  INVALID_PASSWORD: '用户名或密码错误，请检查后重试。',
  UNAUTHORIZED: '登录状态已失效，请重新登录。',
  INVALID_TOKEN: '登录状态已失效，请重新登录。',
  TOKEN_EXPIRED: '登录状态已失效，请重新登录。',
  TOKEN_INVALID: '登录状态已失效，请重新登录。',
  FORBIDDEN: '没有权限执行此操作。',
  ACCESS_DENIED: '没有权限执行此操作。',
  ACCOUNT_DISABLED: '账号已被禁用，请联系管理员。',
  USER_DISABLED: '账号已被停用，请联系管理员。',
  INVALID_CURRENT_PASSWORD: '当前密码不正确，请重新输入。',
  PASSWORD_UNCHANGED: '新密码不能与当前密码相同。',
  EMAIL_NOT_VERIFIED: '请先完成邮箱验证，再登录。',
  EMAIL_REQUIRED: '当前操作需要绑定有效邮箱，请填写邮箱后再试。',
  EMAIL_TAKEN: '该邮箱已被其他账号使用，请更换邮箱。',
  EMAIL_MISSING: '当前账号尚未绑定邮箱，请先绑定邮箱。',
  MAIL_UNAVAILABLE: '邮件服务暂时不可用，请稍后重试或联系管理员。',
  INVALID_ACCOUNT_TOKEN: '链接无效或已过期，请重新获取。',
  USERNAME_TAKEN: '该用户名已被占用，请更换后重试。',
  USERNAME_EXISTS: '该用户名已被占用，请更换后重试。',
  USER_ALREADY_EXISTS: '该用户名已被占用，请更换后重试。',
  REGISTRATION_DISABLED: '当前暂未开放注册。',
  QUOTA_EXCEEDED: '今日研究额度已用完，请于次日重置后再试。',
  QUOTA_EXHAUSTED: '今日研究额度已用完，请于次日重置后再试。',
  DAILY_QUOTA_EXCEEDED: '今日研究额度已用完，请于次日重置后再试。',
  TASK_NOT_FOUND: '研究任务不存在或已被删除。',
  TASK_NOT_AWAITING_CONFIRM: '任务当前不在等待确认状态，请刷新任务后再试。',
  TASK_NOT_RETRYABLE: '任务没有可恢复的 Checkpoint，或当前状态不支持重试。',
  TASK_NOT_FAILED: '只有失败的任务可以重试。',
  TASK_NOT_CANCELLED: '只有已取消的任务可以重新运行。',
  TASK_BUSY: '任务正在处理中，请稍候片刻再试。',
  AGENT_UNAVAILABLE: '智能体服务暂时不可用，请稍后重试。',
  RUN_NOT_FOUND: '任务运行记录不存在，请返回工作台重新创建研究。',
  REVIEW_NOT_READY: '综述结果尚未生成，请稍后重试。',
  ARTIFACT_NOT_FOUND: '综述产物尚未生成，请稍后重试。',
  UNSUPPORTED_EXPORT_FORMAT: '暂不支持该导出格式，请选择 Markdown、Word 或 PDF。',
  EXPORT_ENGINE_UNAVAILABLE: '导出引擎暂时不可用，请稍后重试或先下载 Markdown。',
  EXPORT_FAILED: '综述文件生成失败，请稍后重试。',
  EXPORT_TIMEOUT: '导出文件生成超时，请稍后重试。',
  USER_NOT_FOUND: '用户不存在或已被删除。',
  CANNOT_DISABLE_SELF: '不能停用当前登录的账号。',
  CANNOT_CHANGE_OWN_ROLE: '不能修改当前登录账号的角色。',
  CANNOT_RESET_SELF: '不能在此重置自己的密码，请在账号设置中修改。',
  INVALID_IDEMPOTENCY_KEY: '请求标识无效，请重试。',
  INVALID_BODY: '请求内容格式不正确。',
  INVALID_ARGUMENT: '请求参数有误，请检查后重试。',
  VALIDATION_ERROR: '提交的内容未通过校验，请检查后重试。',
  CONFLICT: '操作发生冲突，请刷新后重试。',
  RATE_LIMITED: '操作过于频繁，请稍后重试。',
  INTERNAL_ERROR: '服务器内部错误，请稍后重试。',
}

const CHINESE_PATTERN = /[\u3400-\u9fff]/

export function hasChinese(value: string): boolean {
  return CHINESE_PATTERN.test(value)
}

export function getErrorStatus(error: unknown): number | null {
  if (axios.isAxiosError(error)) {
    return error.response?.status ?? null
  }
  if (error instanceof Error && 'status' in error) {
    const status = (error as Error & { status?: unknown }).status
    return typeof status === 'number' ? status : null
  }
  return null
}

export function getErrorPayload(error: unknown): ApiErrorPayload | null {
  if (!axios.isAxiosError(error)) return null
  const payload = (error as AxiosError<ApiErrorPayload>).response?.data
  if (payload && typeof payload === 'object') return payload
  return null
}

export function isUnauthorizedError(error: unknown): boolean {
  return getErrorStatus(error) === 401
}

/** 请求是否未拿到任何 HTTP 响应（断网、连接失败、超时等）。 */
export function isUncertainRequestError(error: unknown): boolean {
  return axios.isAxiosError(error) && !error.response
}

/**
 * 将 HTTP 状态、后端错误码 / message 转换为清晰的中文提示。
 * fallback 用于特定场景覆盖默认状态文案（例如登录接口的 401 表示账号或密码错误）。
 */
export function resolveErrorMessage(
  status: number | null,
  payload: ApiErrorPayload | null,
  fallback = '操作失败，请稍后重试。',
): string {
  const rawCode = typeof payload?.code === 'string' ? payload.code.trim() : ''
  const codeMessage = rawCode ? CODE_MESSAGES[rawCode.toUpperCase()] : undefined
  const backendMessage =
    typeof payload?.message === 'string' && payload.message.trim() && hasChinese(payload.message)
      ? payload.message.trim()
      : ''

  // 额度耗尽是明确且需要突出展示的状态，始终给出中文额度说明。
  if (status === 429) {
    return backendMessage || codeMessage || HTTP_MESSAGES[429]
  }

  if (status === 401 && fallback && fallback !== '操作失败，请稍后重试。') {
    return codeMessage || backendMessage || fallback
  }

  if (codeMessage) return codeMessage
  if (backendMessage) return backendMessage
  if (status !== null && HTTP_MESSAGES[status]) return HTTP_MESSAGES[status]
  return fallback
}

export function getErrorMessage(error: unknown, fallback = '操作失败，请稍后重试。'): string {
  if (axios.isAxiosError(error)) {
    if (!error.response) {
      if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
        return '请求超时，请稍后重试。'
      }
      if (typeof navigator !== 'undefined' && navigator.onLine === false) {
        return '当前网络不可用，请检查网络连接后重试。'
      }
      return '无法连接服务器，请检查网络或稍后重试。'
    }
    return resolveErrorMessage(error.response.status, getErrorPayload(error), fallback)
  }

  if (error instanceof Error && hasChinese(error.message)) {
    return error.message
  }

  return fallback
}

/**
 * 下载接口使用 responseType: 'blob'，失败时 JSON 错误体也会以 Blob 形式出现。
 * 先尽量解析错误 Blob，再复用现有错误映射；解析失败时回退到普通错误处理。
 */
export async function getDownloadErrorMessage(
  error: unknown,
  fallback = '下载失败，请稍后重试。',
): Promise<string> {
  if (axios.isAxiosError(error)) {
    const response = error.response
    const responseData: unknown = response?.data
    if (response && typeof Blob !== 'undefined' && responseData instanceof Blob) {
      try {
        const text = await responseData.text()
        if (text.trim()) {
          const parsed: unknown = JSON.parse(text)
          if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
            return resolveErrorMessage(response.status, parsed as ApiErrorPayload, fallback)
          }
        }
      } catch {
        // 非 JSON 错误体（例如网关 HTML）使用通用错误映射。
      }
    }
  }
  return getErrorMessage(error, fallback)
}
