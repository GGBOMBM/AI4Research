<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { changePassword, resendVerificationEmail, updateProfile } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import { formatDate } from '@/utils/datetime'
import { getErrorMessage, isUnauthorizedError } from '@/utils/errors'
import {
  optionalEmailRule,
  passwordRule,
  sameAsRule,
  textRule,
} from '@/utils/validators'

const auth = useAuthStore()

const profileFormRef = ref<FormInstance>()
const passwordFormRef = ref<FormInstance>()
const savingProfile = ref(false)
const savingPassword = ref(false)
const resendingVerification = ref(false)
const profileError = ref('')
const passwordError = ref('')

const profileForm = reactive({
  display_name: '',
  email: '',
})

const passwordForm = reactive({
  current_password: '',
  new_password: '',
  confirm_password: '',
})

const savingAny = computed(() => savingProfile.value || savingPassword.value)

const displayName = computed(() => auth.displayName)
const username = computed(() => auth.user?.username ?? '')
const savedEmail = computed(() => auth.user?.email?.trim() ?? '')
const emailVerificationStatus = computed<'none' | 'pending' | 'verified'>(() => {
  if (!savedEmail.value) return 'none'
  return auth.user?.email_verified === true ? 'verified' : 'pending'
})
const emailStatusLabel = computed(() => {
  if (emailVerificationStatus.value === 'verified') return '已验证'
  if (emailVerificationStatus.value === 'pending') return '待验证'
  return '未绑定'
})
const emailStatusNote = computed(() => {
  if (emailVerificationStatus.value === 'none') {
    return '未绑定邮箱，绑定后可用于账号验证与找回密码。'
  }
  if (emailVerificationStatus.value === 'verified') {
    return `当前邮箱 ${savedEmail.value} 已完成验证。`
  }
  return `当前邮箱 ${savedEmail.value} 尚未验证，请查收验证邮件并完成验证；如果未收到，可以重新发送。`
})
const canResendVerification = computed(
  () => Boolean(savedEmail.value) && emailVerificationStatus.value !== 'verified',
)
const roleLabel = computed(() => (auth.isAdmin ? '管理员' : '普通用户'))
const joinedText = computed(() => formatDate(auth.user?.created_at, '—'))
const avatarInitial = computed(() => {
  const source = (auth.user?.display_name?.trim() || auth.user?.username || '研').trim()
  return Array.from(source)[0]?.toUpperCase() ?? '研'
})

const profileRules: FormRules = {
  display_name: [
    {
      validator: textRule({
        requiredMessage: '请输入显示名称',
        optional: true,
        max: 100,
        lengthMessage: '显示名称不能超过 100 个字符',
      }),
      trigger: ['blur', 'change'],
    },
  ],
  email: [
    {
      validator: optionalEmailRule(),
      trigger: ['blur', 'change'],
    },
  ],
}

const passwordRules: FormRules = {
  current_password: [
    {
      validator: passwordRule({ requiredMessage: '请输入当前密码' }),
      trigger: ['blur', 'change'],
    },
  ],
  new_password: [
    {
      validator: passwordRule({
        requiredMessage: '请输入新密码',
        min: 8,
        max: 72,
        lengthMessage: '新密码长度需为 8–72 位',
      }),
      trigger: ['blur', 'change'],
    },
  ],
  confirm_password: [
    {
      validator: sameAsRule(() => passwordForm.new_password, {
        requiredMessage: '请再次输入新密码',
        mismatchMessage: '两次输入的新密码不一致',
      }),
      trigger: ['blur', 'change'],
    },
  ],
}

function syncProfileForm(): void {
  profileForm.display_name = auth.user?.display_name ?? ''
  profileForm.email = auth.user?.email ?? ''
}

syncProfileForm()

watch(
  () => [profileForm.display_name, profileForm.email],
  () => {
    if (profileError.value) profileError.value = ''
  },
)

watch(
  () => [passwordForm.current_password, passwordForm.new_password, passwordForm.confirm_password],
  () => {
    if (passwordError.value) passwordError.value = ''
  },
)

// 新密码变化后，如果确认框已经填写，及时刷新一致性校验。
watch(
  () => passwordForm.new_password,
  () => {
    if (passwordForm.confirm_password) {
      void passwordFormRef.value?.validateField('confirm_password').catch(() => undefined)
    }
  },
)

async function handleProfileSave(): Promise<void> {
  if (savingAny.value) return
  profileError.value = ''
  const form = profileFormRef.value
  if (!form) return

  const valid = await form.validate().catch(() => false)
  if (!valid) return

  // 使用空字符串而不是 null：后端把 blank 解释为“显示名称回退用户名 / 清空邮箱”。
  const payload = {
    display_name: profileForm.display_name.trim(),
    email: profileForm.email.trim(),
  }

  savingProfile.value = true
  try {
    const response = await updateProfile(payload)
    auth.applyMe(response)
    // 用服务端返回的规范化结果回填，例如显示名称为空时会被替换为用户名。
    profileForm.display_name = response.user.display_name ?? ''
    profileForm.email = response.user.email ?? ''
    await nextTick()
    profileFormRef.value?.clearValidate()
    ElMessage.success('账号资料已更新。')
  } catch (error) {
    if (!isUnauthorizedError(error)) {
      profileError.value = getErrorMessage(error, '保存账号资料失败，请稍后重试。')
    }
  } finally {
    savingProfile.value = false
  }
}

async function handlePasswordChange(): Promise<void> {
  if (savingAny.value) return
  passwordError.value = ''
  const form = passwordFormRef.value
  if (!form) return

  const valid = await form.validate().catch(() => false)
  if (!valid) return

  savingPassword.value = true
  try {
    const response = await changePassword({
      current_password: passwordForm.current_password,
      new_password: passwordForm.new_password,
    })

    // 旧 token 已被后端吊销；同步写入新 token、user、quota，保持当前会话有效。
    auth.applyAuth(response)
    passwordForm.current_password = ''
    passwordForm.new_password = ''
    passwordForm.confirm_password = ''
    await nextTick()
    passwordFormRef.value?.clearValidate()
    ElMessage.success('密码已更新，当前浏览器已切换到新的登录凭证。')
  } catch (error) {
    if (!isUnauthorizedError(error)) {
      passwordError.value = getErrorMessage(error, '修改密码失败，请稍后重试。')
    }
  } finally {
    savingPassword.value = false
  }
}

async function handleResendVerification(): Promise<void> {
  const email = savedEmail.value
  if (
    !email ||
    emailVerificationStatus.value === 'verified' ||
    resendingVerification.value
  ) {
    return
  }
  resendingVerification.value = true
  try {
    const response = await resendVerificationEmail({ email })
    ElMessage.success(response.message || '验证邮件已重新发送，请查收邮箱。')
  } catch (error) {
    if (!isUnauthorizedError(error)) {
      ElMessage.error(getErrorMessage(error, '重发验证邮件失败，请稍后重试。'))
    }
  } finally {
    resendingVerification.value = false
  }
}
</script>

<template>
  <div class="account-page">
    <header class="page-heading">
      <p class="eyebrow">
        <span class="eyebrow-dot" aria-hidden="true"></span>
        <span>账户</span>
      </p>
      <h1>账号设置</h1>
      <p class="page-lede">
        管理你的显示名称、邮箱与登录密码，查看邮箱验证状态并重发验证邮件。修改成功后会立即同步到研究工作台；密码更新时当前浏览器会自动保持登录。
      </p>
    </header>

    <div class="account-grid">
      <div class="account-main">
        <section class="panel account-card" aria-labelledby="profile-card-title">
          <header class="card-head">
            <p class="eyebrow">基本资料</p>
            <h2 id="profile-card-title" class="panel-title">显示名称与邮箱</h2>
            <p class="panel-subtitle">
              显示名称留空时会使用用户名；邮箱留空保存会清除当前邮箱。修改邮箱后需要重新验证，可在下方重发验证邮件。
            </p>
          </header>

          <el-form
            ref="profileFormRef"
            class="account-form"
            :model="profileForm"
            :rules="profileRules"
            label-position="top"
            hide-required-asterisk
            novalidate
            :aria-busy="savingProfile ? 'true' : 'false'"
            @submit.prevent="handleProfileSave"
          >
            <el-form-item label="显示名称（选填）" prop="display_name">
              <el-input
                id="profile-display-name"
                v-model="profileForm.display_name"
                name="name"
                autocomplete="name"
                maxlength="100"
                placeholder="留空则使用用户名"
                size="large"
                :disabled="savingProfile"
              />
            </el-form-item>

            <el-form-item label="邮箱（选填）" prop="email">
              <el-input
                id="profile-email"
                v-model="profileForm.email"
                name="email"
                type="email"
                autocomplete="email"
                autocapitalize="none"
                :spellcheck="false"
                maxlength="255"
                placeholder="name@example.com"
                size="large"
                :disabled="savingProfile"
              />
            </el-form-item>

            <div
              class="email-verification"
              :class="`is-${emailVerificationStatus}`"
              aria-live="polite"
            >
              <div class="email-verification-copy">
                <div class="email-verification-head">
                  <span class="email-verification-label">当前邮箱验证状态</span>
                  <span class="email-verification-status">{{ emailStatusLabel }}</span>
                </div>
                <p class="email-verification-note">{{ emailStatusNote }}</p>
              </div>
              <el-button
                v-if="canResendVerification"
                size="small"
                :loading="resendingVerification"
                :disabled="resendingVerification || savingProfile"
                @click="handleResendVerification"
              >
                <span>{{ resendingVerification ? '正在发送…' : '重发验证邮件' }}</span>
              </el-button>
            </div>

            <el-alert
              v-if="profileError"
              class="account-alert"
              :title="profileError"
              type="error"
              :closable="false"
              show-icon
              role="alert"
            />

            <div class="card-actions">
              <el-button
                type="primary"
                size="large"
                native-type="submit"
                :loading="savingProfile"
                :disabled="savingAny"
              >
                <span>{{ savingProfile ? '正在保存…' : '保存资料' }}</span>
              </el-button>
              <span class="action-note">最多 100 个字符；邮箱需为有效地址且不超过 255 个字符</span>
            </div>
          </el-form>
        </section>

        <section class="panel account-card" aria-labelledby="password-card-title">
          <header class="card-head">
            <p class="eyebrow">登录安全</p>
            <h2 id="password-card-title" class="panel-title">修改密码</h2>
            <p class="panel-subtitle">
              新密码需为 8–72 位。修改成功后，旧登录凭证会立即失效；当前浏览器会自动切换到新的登录凭证，无需重新登录。
            </p>
          </header>

          <el-form
            ref="passwordFormRef"
            class="account-form"
            :model="passwordForm"
            :rules="passwordRules"
            label-position="top"
            hide-required-asterisk
            novalidate
            :aria-busy="savingPassword ? 'true' : 'false'"
            @submit.prevent="handlePasswordChange"
          >
            <el-form-item label="当前密码" prop="current_password">
              <el-input
                id="current-password"
                v-model="passwordForm.current_password"
                name="current-password"
                type="password"
                autocomplete="current-password"
                maxlength="72"
                placeholder="请输入当前密码"
                size="large"
                show-password
                :disabled="savingPassword"
              />
            </el-form-item>

            <div class="password-grid">
              <el-form-item label="新密码" prop="new_password">
                <el-input
                  id="new-password"
                  v-model="passwordForm.new_password"
                  name="new-password"
                  type="password"
                  autocomplete="new-password"
                  maxlength="72"
                  placeholder="8–72 位"
                  size="large"
                  show-password
                  :disabled="savingPassword"
                />
              </el-form-item>

              <el-form-item label="确认新密码" prop="confirm_password">
                <el-input
                  id="confirm-new-password"
                  v-model="passwordForm.confirm_password"
                  name="confirm-password"
                  type="password"
                  autocomplete="new-password"
                  maxlength="72"
                  placeholder="请再次输入新密码"
                  size="large"
                  show-password
                  :disabled="savingPassword"
                />
              </el-form-item>
            </div>

            <el-alert
              v-if="passwordError"
              class="account-alert"
              :title="passwordError"
              type="error"
              :closable="false"
              show-icon
              role="alert"
            />

            <div class="card-actions">
              <el-button
                type="primary"
                size="large"
                native-type="submit"
                :loading="savingPassword"
                :disabled="savingAny"
              >
                <span>{{ savingPassword ? '正在更新…' : '更新密码' }}</span>
              </el-button>
              <span class="action-note">更新后当前会话自动保持登录</span>
            </div>
          </el-form>
        </section>
      </div>

      <aside class="account-aside" aria-label="账号信息与安全提示">
        <section class="identity-card" aria-labelledby="identity-name">
          <div class="identity-glow" aria-hidden="true"></div>
          <div class="identity-top">
            <span class="identity-avatar" aria-hidden="true">{{ avatarInitial }}</span>
            <div class="identity-copy">
              <p class="identity-kicker">AI4Research 账户</p>
              <h2 id="identity-name" class="identity-name">{{ displayName }}</h2>
            </div>
          </div>

          <dl class="identity-rows">
            <div class="identity-row">
              <dt>用户名</dt>
              <dd>{{ username }}</dd>
            </div>
            <div class="identity-row">
              <dt>角色</dt>
              <dd>
                <span class="identity-role" :class="{ 'is-admin': auth.isAdmin }">
                  {{ roleLabel }}
                </span>
              </dd>
            </div>
            <div class="identity-row">
              <dt>加入日期</dt>
              <dd>{{ joinedText }}</dd>
            </div>
          </dl>
        </section>

        <section class="panel security-card" aria-labelledby="security-card-title">
          <p class="eyebrow">登录与安全</p>
          <h2 id="security-card-title" class="security-title">账号安全提示</h2>
          <ul class="security-list">
            <li>
              <span class="security-index" aria-hidden="true">01</span>
              <span>修改密码后旧登录凭证立即失效，其他设备需要重新登录；当前浏览器会自动更新凭证。</span>
            </li>
            <li>
              <span class="security-index" aria-hidden="true">02</span>
              <span>显示名称留空会回退为用户名；邮箱留空保存即可清除。</span>
            </li>
            <li>
              <span class="security-index" aria-hidden="true">03</span>
              <span>密码只用于登录校验，不会写入浏览器存储，也不会在账号信息中展示。</span>
            </li>
          </ul>
        </section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.account-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(286px, 0.75fr);
  gap: 24px;
  align-items: start;
}

.account-main {
  display: flex;
  flex-direction: column;
  gap: 22px;
  min-width: 0;
}

.account-card {
  min-width: 0;
  padding: 24px 26px 22px;
}

.card-head {
  margin-bottom: 18px;
  padding-bottom: 15px;
  border-bottom: 1px solid var(--line-soft);
}

.card-head .panel-title {
  margin-top: 4px;
}

.account-form :deep(.el-form-item__label) {
  font-size: 12.5px;
}

.account-form :deep(.el-input__wrapper) {
  min-height: 44px;
}

.account-alert {
  margin-bottom: 16px;
}

.email-verification {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  margin: -4px 0 18px;
  padding: 12px 14px;
  border: 1px solid var(--line-soft);
  border-radius: 14px;
  background: var(--surface-soft);
}

.email-verification.is-verified {
  border-color: #d3e9e0;
  background: var(--success-50);
}

.email-verification.is-pending {
  border-color: #eeddc3;
  background: var(--warning-50);
}

.email-verification-copy {
  flex: 1;
  min-width: 190px;
}

.email-verification-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 8px;
}

.email-verification-label {
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.5;
}

.email-verification-status {
  padding: 1px 8px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface);
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 700;
  line-height: 1.6;
  white-space: nowrap;
}

.email-verification.is-verified .email-verification-status {
  border-color: #cfe6da;
  color: var(--success-600);
}

.email-verification.is-pending .email-verification-status {
  border-color: #eeddc3;
  color: var(--warning-600);
}

.email-verification-note {
  margin-top: 4px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.email-verification :deep(.el-button) {
  flex: 0 0 auto;
  margin-left: 0;
}

.card-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  margin-top: 4px;
}

.card-actions :deep(.el-button) {
  min-width: 142px;
}

.action-note {
  color: var(--muted-soft);
  font-size: 11.5px;
  line-height: 1.65;
}

.password-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.account-aside {
  position: sticky;
  top: 24px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.identity-card {
  position: relative;
  padding: 22px 22px 20px;
  overflow: hidden;
  border-radius: var(--radius-lg);
  background:
    radial-gradient(130% 100% at 100% 0%, rgba(66, 169, 157, 0.22), transparent 48%),
    linear-gradient(155deg, #123f3d 0%, #0c2c2e 58%, #081f22 100%);
  color: #f7f2e7;
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.07),
    0 28px 52px -36px rgba(8, 42, 41, 0.85);
}

.identity-glow {
  position: absolute;
  top: -90px;
  right: -64px;
  width: 206px;
  height: 206px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 50%;
  box-shadow:
    0 0 0 28px rgba(255, 255, 255, 0.026),
    0 0 0 58px rgba(255, 255, 255, 0.018);
  pointer-events: none;
}

.identity-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 14px;
}

.identity-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 56px;
  height: 56px;
  flex: 0 0 auto;
  border-radius: 18px;
  background: linear-gradient(145deg, #c08a49, #966233);
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.16),
    0 16px 26px -18px rgba(0, 0, 0, 0.5);
  color: #fffaf0;
  font-family: var(--font-serif);
  font-size: 25px;
  font-weight: 700;
}

.identity-copy {
  min-width: 0;
}

.identity-kicker {
  margin: 0;
  color: rgba(247, 242, 231, 0.5);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.15em;
  line-height: 1.5;
}

.identity-name {
  margin-top: 4px;
  overflow-wrap: anywhere;
  color: #fdf8ed;
  font-family: var(--font-serif);
  font-size: 22px;
  font-weight: 700;
  line-height: 1.35;
}

.identity-rows {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 11px;
  margin: 20px 0 0;
  padding-top: 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.1);
}

.identity-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.identity-row dt {
  flex: 0 0 auto;
  color: rgba(247, 242, 231, 0.46);
  font-size: 11.5px;
  line-height: 1.65;
}

.identity-row dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
  color: rgba(247, 242, 231, 0.86);
  font-size: 12.5px;
  line-height: 1.65;
  text-align: right;
}

.identity-role {
  display: inline-flex;
  align-items: center;
  padding: 1px 9px;
  border: 1px solid rgba(255, 255, 255, 0.15);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.07);
  color: rgba(247, 242, 231, 0.86);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.7;
  white-space: nowrap;
}

.identity-role.is-admin {
  border-color: rgba(227, 191, 141, 0.4);
  background: rgba(192, 138, 73, 0.18);
  color: #f1d3a8;
}

.security-card {
  padding: 20px 20px 14px;
}

.security-title {
  margin-top: 4px;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 18px;
  line-height: 1.4;
}

.security-list {
  margin-top: 10px;
}

.security-list li {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 0;
  border-top: 1px dashed var(--line-soft);
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}

.security-list li:first-child {
  border-top: 0;
  padding-top: 8px;
}

.security-list li:last-child {
  padding-bottom: 4px;
}

.security-index {
  flex: 0 0 auto;
  padding-top: 1px;
  color: var(--gold-600);
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.04em;
  line-height: 1.7;
}

@media (max-width: 1120px) {
  .account-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .account-aside {
    position: static;
    order: -1;
    display: grid;
    grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
    align-items: start;
  }
}

@media (max-width: 760px) {
  .account-aside {
    grid-template-columns: minmax(0, 1fr);
  }

  .account-card {
    padding: 20px 17px 18px;
  }

  .password-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 560px) {
  .card-actions :deep(.el-button) {
    width: 100%;
  }

  .identity-card {
    padding: 20px 18px 18px;
  }

  .identity-name {
    font-size: 20px;
  }

  .security-card {
    padding: 18px 17px 12px;
  }
}
</style>
