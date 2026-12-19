/** 为一次研究任务创建请求生成幂等键。不是安全凭证，仅用于避免重复创建。 */
export function createIdempotencyKey(): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID()
    }
  } catch {
    // 非安全上下文或旧浏览器中回退到手写标识。
  }
  const random = Math.random().toString(36).slice(2, 12)
  return `ai4r-${Date.now().toString(36)}-${random}`
}
