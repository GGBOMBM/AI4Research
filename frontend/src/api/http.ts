import axios from 'axios'
import type { ApiErrorPayload } from '@/types'
import { readStoredToken } from '@/utils/token'

const http = axios.create({
  baseURL: '/api',
  timeout: 20000,
  headers: {
    Accept: 'application/json',
  },
})

type UnauthorizedHandler = () => void

let unauthorizedHandler: UnauthorizedHandler | null = null

/** 在应用入口注册：收到 401 时清理登录态并跳转登录页。 */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

/** 供 SSE 等非 axios 请求复用 401 处理。 */
export function notifyUnauthorized(): void {
  unauthorizedHandler?.()
}

http.interceptors.request.use((config) => {
  const token = readStoredToken()
  if (token) {
    config.headers.set('Authorization', `Bearer ${token}`)
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (axios.isAxiosError<ApiErrorPayload>(error) && error.response?.status === 401) {
      const url = error.config?.url ?? ''
      // 登录 / 注册接口的 401 是凭证错误，不应触发全局“登录失效”登出。
      if (!/\/auth\/(login|register)(?:[?#].*)?$/.test(url)) {
        notifyUnauthorized()
      }
    }
    return Promise.reject(error)
  },
)

export default http
