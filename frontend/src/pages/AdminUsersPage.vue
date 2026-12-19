<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Refresh, Search, UserFilled, WarningFilled } from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'
import {
  listAdminUsers,
  resetAdminUserPassword,
  resetAdminUserQuota,
  updateAdminUser,
} from '@/api/admin'
import { useAuthStore } from '@/stores/auth'
import type { AdminUser, Quota, UserRole } from '@/types'
import { formatDateTime } from '@/utils/datetime'
import { getErrorMessage, isUnauthorizedError } from '@/utils/errors'
import { passwordRule, sameAsRule } from '@/utils/validators'

const PAGE_SIZE = 20

const roleOptions: Array<{ label: string; value: UserRole }> = [
  { label: '普通用户', value: 'USER' },
  { label: '管理员', value: 'ADMIN' },
]

const auth = useAuthStore()

const users = ref<AdminUser[]>([])
const total = ref(0)
const page = ref(0)
const queryInput = ref('')
const appliedQuery = ref('')
const loading = ref(true)
const loadError = ref('')
const updatingKey = ref<string | null>(null)

const resetDialogVisible = ref(false)
const resetTarget = ref<AdminUser | null>(null)
const resetFormRef = ref<FormInstance>()
const resetSubmitting = ref(false)
const resetError = ref('')
const resetForm = reactive({
  new_password: '',
  confirm_password: '',
})

let requestSeq = 0
const roleSnapshots = new Map<string, UserRole>()

const updatingAny = computed(
  () => updatingKey.value !== null || resetSubmitting.value,
)
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE)))

const resetPasswordRules: FormRules = {
  new_password: [
    {
      validator: passwordRule({
        requiredMessage: '请输入新密码',
        min: 8,
        max: 72,
        lengthMessage: '密码长度需为 8–72 位',
      }),
      trigger: ['blur', 'change'],
    },
  ],
  confirm_password: [
    {
      validator: sameAsRule(() => resetForm.new_password, {
        requiredMessage: '请再次输入新密码',
        mismatchMessage: '两次输入的新密码不一致',
      }),
      trigger: ['blur', 'change'],
    },
  ],
}

watch(
  () => resetForm.new_password,
  () => {
    if (resetForm.confirm_password) {
      void resetFormRef.value?.validateField('confirm_password').catch(() => undefined)
    }
  },
)

watch(
  () => [resetForm.new_password, resetForm.confirm_password],
  () => {
    if (resetError.value) resetError.value = ''
  },
)

const summaryText = computed(() => {
  if (loading.value && users.value.length === 0) return '正在加载用户列表…'
  if (loadError.value && users.value.length === 0) return '暂时无法加载用户列表。'
  const base = `共 ${total.value} 位用户`
  if (appliedQuery.value) return `“${appliedQuery.value}” 的搜索结果：${base}。`
  return `${base}。`
})

function isSelf(user: AdminUser): boolean {
  return String(user.id) === String(auth.user?.id)
}

function displayNameOf(user: AdminUser): string {
  return user.display_name?.trim() || user.username?.trim() || '未命名用户'
}

function resetActionLabel(user: AdminUser): string {
  return isSelf(user)
    ? '请在账号设置中修改自己的密码'
    : `重置 ${displayNameOf(user)} 的密码`
}

function initialOf(user: AdminUser): string {
  const source = displayNameOf(user).trim() || '用'
  return Array.from(source)[0]?.toUpperCase() ?? '用'
}

function roleLabelOf(role: string): string {
  return role === 'ADMIN' ? '管理员' : '普通用户'
}

function emailStatusOf(user: AdminUser): 'none' | 'pending' | 'verified' {
  if (!user.email?.trim()) return 'none'
  return user.email_verified === true ? 'verified' : 'pending'
}

function emailStatusLabelOf(user: AdminUser): string {
  const status = emailStatusOf(user)
  if (status === 'verified') return '已验证'
  if (status === 'pending') return '待验证'
  return '未绑定'
}

function quotaOf(user: AdminUser): Quota | null {
  const raw = (user as AdminUser & { quota?: Quota | null }).quota
  return raw && typeof raw === 'object' ? raw : null
}

function quotaLimitOf(user: AdminUser): number {
  const raw = quotaOf(user)?.limit
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw <= 0) return 3
  return Math.floor(raw)
}

function quotaUsedOf(user: AdminUser): number {
  const raw = quotaOf(user)?.used
  if (typeof raw !== 'number' || !Number.isFinite(raw)) return 0
  return Math.max(0, Math.min(quotaLimitOf(user), Math.floor(raw)))
}

function quotaRemainingOf(user: AdminUser): number {
  const raw = quotaOf(user)?.remaining
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    return Math.max(0, Math.min(quotaLimitOf(user), Math.floor(raw)))
  }
  return Math.max(0, quotaLimitOf(user) - quotaUsedOf(user))
}

function quotaRemainingPercentOf(user: AdminUser): number {
  return Math.round((quotaRemainingOf(user) / quotaLimitOf(user)) * 100)
}

function quotaAriaLabel(user: AdminUser): string {
  return `今日剩余 ${quotaRemainingOf(user)} 次，共 ${quotaLimitOf(user)} 次`
}

function isUpdatingEnabled(user: AdminUser): boolean {
  return updatingKey.value === `enabled:${user.id}`
}

function isResettingQuota(user: AdminUser): boolean {
  return updatingKey.value === `quota:${user.id}`
}

async function fetchUsers(options: { clear?: boolean } = {}): Promise<void> {
  const requestId = ++requestSeq
  if (options.clear) users.value = []
  loading.value = true
  loadError.value = ''
  try {
    const response = await listAdminUsers({
      page: page.value,
      size: PAGE_SIZE,
      query: appliedQuery.value || undefined,
    })
    if (requestId !== requestSeq) return

    const items = Array.isArray(response.items) ? response.items : []
    const nextTotal = typeof response.total === 'number' ? response.total : items.length

    // 如果当前页因数据变化已越界，退回到最后一个有效页并重新请求。
    if (items.length === 0 && nextTotal > 0 && page.value > 0) {
      const lastPage = Math.max(0, Math.ceil(nextTotal / PAGE_SIZE) - 1)
      if (lastPage < page.value) {
        page.value = lastPage
        void fetchUsers({ clear: true })
        return
      }
    }

    users.value = items
    total.value = nextTotal
  } catch (error) {
    if (requestId !== requestSeq || isUnauthorizedError(error)) return
    loadError.value = getErrorMessage(error, '用户列表加载失败，请稍后重试。')
  } finally {
    if (requestId === requestSeq) loading.value = false
  }
}

function refreshUsers(): void {
  void fetchUsers()
}

function handleSearch(): void {
  page.value = 0
  appliedQuery.value = queryInput.value.trim()
  void fetchUsers({ clear: true })
}

function clearSearch(): void {
  queryInput.value = ''
  page.value = 0
  appliedQuery.value = ''
  void fetchUsers({ clear: true })
}

function handlePageChange(nextPage: number): void {
  if (loading.value || !Number.isFinite(nextPage)) return
  const zeroBased = Math.max(0, Math.round(nextPage) - 1)
  if (zeroBased === page.value) return
  page.value = zeroBased
  void fetchUsers({ clear: true })
}

function rememberRole(user: AdminUser): void {
  if (isSelf(user) || updatingAny.value) return
  roleSnapshots.set(String(user.id), user.role)
}

function handleRoleVisible(user: AdminUser, visible: boolean): void {
  if (visible) rememberRole(user)
}

function mergeUser(updated: AdminUser): void {
  const index = users.value.findIndex((item) => String(item.id) === String(updated.id))
  if (index === -1) return
  const previous = users.value[index]
  users.value.splice(index, 1, {
    ...previous,
    ...updated,
    quota: updated.quota ?? previous.quota,
  })
}

function openResetPasswordDialog(user: AdminUser): void {
  if (isSelf(user)) {
    ElMessage.warning('请在账号设置中修改自己的密码。')
    return
  }
  if (updatingAny.value) return
  resetTarget.value = user
  resetForm.new_password = ''
  resetForm.confirm_password = ''
  resetError.value = ''
  resetDialogVisible.value = true
  void nextTick(() => {
    resetFormRef.value?.clearValidate()
  })
}

function handleResetDialogClosed(): void {
  resetTarget.value = null
  resetForm.new_password = ''
  resetForm.confirm_password = ''
  resetError.value = ''
  resetFormRef.value?.clearValidate()
}

async function handleResetPasswordSubmit(): Promise<void> {
  const target = resetTarget.value
  if (!target || resetSubmitting.value) return
  if (isSelf(target)) {
    resetError.value = '请在账号设置中修改自己的密码。'
    return
  }

  resetError.value = ''
  const formElement = resetFormRef.value
  if (!formElement) return

  const valid = await formElement.validate().catch(() => false)
  if (!valid) return

  resetSubmitting.value = true
  try {
    const updated = await resetAdminUserPassword(target.id, {
      new_password: resetForm.new_password,
    })
    mergeUser(updated)
    ElMessage.success(`已重置用户“${displayNameOf(target)}”的密码。`)
    resetDialogVisible.value = false
  } catch (error) {
    if (!isUnauthorizedError(error)) {
      resetError.value = getErrorMessage(error, '重置用户密码失败，请稍后重试。')
    }
  } finally {
    resetSubmitting.value = false
  }
}

async function handleResetQuota(user: AdminUser): Promise<void> {
  if (updatingAny.value) return
  const name = displayNameOf(user)
  try {
    await ElMessageBox.confirm(
      `确定要重置用户“${name}（@${user.username}）”的今日额度吗？当前剩余 ${quotaRemainingOf(user)} / ${quotaLimitOf(user)} 次，重置后恢复为 ${quotaLimitOf(user)} 次；历史研究记录和其他日期的额度不受影响。`,
      '重置每日额度',
      {
        confirmButtonText: '确认重置',
        cancelButtonText: '取消',
        type: 'warning',
        closeOnClickModal: false,
      },
    )
  } catch {
    return
  }

  updatingKey.value = `quota:${user.id}`
  try {
    const updated = await resetAdminUserQuota(user.id)
    mergeUser(updated)
    ElMessage.success(`已重置用户“${name}”的今日额度，当前剩余 ${quotaLimitOf(user)} 次。`)
  } catch (error) {
    if (!isUnauthorizedError(error)) {
      ElMessage.error(getErrorMessage(error, '重置每日额度失败，请稍后重试。'))
    }
  } finally {
    updatingKey.value = null
  }
}

async function handleToggleEnabled(user: AdminUser): Promise<boolean> {
  if (isSelf(user)) {
    ElMessage.warning('不能停用当前登录的账号。')
    return false
  }
  if (updatingAny.value) return false

  const nextEnabled = !user.enabled
  const name = displayNameOf(user)
  const actionLabel = nextEnabled ? '启用' : '停用'

  try {
    await ElMessageBox.confirm(
      nextEnabled
        ? `确定要启用用户“${name}（@${user.username}）”吗？启用后该用户可以重新登录并使用研究功能。`
        : `确定要停用用户“${name}（@${user.username}）”吗？停用后该用户将无法登录，已有研究记录不会被删除。`,
      `${actionLabel}用户`,
      {
        confirmButtonText: `确认${actionLabel}`,
        cancelButtonText: '取消',
        type: nextEnabled ? 'info' : 'warning',
        closeOnClickModal: false,
      },
    )
  } catch {
    return false
  }

  updatingKey.value = `enabled:${user.id}`
  try {
    const updated = await updateAdminUser(user.id, { enabled: nextEnabled })
    mergeUser(updated)
    ElMessage.success(nextEnabled ? '用户已启用。' : '用户已停用。')
    return true
  } catch (error) {
    if (!isUnauthorizedError(error)) {
      ElMessage.error(
        getErrorMessage(error, nextEnabled ? '启用用户失败，请稍后重试。' : '停用用户失败，请稍后重试。'),
      )
    }
    return false
  } finally {
    updatingKey.value = null
  }
}

async function handleRoleChange(user: AdminUser, nextValue: unknown): Promise<void> {
  if (nextValue !== 'USER' && nextValue !== 'ADMIN') return
  const nextRole: UserRole = nextValue
  const id = String(user.id)
  const previousRole: UserRole =
    roleSnapshots.get(id) ?? (nextRole === 'ADMIN' ? 'USER' : 'ADMIN')
  roleSnapshots.delete(id)

  if (previousRole === nextRole) return

  if (isSelf(user)) {
    user.role = previousRole
    ElMessage.warning('不能修改当前登录账号的角色。')
    return
  }
  if (updatingAny.value) {
    user.role = previousRole
    return
  }

  const name = displayNameOf(user)
  const nextLabel = roleLabelOf(nextRole)
  try {
    await ElMessageBox.confirm(
      nextRole === 'ADMIN'
        ? `确定要把用户“${name}（@${user.username}）”调整为“管理员”吗？管理员可以访问用户管理页面并调整其他账号。`
        : `确定要把用户“${name}（@${user.username}）”调整为“普通用户”吗？该用户将失去管理员权限，无法再访问用户管理页面。`,
      '修改用户角色',
      {
        confirmButtonText: '确认修改',
        cancelButtonText: '取消',
        type: nextRole === 'ADMIN' ? 'warning' : 'info',
        closeOnClickModal: false,
      },
    )
  } catch {
    user.role = previousRole
    return
  }

  updatingKey.value = `role:${id}`
  try {
    const updated = await updateAdminUser(user.id, { role: nextRole })
    mergeUser(updated)
    ElMessage.success(`已将该用户的角色调整为“${nextLabel}”。`)
  } catch (error) {
    user.role = previousRole
    if (!isUnauthorizedError(error)) {
      ElMessage.error(getErrorMessage(error, '修改用户角色失败，请稍后重试。'))
    }
  } finally {
    updatingKey.value = null
  }
}

onMounted(() => {
  void fetchUsers({ clear: true })
})
</script>

<template>
  <div class="admin-page">
    <header class="page-heading">
      <p class="eyebrow">
        <span class="eyebrow-dot" aria-hidden="true"></span>
        <span>系统管理</span>
      </p>
      <h1>用户管理</h1>
      <p class="page-lede">
        检索用户、调整角色与启用状态、查看邮箱验证状态与今日剩余额度、重置用户密码，并可重置任意用户当天的研究额度。停用账号后该用户将无法登录，但历史研究记录会保留；管理员自己的密码请在账号设置中修改。
      </p>
    </header>

    <section class="panel admin-panel" aria-labelledby="admin-list-title">
      <header class="admin-panel-head">
        <div>
          <p class="eyebrow">用户目录</p>
          <h2 id="admin-list-title" class="panel-title">
            {{ appliedQuery ? '搜索结果' : '全部用户' }}
          </h2>
          <p class="panel-subtitle">{{ summaryText }}</p>
        </div>
        <button
          type="button"
          class="icon-button"
          aria-label="刷新用户列表"
          title="刷新用户列表"
          :disabled="loading"
          @click="refreshUsers"
        >
          <el-icon aria-hidden="true"><Refresh :class="{ spin: loading }" /></el-icon>
        </button>
      </header>

      <form class="admin-search" role="search" @submit.prevent="handleSearch">
        <label for="admin-user-search" class="visually-hidden">
          按用户名、显示名称或邮箱搜索用户
        </label>
        <el-input
          id="admin-user-search"
          v-model="queryInput"
          class="search-input"
          size="large"
          maxlength="100"
          clearable
          placeholder="搜索用户名、显示名称或邮箱"
          @clear="handleSearch"
        >
          <template #prefix>
            <el-icon aria-hidden="true"><Search /></el-icon>
          </template>
        </el-input>
        <el-button
          type="primary"
          size="large"
          native-type="submit"
          :loading="loading"
          :disabled="loading"
        >
          <el-icon v-if="!loading" aria-hidden="true"><Search /></el-icon>
          <span>搜索</span>
        </el-button>
        <el-button
          v-if="appliedQuery"
          size="large"
          :disabled="loading"
          @click="clearSearch"
        >
          清除筛选
        </el-button>
      </form>

      <!-- 首次加载骨架 -->
      <div
        v-if="loading && users.length === 0"
        class="admin-skeleton"
        aria-busy="true"
        aria-label="正在加载用户列表"
      >
        <div v-for="row in 6" :key="row" class="admin-skeleton-row" aria-hidden="true">
          <div class="skeleton sk-avatar"></div>
          <div class="sk-copy">
            <div class="skeleton sk-line w-40"></div>
            <div class="skeleton sk-line w-24"></div>
          </div>
          <div class="skeleton sk-pill"></div>
          <div class="skeleton sk-pill"></div>
          <div class="skeleton sk-pill"></div>
        </div>
      </div>

      <!-- 加载失败且无缓存数据 -->
      <EmptyState
        v-else-if="loadError && users.length === 0"
        title="用户列表加载失败"
        :description="loadError"
      >
        <template #icon><WarningFilled /></template>
        <el-button type="primary" @click="refreshUsers">
          <el-icon aria-hidden="true"><Refresh /></el-icon>
          <span>重新加载</span>
        </el-button>
      </EmptyState>

      <!-- 空结果 -->
      <EmptyState
        v-else-if="!loading && users.length === 0"
        :title="appliedQuery ? '没有找到匹配的用户' : '还没有用户'"
        :description="
          appliedQuery
            ? `没有用户匹配“${appliedQuery}”。可以尝试其他用户名、显示名称或邮箱。`
            : '当新用户注册后，他们会出现在这里。'
        "
      >
        <template #icon>
          <Search v-if="appliedQuery" />
          <UserFilled v-else />
        </template>
        <el-button v-if="appliedQuery" @click="clearSearch">
          <el-icon aria-hidden="true"><Refresh /></el-icon>
          <span>清除搜索条件</span>
        </el-button>
      </EmptyState>

      <template v-else>
        <div v-if="loadError" class="inline-error admin-inline-error" role="alert">
          <el-icon aria-hidden="true"><WarningFilled /></el-icon>
          <span>{{ loadError }}</span>
          <button type="button" class="text-button" @click="refreshUsers">
            <el-icon aria-hidden="true"><Refresh /></el-icon>
            <span>重试</span>
          </button>
        </div>

        <div
          class="admin-list"
          :aria-busy="loading ? 'true' : 'false'"
          v-loading="loading && users.length > 0"
          element-loading-text="正在刷新用户…"
        >
          <!-- 桌面表格 -->
          <div class="admin-table-wrap">
            <el-table :data="users" row-key="id" class="admin-table">
              <el-table-column label="用户" min-width="174">
                <template #default="{ row }">
                  <div class="identity-cell">
                    <span class="identity-avatar" aria-hidden="true">{{ initialOf(row) }}</span>
                    <div class="identity-copy">
                      <div class="identity-name-line">
                        <span class="identity-name" :title="displayNameOf(row)">
                          {{ displayNameOf(row) }}
                        </span>
                        <span v-if="isSelf(row)" class="self-tag">当前账号</span>
                      </div>
                      <span class="identity-username">@{{ row.username }}</span>
                    </div>
                  </div>
                </template>
              </el-table-column>

              <el-table-column label="邮箱" min-width="166">
                <template #default="{ row }">
                  <div v-if="row.email" class="email-cell">
                    <span class="email-text" :title="row.email">{{ row.email }}</span>
                    <span class="email-status" :class="`is-${emailStatusOf(row)}`">
                      {{ emailStatusLabelOf(row) }}
                    </span>
                  </div>
                  <span v-else class="muted-dash">未绑定</span>
                </template>
              </el-table-column>

              <el-table-column label="角色" width="106">
                <template #default="{ row }">
                  <div
                    class="role-cell"
                    :title="isSelf(row) ? '不能修改当前登录账号的角色' : undefined"
                  >
                    <el-select
                      v-model="row.role"
                      size="small"
                      class="role-select"
                      :disabled="isSelf(row) || updatingAny"
                      :aria-label="`修改 ${displayNameOf(row)} 的角色`"
                      @focus="rememberRole(row)"
                      @visible-change="handleRoleVisible(row, $event)"
                      @change="handleRoleChange(row, $event)"
                    >
                      <el-option
                        v-for="option in roleOptions"
                        :key="option.value"
                        :label="option.label"
                        :value="option.value"
                      />
                    </el-select>
                  </div>
                </template>
              </el-table-column>

              <el-table-column label="状态" width="112">
                <template #default="{ row }">
                  <div
                    class="enabled-cell"
                    :title="isSelf(row) ? '不能停用当前登录账号' : undefined"
                  >
                    <el-switch
                      :model-value="row.enabled"
                      :loading="isUpdatingEnabled(row)"
                      :disabled="isSelf(row) || updatingAny"
                      :before-change="() => handleToggleEnabled(row)"
                      :aria-label="`切换用户 ${displayNameOf(row)} 的启用状态`"
                    />
                    <span class="enabled-text" :class="{ 'is-off': !row.enabled }">
                      {{ row.enabled ? '已启用' : '已停用' }}
                    </span>
                  </div>
                </template>
              </el-table-column>

              <el-table-column label="今日剩余额度" width="150">
                <template #default="{ row }">
                  <div v-if="quotaOf(row)" class="quota-cell">
                    <div class="quota-cell-top">
                      <strong>{{ quotaRemainingOf(row) }}</strong>
                      <span>/ {{ quotaLimitOf(row) }} 次</span>
                    </div>
                    <div
                      class="quota-bar"
                      role="img"
                      :aria-label="quotaAriaLabel(row)"
                    >
                      <span :style="{ width: `${quotaRemainingPercentOf(row)}%` }"></span>
                    </div>
                    <el-button
                      link
                      size="small"
                      type="primary"
                      :loading="isResettingQuota(row)"
                      :disabled="updatingAny"
                      @click="handleResetQuota(row)"
                    >
                      重置额度
                    </el-button>
                  </div>
                  <span v-else class="muted-dash">—</span>
                </template>
              </el-table-column>

              <el-table-column label="注册时间" width="132">
                <template #default="{ row }">
                  <span class="created-text">{{ formatDateTime(row.created_at) }}</span>
                </template>
              </el-table-column>

              <el-table-column label="操作" width="112">
                <template #default="{ row }">
                  <el-button
                    size="small"
                    class="reset-password-button"
                    :disabled="isSelf(row) || updatingAny"
                    :title="resetActionLabel(row)"
                    :aria-label="resetActionLabel(row)"
                    @click="openResetPasswordDialog(row)"
                  >
                    重置密码
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>

          <!-- 平板 / 手机卡片视图 -->
          <ul class="admin-cards" aria-label="用户列表卡片视图">
            <li v-for="row in users" :key="String(row.id)" class="user-card">
              <div class="user-card-head">
                <div class="identity-cell">
                  <span class="identity-avatar" aria-hidden="true">{{ initialOf(row) }}</span>
                  <div class="identity-copy">
                    <div class="identity-name-line">
                      <span class="identity-name" :title="displayNameOf(row)">
                        {{ displayNameOf(row) }}
                      </span>
                      <span v-if="isSelf(row)" class="self-tag">当前账号</span>
                    </div>
                    <span class="identity-username">@{{ row.username }}</span>
                  </div>
                </div>
                <span class="role-badge" :class="{ 'is-admin': row.role === 'ADMIN' }">
                  {{ roleLabelOf(row.role) }}
                </span>
              </div>

              <dl class="user-card-facts">
                <div>
                  <dt>邮箱</dt>
                  <dd class="email-fact" :title="row.email || undefined">
                    <template v-if="row.email">
                      <span class="card-email">{{ row.email }}</span>
                      <span class="email-status" :class="`is-${emailStatusOf(row)}`">
                        {{ emailStatusLabelOf(row) }}
                      </span>
                    </template>
                    <span v-else class="muted-dash">未绑定</span>
                  </dd>
                </div>
                <div>
                  <dt>今日剩余额度</dt>
                  <dd>
                    <template v-if="quotaOf(row)">
                      {{ quotaRemainingOf(row) }} / {{ quotaLimitOf(row) }} 次
                    </template>
                    <template v-else>—</template>
                  </dd>
                </div>
                <div>
                  <dt>注册时间</dt>
                  <dd>{{ formatDateTime(row.created_at) }}</dd>
                </div>
              </dl>

              <div class="user-card-controls">
                <div class="card-control">
                  <span class="control-label">启用状态</span>
                  <div
                    class="enabled-cell"
                    :title="isSelf(row) ? '不能停用当前登录账号' : undefined"
                  >
                    <el-switch
                      :model-value="row.enabled"
                      :loading="isUpdatingEnabled(row)"
                      :disabled="isSelf(row) || updatingAny"
                      :before-change="() => handleToggleEnabled(row)"
                      :aria-label="`切换用户 ${displayNameOf(row)} 的启用状态`"
                    />
                    <span class="enabled-text" :class="{ 'is-off': !row.enabled }">
                      {{ row.enabled ? '已启用' : '已停用' }}
                    </span>
                  </div>
                </div>

                <div class="card-control">
                  <span class="control-label">角色</span>
                  <div
                    class="role-cell"
                    :title="isSelf(row) ? '不能修改当前登录账号的角色' : undefined"
                  >
                    <el-select
                      v-model="row.role"
                      size="small"
                      class="role-select"
                      :disabled="isSelf(row) || updatingAny"
                      :aria-label="`修改 ${displayNameOf(row)} 的角色`"
                      @focus="rememberRole(row)"
                      @visible-change="handleRoleVisible(row, $event)"
                      @change="handleRoleChange(row, $event)"
                    >
                      <el-option
                        v-for="option in roleOptions"
                        :key="option.value"
                        :label="option.label"
                        :value="option.value"
                      />
                    </el-select>
                  </div>
                </div>

                <div class="card-control">
                  <span class="control-label">额度操作</span>
                  <el-button
                    size="small"
                    :loading="isResettingQuota(row)"
                    :disabled="updatingAny"
                    @click="handleResetQuota(row)"
                  >
                    重置今日额度
                  </el-button>
                </div>

                <div class="card-control">
                  <span class="control-label">账号操作</span>
                  <el-button
                    size="small"
                    class="reset-password-button"
                    :disabled="isSelf(row) || updatingAny"
                    :title="resetActionLabel(row)"
                    :aria-label="resetActionLabel(row)"
                    @click="openResetPasswordDialog(row)"
                  >
                    重置密码
                  </el-button>
                </div>
              </div>
            </li>
          </ul>
        </div>

        <footer v-if="users.length > 0" class="admin-footer">
          <p class="admin-page-info">第 {{ page + 1 }} / {{ pageCount }} 页 · 每页 {{ PAGE_SIZE }} 位</p>
          <el-pagination
            v-if="total > PAGE_SIZE"
            background
            layout="prev, pager, next"
            :total="total"
            :page-size="PAGE_SIZE"
            :current-page="page + 1"
            :pager-count="5"
            :disabled="loading"
            @current-change="handlePageChange"
          />
        </footer>
      </template>
    </section>

    <el-dialog
      v-model="resetDialogVisible"
      title="重置用户密码"
      width="460px"
      align-center
      :close-on-click-modal="false"
      :close-on-press-escape="!resetSubmitting"
      :show-close="!resetSubmitting"
      @closed="handleResetDialogClosed"
    >
      <div v-if="resetTarget" class="reset-target">
        <p class="reset-target-label">目标用户</p>
        <p class="reset-target-name">
          {{ displayNameOf(resetTarget) }}
          <span class="reset-target-username">@{{ resetTarget.username }}</span>
        </p>
        <p class="reset-target-note">
          重置后，该用户现有登录会话将失效，需要使用新密码重新登录。请通过安全渠道将新密码告知用户。
        </p>
      </div>

      <el-alert
        v-if="resetError"
        class="reset-password-error"
        :title="resetError"
        type="error"
        :closable="false"
        show-icon
        role="alert"
      />

      <el-form
        ref="resetFormRef"
        class="reset-password-form"
        :model="resetForm"
        :rules="resetPasswordRules"
        label-position="top"
        hide-required-asterisk
        novalidate
        :aria-busy="resetSubmitting ? 'true' : 'false'"
        @submit.prevent="handleResetPasswordSubmit"
      >
        <el-form-item label="新密码" prop="new_password">
          <el-input
            id="admin-reset-new-password"
            v-model="resetForm.new_password"
            name="admin-new-password"
            type="password"
            autocomplete="new-password"
            maxlength="72"
            placeholder="8–72 位"
            size="large"
            show-password
            :disabled="resetSubmitting"
          />
        </el-form-item>

        <el-form-item label="确认新密码" prop="confirm_password">
          <el-input
            id="admin-reset-confirm-password"
            v-model="resetForm.confirm_password"
            name="admin-confirm-password"
            type="password"
            autocomplete="new-password"
            maxlength="72"
            placeholder="请再次输入新密码"
            size="large"
            show-password
            :disabled="resetSubmitting"
          />
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button :disabled="resetSubmitting" @click="resetDialogVisible = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="resetSubmitting"
          :disabled="resetSubmitting"
          @click="handleResetPasswordSubmit"
        >
          <span>{{ resetSubmitting ? '正在重置…' : '确认重置' }}</span>
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.admin-panel {
  padding: 24px 24px 20px;
}

.admin-panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 18px;
}

.admin-panel-head .panel-title {
  margin-top: 4px;
}

.admin-search {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
}

.search-input {
  flex: 1 1 280px;
  max-width: 440px;
}

.admin-search :deep(.el-button + .el-button) {
  margin-left: 0;
}

.admin-search :deep(.el-input__prefix) {
  color: var(--muted-soft);
}

.admin-skeleton {
  display: flex;
  flex-direction: column;
  gap: 0;
  border: 1px solid var(--line-soft);
  border-radius: 14px;
  overflow: hidden;
}

.admin-skeleton-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 15px 16px;
  border-bottom: 1px solid var(--line-soft);
  background: #fffefb;
}

.admin-skeleton-row:last-child {
  border-bottom: 0;
}

.sk-avatar {
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  border-radius: 11px;
}

.sk-copy {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}

.sk-line {
  height: 11px;
}

.sk-line.w-40 {
  width: 34%;
  height: 14px;
}

.sk-line.w-24 {
  width: 22%;
}

.sk-pill {
  width: 78px;
  height: 24px;
  flex: 0 0 auto;
  border-radius: 999px;
}

.admin-inline-error {
  align-items: center;
  margin-bottom: 12px;
}

.admin-inline-error .text-button {
  flex: 0 0 auto;
  margin-left: auto;
}

.admin-list {
  position: relative;
  min-height: 120px;
}

.admin-list :deep(.el-loading-mask) {
  border-radius: 14px;
}

/* ---------- 表格 ---------- */

.admin-table-wrap {
  overflow: hidden;
  border: 1px solid var(--line-soft);
  border-radius: 14px;
  background: #fffefb;
}

.admin-table {
  width: 100%;
  --el-table-bg-color: transparent;
  --el-table-tr-bg-color: transparent;
  --el-table-header-bg-color: #f8f4eb;
  --el-table-header-text-color: var(--muted);
  --el-table-text-color: var(--ink-soft);
  --el-table-border-color: var(--line-soft);
  --el-table-row-hover-bg-color: #fbf8f1;
  font-size: 13px;
}

.admin-table :deep(.el-table th.el-table__cell) {
  padding: 10px 0;
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.admin-table :deep(.el-table td.el-table__cell) {
  padding: 13px 0;
  vertical-align: middle;
}

.admin-table :deep(.el-table .cell) {
  padding: 0 12px;
  line-height: 1.55;
}

.admin-table :deep(.el-table__inner-wrapper::before) {
  display: none;
}

.admin-table :deep(.el-table tr:last-child td.el-table__cell) {
  border-bottom: 0;
}

.identity-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.identity-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  border-radius: 11px;
  background: linear-gradient(145deg, #e8f2ee, #d4e7e1);
  color: var(--teal-800);
  font-family: var(--font-serif);
  font-size: 15px;
  font-weight: 700;
}

.identity-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.4;
}

.identity-name-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 6px;
  min-width: 0;
}

.identity-name {
  max-width: 100%;
  overflow: hidden;
  color: var(--ink);
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.self-tag {
  flex: 0 0 auto;
  padding: 1px 6px;
  border: 1px solid #c8e4de;
  border-radius: 999px;
  background: var(--teal-50);
  color: var(--teal-700);
  font-size: 10px;
  font-weight: 600;
  line-height: 1.6;
}

.identity-username {
  margin-top: 2px;
  overflow: hidden;
  color: var(--muted-soft);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.email-cell {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 7px;
  min-width: 0;
}

.email-text {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: var(--ink-soft);
  font-size: 12.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.email-status {
  display: inline-flex;
  align-items: center;
  flex: 0 0 auto;
  padding: 1px 7px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 10px;
  font-weight: 700;
  line-height: 1.6;
  white-space: nowrap;
}

.email-status.is-verified {
  border-color: #cfe6da;
  background: var(--success-50);
  color: var(--success-600);
}

.email-status.is-pending {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.email-fact {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 3px 6px;
}

.reset-target {
  margin-bottom: 14px;
  padding: 11px 12px;
  border: 1px solid var(--line-soft);
  border-radius: 12px;
  background: var(--surface-soft);
}

.reset-target-label {
  color: var(--muted-soft);
  font-size: 11px;
  line-height: 1.4;
}

.reset-target-name {
  margin-top: 2px;
  color: var(--ink);
  font-size: 13px;
  font-weight: 700;
  line-height: 1.5;
}

.reset-target-username {
  color: var(--muted);
  font-size: 12px;
  font-weight: 500;
}

.reset-target-note {
  margin-top: 4px;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.65;
}

.reset-password-error {
  margin-bottom: 14px;
}

.reset-password-form :deep(.el-form-item) {
  margin-bottom: 14px;
}

.reset-password-form :deep(.el-form-item__label) {
  font-size: 12.5px;
}

.reset-password-form :deep(.el-input__wrapper) {
  min-height: 42px;
}

.muted-dash {
  color: var(--muted-soft);
}

.role-cell {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
}

.role-select {
  width: 100px;
}

.role-select :deep(.el-select__wrapper) {
  min-height: 30px;
  padding: 2px 8px;
  font-size: 12px;
}

.enabled-cell {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 7px;
}

.enabled-text {
  color: var(--teal-700);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}

.enabled-text.is-off {
  color: var(--muted-soft);
}

.quota-cell {
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-width: 120px;
}

.quota-cell-top {
  display: flex;
  align-items: baseline;
  gap: 4px;
  line-height: 1.2;
}

.quota-cell-top strong {
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 16px;
  font-weight: 700;
}

.quota-cell-top span {
  color: var(--muted);
  font-size: 10.5px;
  white-space: nowrap;
}

.quota-bar {
  height: 4px;
  overflow: hidden;
  border-radius: 999px;
  background: #eee7dc;
}

.quota-bar > span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--teal-500), var(--teal-300));
}

.created-text {
  color: var(--muted);
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

/* ---------- 卡片视图 ---------- */

.admin-cards {
  display: none;
  flex-direction: column;
  gap: 11px;
}

.user-card {
  padding: 16px;
  border: 1px solid var(--line-soft);
  border-radius: 16px;
  background: #fffefb;
}

.user-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px dashed var(--line);
}

.role-badge {
  flex: 0 0 auto;
  padding: 2px 9px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: #f5f0e7;
  color: var(--muted);
  font-size: 11px;
  font-weight: 600;
  line-height: 1.6;
  white-space: nowrap;
}

.role-badge.is-admin {
  border-color: #ead4b5;
  background: var(--gold-50);
  color: var(--gold-600);
}

.user-card-facts {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 12px 0 0;
}

.user-card-facts > div {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.user-card-facts dt {
  flex: 0 0 auto;
  color: var(--muted-soft);
  font-size: 11.5px;
  line-height: 1.6;
}

.user-card-facts dd {
  margin: 0;
  min-width: 0;
  color: var(--ink-soft);
  font-size: 12px;
  line-height: 1.6;
  text-align: right;
  overflow-wrap: anywhere;
}

.user-card-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 22px;
  margin-top: 14px;
  padding-top: 13px;
  border-top: 1px dashed var(--line);
}

.card-control {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-height: 32px;
}

.control-label {
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}

/* ---------- 分页 ---------- */

.admin-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
}

.admin-page-info {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

@media (max-width: 1120px) {
  .admin-table-wrap {
    display: none;
  }

  .admin-cards {
    display: flex;
  }
}

@media (max-width: 760px) {
  .admin-panel {
    padding: 20px 16px 16px;
  }

  .search-input {
    flex-basis: 100%;
    max-width: none;
  }

  .admin-search :deep(.el-button) {
    flex: 1 1 100px;
  }

  .sk-pill {
    width: 56px;
  }

  .admin-footer {
    align-items: flex-start;
    flex-direction: column;
  }
}

@media (max-width: 420px) {
  .user-card {
    padding: 14px;
  }

  .admin-skeleton-row .sk-pill {
    display: none;
  }

  .user-card-controls {
    flex-direction: column;
    gap: 10px;
  }

  .card-control {
    justify-content: space-between;
  }
}
</style>
