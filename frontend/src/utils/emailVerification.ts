import { verifyEmail } from '@/api/auth'
import { getErrorMessage } from './errors'

export interface VerificationOutcome {
  status: 'success' | 'error'
  message: string
}

const VERIFY_STORAGE_PREFIX = 'ai4research:email-verify:'
// 这些状态必须位于组件实例之外，才能在重复挂载 / HMR 时复用进行中的请求与已完成结果。
const attemptedOutcomes = new Map<string, VerificationOutcome>()
const inFlightVerifications = new Map<string, Promise<VerificationOutcome>>()

function isVerificationOutcome(value: unknown): value is VerificationOutcome {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  return (
    (record.status === 'success' || record.status === 'error') &&
    typeof record.message === 'string'
  )
}

function readStoredOutcome(token: string): VerificationOutcome | null {
  const memory = attemptedOutcomes.get(token)
  if (memory) return memory
  if (typeof window === 'undefined') return null
  try {
    const raw = window.sessionStorage.getItem(VERIFY_STORAGE_PREFIX + token)
    if (!raw) return null
    const parsed: unknown = JSON.parse(raw)
    if (!isVerificationOutcome(parsed)) return null
    attemptedOutcomes.set(token, parsed)
    return parsed
  } catch {
    return null
  }
}

function storeOutcome(token: string, outcome: VerificationOutcome): void {
  attemptedOutcomes.set(token, outcome)
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(
      VERIFY_STORAGE_PREFIX + token,
      JSON.stringify(outcome),
    )
  } catch {
    // 浏览器禁用 sessionStorage 时仍保留当前页面内存中的去重结果。
  }
}

async function requestVerification(token: string): Promise<VerificationOutcome> {
  try {
    const response = await verifyEmail({ token })
    const outcome: VerificationOutcome = {
      status: 'success',
      message: response.message || '邮箱验证成功。',
    }
    storeOutcome(token, outcome)
    return outcome
  } catch (error) {
    const outcome: VerificationOutcome = {
      status: 'error',
      message: getErrorMessage(error, '邮箱验证失败或链接已失效，请重新获取验证邮件。'),
    }
    storeOutcome(token, outcome)
    return outcome
  }
}

/**
 * 运行邮箱验证并缓存结果。
 * 未完成请求在模块级去重；已完成结果保存在内存与 sessionStorage 中，
 * 因此重复挂载或刷新不会再次消费一次性令牌。force 仅用于用户主动重试。
 */
export async function runEmailVerification(
  token: string,
  force = false,
): Promise<VerificationOutcome> {
  const running = inFlightVerifications.get(token)
  if (running) return running
  if (!force) {
    const cached = readStoredOutcome(token)
    if (cached) return cached
  }

  const task = requestVerification(token).finally(() => {
    inFlightVerifications.delete(token)
  })
  inFlightVerifications.set(token, task)
  return task
}
