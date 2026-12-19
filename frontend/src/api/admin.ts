import type {
  AdminUser,
  AdminUserListResponse,
  AdminUserPatch,
  EntityId,
} from '@/types'
import http from './http'

export interface AdminUsersQuery {
  page: number
  size: number
  query?: string
}

export async function listAdminUsers({
  page,
  size,
  query,
}: AdminUsersQuery): Promise<AdminUserListResponse> {
  const params: Record<string, string | number> = { page, size }
  const keyword = query?.trim()
  if (keyword) params.query = keyword
  const { data } = await http.get<AdminUserListResponse>('/admin/users', { params })
  return data
}

export async function updateAdminUser(
  id: EntityId,
  patch: AdminUserPatch,
): Promise<AdminUser> {
  const { data } = await http.patch<AdminUser>(
    `/admin/users/${encodeURIComponent(String(id))}`,
    patch,
  )
  return data
}

export interface AdminResetPasswordPayload {
  new_password: string
}

/** 管理员直接重置目标用户密码；成功后目标用户的现有登录会话会失效。 */
export async function resetAdminUserPassword(
  id: EntityId,
  payload: AdminResetPasswordPayload,
): Promise<AdminUser> {
  const { data } = await http.post<AdminUser>(
    `/admin/users/${encodeURIComponent(String(id))}/reset-password`,
    payload,
  )
  return data
}

/** 管理员重置目标用户当天的研究额度；历史记录与其他日期不受影响。 */
export async function resetAdminUserQuota(id: EntityId): Promise<AdminUser> {
  const { data } = await http.post<AdminUser>(
    `/admin/users/${encodeURIComponent(String(id))}/reset-quota`,
  )
  return data
}
