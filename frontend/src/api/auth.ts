import type { AuthResponse, MeResponse, MessageResponse, Quota } from '@/types'
import http from './http'

export interface LoginPayload {
  username: string
  password: string
}

export interface RegisterPayload {
  username: string
  password: string
  display_name?: string
  email?: string
}

export interface UpdateProfilePayload {
  display_name?: string | null
  email?: string | null
}

export interface ChangePasswordPayload {
  current_password: string
  new_password: string
}

export interface EmailPayload {
  email: string
}

export interface VerifyEmailPayload {
  token: string
}

export interface ResetPasswordPayload {
  token: string
  new_password: string
}

export async function login(payload: LoginPayload): Promise<AuthResponse> {
  const { data } = await http.post<AuthResponse>('/auth/login', payload)
  return data
}

export async function register(payload: RegisterPayload): Promise<AuthResponse> {
  const { data } = await http.post<AuthResponse>('/auth/register', payload)
  return data
}

export async function getMe(): Promise<MeResponse> {
  const { data } = await http.get<MeResponse>('/auth/me')
  return data
}

export async function getQuota(): Promise<Quota> {
  const { data } = await http.get<Quota>('/quota')
  return data
}

/** 更新当前用户资料；显示名称留空回退为用户名，邮箱留空即清空。 */
export async function updateProfile(payload: UpdateProfilePayload): Promise<MeResponse> {
  const { data } = await http.patch<MeResponse>('/auth/profile', payload)
  return data
}

/** 修改密码；后端会吊销旧 token，并在响应中返回新的 token / user / quota。 */
export async function changePassword(payload: ChangePasswordPayload): Promise<AuthResponse> {
  const { data } = await http.post<AuthResponse>('/auth/change-password', payload)
  return data
}

export async function verifyEmail(payload: VerifyEmailPayload): Promise<MessageResponse> {
  const { data } = await http.post<MessageResponse>('/auth/verify-email', payload)
  return data
}

export async function resendVerificationEmail(payload: EmailPayload): Promise<MessageResponse> {
  const { data } = await http.post<MessageResponse>('/auth/resend-verification', payload)
  return data
}

export async function forgotPassword(payload: EmailPayload): Promise<MessageResponse> {
  const { data } = await http.post<MessageResponse>('/auth/forgot-password', payload)
  return data
}

export async function resetPassword(payload: ResetPasswordPayload): Promise<MessageResponse> {
  const { data } = await http.post<MessageResponse>('/auth/reset-password', payload)
  return data
}
