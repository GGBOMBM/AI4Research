import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as authApi from '@/api/auth'
import type { LoginPayload, RegisterPayload } from '@/api/auth'
import type { AuthResponse, MeResponse, Quota, User } from '@/types'
import { getErrorMessage, getErrorStatus } from '@/utils/errors'
import { clearStoredToken, readStoredToken, writeStoredToken } from '@/utils/token'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(readStoredToken())
  const user = ref<User | null>(null)
  const quota = ref<Quota | null>(null)
  const initialized = ref(false)
  const restoreError = ref('')

  let restorePromise: Promise<void> | null = null

  const isAuthenticated = computed(() => Boolean(token.value && user.value))
  const isAdmin = computed(() => user.value?.role === 'ADMIN')
  const displayName = computed(
    () => user.value?.display_name?.trim() || user.value?.username || '研究者',
  )
  const remaining = computed(() => quota.value?.remaining ?? null)
  const quotaLimit = computed(() => quota.value?.limit ?? 3)

  function applyAuth(response: AuthResponse): boolean {
    // 要求邮箱验证的注册流程可能只返回待验证状态；绝不能把 null 写入登录 token。
    if (!response.token) return false
    token.value = response.token
    writeStoredToken(response.token)
    user.value = response.user
    quota.value = response.quota
    initialized.value = true
    restoreError.value = ''
    return true
  }

  /** 应用账号资料更新接口返回的 user / quota，不改变当前 token。 */
  function applyMe(response: MeResponse): void {
    user.value = response.user
    quota.value = response.quota
  }

  function clearSession(): void {
    token.value = ''
    user.value = null
    quota.value = null
    clearStoredToken()
  }

  function logout(): void {
    clearSession()
    restoreError.value = ''
  }

  /**
   * 应用启动时若 localStorage 中存在 token，则调用 /auth/me 恢复用户与额度。
   * 网络失败时会保留 token 并记录 restoreError，方便用户回到登录页重新登录。
   */
  async function restore(): Promise<void> {
    if (initialized.value) return
    if (restorePromise) return restorePromise

    restoreError.value = ''
    restorePromise = (async () => {
      const stored = readStoredToken()
      token.value = stored
      if (!stored) {
        initialized.value = true
        return
      }
      try {
        const data = await authApi.getMe()
        token.value = stored
        user.value = data.user
        quota.value = data.quota
      } catch (error) {
        // 全局 401 拦截器会清理会话；这里补齐兜底并在登录页展示原因。
        if (getErrorStatus(error) === 401) {
          clearSession()
          restoreError.value = '登录状态已失效，请重新登录。'
        } else {
          restoreError.value = getErrorMessage(error, '无法恢复上次登录，请重新登录。')
        }
      } finally {
        initialized.value = true
        restorePromise = null
      }
    })()

    return restorePromise
  }

  async function signIn(payload: LoginPayload): Promise<AuthResponse> {
    const response = await authApi.login(payload)
    applyAuth(response)
    return response
  }

  async function signUp(payload: RegisterPayload): Promise<AuthResponse> {
    const response = await authApi.register(payload)
    applyAuth(response)
    return response
  }

  async function refreshQuota(): Promise<Quota> {
    const next = await authApi.getQuota()
    quota.value = next
    return next
  }

  async function refreshMe(): Promise<void> {
    const data = await authApi.getMe()
    applyMe(data)
  }

  function setQuota(next: Quota): void {
    quota.value = next
  }

  return {
    token,
    user,
    quota,
    initialized,
    restoreError,
    isAuthenticated,
    isAdmin,
    displayName,
    remaining,
    quotaLimit,
    restore,
    signIn,
    signUp,
    refreshQuota,
    refreshMe,
    setQuota,
    applyAuth,
    applyMe,
    clearSession,
    logout,
  }
})
