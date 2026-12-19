export const TOKEN_STORAGE_KEY = 'ai4research_token'

/** localStorage 在隐私模式或存储受限时可能抛错，这里统一做降级。 */
export function readStoredToken(): string {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY) ?? ''
  } catch {
    return ''
  }
}

export function writeStoredToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } catch {
    // 浏览器禁止存储时，本次会话仍可依赖内存中的 token 工作。
  }
}

export function clearStoredToken(): void {
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    // 忽略存储不可用的情况。
  }
}
