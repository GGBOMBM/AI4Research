<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import {
  ArrowRight,
  CircleCloseFilled,
  InfoFilled,
  Lock,
} from '@element-plus/icons-vue'
import BrandLogo from '@/components/BrandLogo.vue'
import { resendVerificationEmail } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import { getErrorMessage, getErrorPayload, isUnauthorizedError } from '@/utils/errors'
import { resolveSafeRedirect } from '@/utils/redirect'
import { RESEARCH_STAGES } from '@/utils/stages'
import {
  isValidEmail,
  optionalEmailRule,
  passwordRule,
  sameAsRule,
  textRule,
} from '@/utils/validators'

type AuthMode = 'login' | 'register'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const mode = ref<AuthMode>('login')
const loginFormRef = ref<FormInstance>()
const registerFormRef = ref<FormInstance>()
const loginTabRef = ref<HTMLButtonElement>()
const registerTabRef = ref<HTMLButtonElement>()
const submitting = ref(false)
const formError = ref('')
const verificationResendAvailable = ref(false)
const resendingVerification = ref(false)
const registerPendingEmail = ref('')

const loginForm = reactive({
  username: '',
  password: '',
})

const registerForm = reactive({
  username: '',
  display_name: '',
  email: '',
  password: '',
  confirm_password: '',
})

const loginRules: FormRules = {
  username: [
    {
      validator: textRule({
        requiredMessage: '请输入用户名',
        max: 64,
        lengthMessage: '用户名不能超过 64 个字符',
        rejectWhitespace: true,
        whitespaceMessage: '用户名不能包含空格',
      }),
      trigger: ['blur', 'change'],
    },
  ],
  password: [
    {
      validator: passwordRule({ requiredMessage: '请输入密码' }),
      trigger: ['blur', 'change'],
    },
  ],
}

const registerRules: FormRules = {
  username: [
    {
      validator: textRule({
        requiredMessage: '请输入用户名',
        min: 3,
        max: 32,
        lengthMessage: '用户名长度需为 3–32 个字符',
        rejectWhitespace: true,
        whitespaceMessage: '用户名不能包含空格',
        pattern: /^[A-Za-z0-9][A-Za-z0-9_.-]{2,31}$/,
        patternMessage: '用户名需以字母或数字开头，只能包含字母、数字、点、下划线和短横线',
      }),
      trigger: ['blur', 'change'],
    },
  ],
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
  password: [
    {
      validator: passwordRule({
        requiredMessage: '请设置密码',
        min: 8,
        max: 72,
        lengthMessage: '密码长度需为 8–72 位',
      }),
      trigger: ['blur', 'change'],
    },
  ],
  confirm_password: [
    {
      validator: sameAsRule(() => registerForm.password, {
        requiredMessage: '请再次输入密码',
        mismatchMessage: '两次输入的密码不一致',
      }),
      trigger: ['blur', 'change'],
    },
  ],
}

// 修改密码后，如果确认密码已经填写，及时刷新一致性校验。
watch(
  () => registerForm.password,
  () => {
    if (mode.value === 'register' && registerForm.confirm_password) {
      void registerFormRef.value?.validateField('confirm_password').catch(() => undefined)
    }
  },
)

const pageNotice = computed(() => {
  if (route.query.reason === 'expired') return '登录状态已失效，请重新登录。'
  if (mode.value === 'login' && route.query.reset === 'success') {
    return '密码已重置，请使用新密码登录。'
  }
  if (mode.value === 'login' && route.query.registered === 'pending') {
    return registerPendingEmail.value
      ? `注册成功。验证邮件已发送至 ${registerPendingEmail.value}，请查收并完成验证后登录。`
      : '注册成功。验证邮件已发送，请查收并完成验证后登录。'
  }
  return auth.restoreError || ''
})

const submitLabel = computed(() => {
  if (submitting.value) return mode.value === 'login' ? '正在登录…' : '正在创建账号…'
  return mode.value === 'login' ? '登录并进入工作台' : '注册并开始使用'
})

function switchMode(next: AuthMode, moveFocus = false): void {
  if (submitting.value) return
  if (mode.value === next && !moveFocus) return
  mode.value = next
  formError.value = ''
  verificationResendAvailable.value = false
  void nextTick(() => {
    loginFormRef.value?.clearValidate()
    registerFormRef.value?.clearValidate()
    if (moveFocus) {
      const target = next === 'login' ? loginTabRef.value : registerTabRef.value
      target?.focus()
    }
  })
}

function handleTabKeydown(event: KeyboardEvent, current: AuthMode): void {
  if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
  event.preventDefault()
  switchMode(current === 'login' ? 'register' : 'login', true)
}

async function handleLogin(): Promise<void> {
  if (submitting.value) return
  formError.value = ''
  verificationResendAvailable.value = false
  const form = loginFormRef.value
  if (!form) return

  const valid = await form.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    const response = await auth.signIn({
      username: loginForm.username.trim(),
      password: loginForm.password,
    })
    if (!response.token) {
      formError.value = '登录未完成，请稍后重试。'
      return
    }
    ElMessage.success('登录成功，欢迎回来。')
    await router.replace(resolveSafeRedirect(route.query.redirect, '/'))
  } catch (error) {
    const payload = getErrorPayload(error)
    const code = payload?.code
    verificationResendAvailable.value =
      typeof code === 'string' && code.toUpperCase() === 'EMAIL_NOT_VERIFIED'
    formError.value = getErrorMessage(error, '用户名或密码错误，请检查后重试。')
  } finally {
    submitting.value = false
  }
}

function returnToLoginForVerification(email: string, username: string): void {
  formError.value = ''
  verificationResendAvailable.value = false
  registerPendingEmail.value = email
  loginForm.username = username
  loginForm.password = ''
  registerForm.password = ''
  registerForm.confirm_password = ''
  mode.value = 'login'
  ElMessage.success(
    email
      ? `注册成功。验证邮件已发送至 ${email}，请查收并完成验证后再登录。`
      : '注册成功。验证邮件已发送，请查收邮箱完成验证后再登录。',
  )

  const query: Record<string, string> = { registered: 'pending' }
  const redirect = resolveSafeRedirect(route.query.redirect, '')
  if (redirect) query.redirect = redirect
  void router.replace({ name: 'login', query })
  void nextTick(() => {
    registerFormRef.value?.clearValidate()
    loginFormRef.value?.clearValidate()
    loginTabRef.value?.focus()
  })
}

async function handleRegister(): Promise<void> {
  if (submitting.value) return
  formError.value = ''
  verificationResendAvailable.value = false
  const form = registerFormRef.value
  if (!form) return

  const valid = await form.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    const email = registerForm.email.trim()
    const displayName = registerForm.display_name.trim()
    const username = registerForm.username.trim()
    const response = await auth.signUp({
      username,
      password: registerForm.password,
      ...(displayName ? { display_name: displayName } : {}),
      ...(email ? { email } : {}),
    })
    if (!response.token) {
      returnToLoginForVerification(email, username)
      return
    }
    registerPendingEmail.value = ''
    if (response.email_verification_pending) {
      ElMessage.success('注册成功，已为你登录。验证邮件已发送，请查收邮箱完成验证。')
    } else {
      ElMessage.success('注册成功，已为你登录。')
    }
    await router.replace(resolveSafeRedirect(route.query.redirect, '/'))
  } catch (error) {
    formError.value = getErrorMessage(error, '注册失败，请检查填写的信息后重试。')
  } finally {
    submitting.value = false
  }
}

async function handleResendVerification(): Promise<void> {
  if (resendingVerification.value) return
  const typed = loginForm.username.trim()
  let email = isValidEmail(typed) ? typed : ''

  if (!email) {
    try {
      const result = await ElMessageBox.prompt(
        '请输入注册时使用的邮箱地址，我们会向该邮箱重新发送验证邮件。',
        '重发验证邮件',
        {
          confirmButtonText: '发送验证邮件',
          cancelButtonText: '取消',
          inputType: 'email',
          inputPlaceholder: 'name@example.com',
          inputValidator: (value) =>
            isValidEmail(value.trim()) || '请输入有效的邮箱地址',
          closeOnClickModal: false,
        },
      )
      email = result.value.trim()
    } catch {
      return
    }
  }

  if (!isValidEmail(email)) return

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
  <div class="auth-page">
    <section class="auth-showcase" aria-label="AI4Research 简介">
      <div class="showcase-orbit orbit-one" aria-hidden="true"></div>
      <div class="showcase-orbit orbit-two" aria-hidden="true"></div>

      <header class="showcase-top">
        <BrandLogo inverted size="md" />
      </header>

      <div class="showcase-body">
        <p class="showcase-kicker">AI RESEARCH WORKSTATION</p>
        <h1>
          从研究问题，<br />
          到<span class="showcase-highlight">可核验</span>的文献综述。
        </h1>
        <p class="showcase-lede">
          把检索、阅读、综合与引用核验交给一条可追溯的研究流程。你提出问题、确认大纲，并对结论保持审慎。
        </p>

        <ol class="showcase-flow" aria-label="研究流程">
          <li v-for="(stage, index) in RESEARCH_STAGES" :key="stage.key">
            <span class="flow-number" aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="flow-label">{{ stage.label }}</span>
          </li>
        </ol>
      </div>

      <footer class="showcase-footer">
        <span class="showcase-foot-pill">
          <el-icon aria-hidden="true"><Lock /></el-icon>
          <span>每日 3 次研究额度</span>
        </span>
        <span>额度按北京时间 00:00 重置</span>
      </footer>
    </section>

    <main class="auth-panel">
      <div class="auth-card">
        <header class="auth-head">
          <p class="eyebrow">
            <span class="eyebrow-dot" aria-hidden="true"></span>
            <span>{{ mode === 'login' ? '欢迎回来' : '创建账号' }}</span>
          </p>
          <h2>{{ mode === 'login' ? '登录研究工作台' : '开始你的第一项研究' }}</h2>
          <p class="auth-sub">
            {{
              mode === 'login'
                ? '继续你的文献研究，查看任务进度与综述结果。'
                : '注册后即可获得每日 3 次研究额度，按北京时间重置。'
            }}
          </p>
        </header>

        <div class="auth-tabs" role="tablist" aria-label="登录或注册">
          <button
            id="auth-tab-login"
            ref="loginTabRef"
            type="button"
            role="tab"
            class="auth-tab"
            :aria-selected="mode === 'login'"
            aria-controls="auth-panel-login"
            :tabindex="mode === 'login' ? 0 : -1"
            @click="switchMode('login')"
            @keydown="handleTabKeydown($event, 'login')"
          >
            登录
          </button>
          <button
            id="auth-tab-register"
            ref="registerTabRef"
            type="button"
            role="tab"
            class="auth-tab"
            :aria-selected="mode === 'register'"
            aria-controls="auth-panel-register"
            :tabindex="mode === 'register' ? 0 : -1"
            @click="switchMode('register')"
            @keydown="handleTabKeydown($event, 'register')"
          >
            注册
          </button>
        </div>

        <div v-if="pageNotice" class="auth-alert is-notice" role="status">
          <el-icon aria-hidden="true"><InfoFilled /></el-icon>
          <span>{{ pageNotice }}</span>
        </div>

        <div v-if="formError" class="auth-alert is-error" role="alert">
          <el-icon aria-hidden="true"><CircleCloseFilled /></el-icon>
          <span>{{ formError }}</span>
        </div>

        <div
          v-if="verificationResendAvailable && mode === 'login'"
          class="auth-verification-actions"
        >
          <span>没收到验证邮件？</span>
          <button
            type="button"
            class="auth-switch-link"
            :disabled="resendingVerification"
            @click="handleResendVerification"
          >
            {{ resendingVerification ? '正在发送…' : '重发验证邮件' }}
          </button>
        </div>

        <div
          v-if="mode === 'login'"
          id="auth-panel-login"
          role="tabpanel"
          aria-labelledby="auth-tab-login"
        >
          <el-form
            ref="loginFormRef"
            class="auth-form"
            :model="loginForm"
            :rules="loginRules"
            label-position="top"
            hide-required-asterisk
            @submit.prevent="handleLogin"
          >
            <el-form-item label="用户名" prop="username">
              <el-input
                v-model="loginForm.username"
                name="username"
                autocomplete="username"
                autocapitalize="none"
                :spellcheck="false"
                placeholder="请输入用户名"
                size="large"
                maxlength="64"
              />
            </el-form-item>
            <el-form-item label="密码" prop="password">
              <el-input
                v-model="loginForm.password"
                name="password"
                type="password"
                autocomplete="current-password"
                placeholder="请输入密码"
                size="large"
                show-password
              />
            </el-form-item>

            <div class="auth-login-helper">
              <RouterLink :to="{ name: 'forgot-password' }" class="auth-text-link">
                忘记密码？
              </RouterLink>
            </div>

            <el-button
              class="auth-submit"
              type="primary"
              size="large"
              native-type="submit"
              :loading="submitting"
              :disabled="submitting"
            >
              <span>{{ submitLabel }}</span>
              <el-icon v-if="!submitting" class="auth-submit-icon" aria-hidden="true">
                <ArrowRight />
              </el-icon>
            </el-button>
          </el-form>

          <p class="auth-switch">
            还没有账号？
            <button type="button" class="auth-switch-link" @click="switchMode('register')">
              立即注册
            </button>
          </p>
        </div>

        <div
          v-else
          id="auth-panel-register"
          role="tabpanel"
          aria-labelledby="auth-tab-register"
        >
          <el-form
            ref="registerFormRef"
            class="auth-form"
            :model="registerForm"
            :rules="registerRules"
            label-position="top"
            hide-required-asterisk
            @submit.prevent="handleRegister"
          >
            <el-form-item label="用户名" prop="username">
              <el-input
                v-model="registerForm.username"
                name="username"
                autocomplete="username"
                autocapitalize="none"
                :spellcheck="false"
                placeholder="3–32 位，字母或数字开头，可含 . _ -"
                size="large"
                maxlength="32"
              />
            </el-form-item>
            <el-form-item label="显示名称（选填）" prop="display_name">
              <el-input
                v-model="registerForm.display_name"
                name="name"
                autocomplete="name"
                placeholder="如何称呼你（留空则使用用户名）"
                size="large"
                maxlength="100"
              />
            </el-form-item>
            <el-form-item label="邮箱（选填）" prop="email">
              <el-input
                v-model="registerForm.email"
                name="email"
                type="email"
                autocomplete="email"
                autocapitalize="none"
                :spellcheck="false"
                placeholder="name@example.com"
                size="large"
                maxlength="255"
              />
            </el-form-item>
            <el-form-item label="密码" prop="password">
              <el-input
                v-model="registerForm.password"
                name="new-password"
                type="password"
                autocomplete="new-password"
                placeholder="至少 8 位"
                size="large"
                maxlength="72"
                show-password
              />
            </el-form-item>
            <el-form-item label="确认密码" prop="confirm_password">
              <el-input
                v-model="registerForm.confirm_password"
                name="confirm-password"
                type="password"
                autocomplete="new-password"
                placeholder="请再次输入密码"
                size="large"
                maxlength="72"
                show-password
              />
            </el-form-item>

            <el-button
              class="auth-submit"
              type="primary"
              size="large"
              native-type="submit"
              :loading="submitting"
              :disabled="submitting"
            >
              <span>{{ submitLabel }}</span>
              <el-icon v-if="!submitting" class="auth-submit-icon" aria-hidden="true">
                <ArrowRight />
              </el-icon>
            </el-button>
          </el-form>

          <p class="auth-switch">
            已有账号？
            <button type="button" class="auth-switch-link" @click="switchMode('login')">
              返回登录
            </button>
          </p>
        </div>

        <p class="auth-footnote">
          <el-icon aria-hidden="true"><Lock /></el-icon>
          <span>登录状态仅保存在当前浏览器。研究额度按北京时间每日重置。</span>
        </p>
      </div>
    </main>
  </div>
</template>

<style scoped>
.auth-page {
  display: grid;
  grid-template-columns: minmax(0, 1.04fr) minmax(432px, 0.96fr);
  min-height: 100vh;
  background: var(--surface);
}

/* ---------- 左侧品牌展示 ---------- */

.auth-showcase {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 100vh;
  padding: clamp(28px, 4vw, 46px) clamp(34px, 5vw, 72px) clamp(26px, 4vw, 38px);
  overflow: hidden;
  background: radial-gradient(110% 85% at 0% 0%, #184a47 0%, #0f3132 42%, #081f22 100%);
  color: #f8f3e8;
}

.auth-showcase::before {
  content: "";
  position: absolute;
  inset: 0;
  background-image: radial-gradient(rgba(247, 242, 231, 0.075) 1px, transparent 1.2px);
  background-size: 22px 22px;
  mask-image: linear-gradient(to bottom, rgba(0, 0, 0, 0.8), transparent 82%);
  -webkit-mask-image: linear-gradient(to bottom, rgba(0, 0, 0, 0.8), transparent 82%);
  pointer-events: none;
}

.showcase-orbit {
  position: absolute;
  border: 1px solid rgba(247, 242, 231, 0.08);
  border-radius: 50%;
  pointer-events: none;
}

.orbit-one {
  right: -250px;
  bottom: -260px;
  width: 560px;
  height: 560px;
  box-shadow:
    0 0 0 56px rgba(247, 242, 231, 0.022),
    0 0 0 122px rgba(247, 242, 231, 0.014);
}

.orbit-two {
  top: 15%;
  right: 5%;
  width: 260px;
  height: 260px;
  border-color: rgba(227, 191, 141, 0.14);
}

.showcase-top,
.showcase-body,
.showcase-footer {
  position: relative;
  z-index: 1;
}

.showcase-body {
  max-width: 610px;
  margin: auto 0;
  padding: 6vh 0 5vh;
}

.showcase-kicker {
  margin-bottom: 20px;
  color: #e0bd90;
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.24em;
  line-height: 1.5;
}

.showcase-body h1 {
  margin: 0;
  color: #fbf6ec;
  font-family: var(--font-serif);
  font-size: clamp(2.5rem, 4.2vw, 4rem);
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.22;
}

.showcase-highlight {
  display: inline-block;
  padding-bottom: 0.02em;
  border-bottom: 2px solid rgba(227, 191, 141, 0.6);
  color: #a8e0d6;
  white-space: nowrap;
}

.showcase-lede {
  max-width: 500px;
  margin-top: 24px;
  color: rgba(247, 242, 231, 0.7);
  font-size: 15.5px;
  line-height: 1.95;
}

.showcase-flow {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 15px 18px;
  max-width: 540px;
  margin-top: 40px;
}

.showcase-flow li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid rgba(247, 242, 231, 0.14);
  color: rgba(247, 242, 231, 0.82);
  font-size: 13px;
  line-height: 1.5;
}

.flow-number {
  color: #d9b27e;
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.showcase-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  color: rgba(247, 242, 231, 0.44);
  font-size: 11.5px;
  line-height: 1.6;
}

.showcase-foot-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 11px;
  border: 1px solid rgba(247, 242, 231, 0.14);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.045);
  color: rgba(247, 242, 231, 0.78);
  font-weight: 600;
}

.showcase-foot-pill .el-icon {
  color: #e0bd90;
  font-size: 12px;
}

/* ---------- 右侧表单 ---------- */

.auth-panel {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: clamp(28px, 5vw, 64px);
  overflow-y: auto;
  background: var(--surface);
}

.auth-panel::before {
  content: "";
  position: absolute;
  inset: 0;
  background: radial-gradient(520px 320px at 100% 0%, rgba(192, 138, 73, 0.07), transparent 66%);
  pointer-events: none;
}

.auth-card {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 424px;
}

.auth-head .eyebrow {
  margin-bottom: 10px;
}

.auth-head h2 {
  color: var(--ink);
  font-size: clamp(1.85rem, 2.7vw, 2.25rem);
  letter-spacing: -0.022em;
  line-height: 1.25;
}

.auth-sub {
  margin-top: 12px;
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.8;
}

.auth-tabs {
  display: inline-flex;
  gap: 3px;
  margin: 24px 0 20px;
  padding: 4px;
  border-radius: 999px;
  background: #f1eadf;
}

.auth-tab {
  padding: 8px 26px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--muted);
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.5;
  cursor: pointer;
  transition: color 0.2s ease, background-color 0.2s ease, box-shadow 0.2s ease;
}

.auth-tab:hover {
  color: var(--ink);
}

.auth-tab[aria-selected="true"] {
  background: var(--surface);
  box-shadow:
    0 8px 18px -14px rgba(15, 35, 38, 0.45),
    inset 0 0 0 1px rgba(229, 220, 205, 0.8);
  color: var(--ink);
}

.auth-tab:focus-visible {
  outline-offset: 2px;
}

.auth-alert {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin-bottom: 16px;
  padding: 11px 13px;
  border: 1px solid transparent;
  border-radius: 14px;
  font-size: 12.5px;
  line-height: 1.65;
}

.auth-alert .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  font-size: 15px;
}

.auth-alert.is-error {
  border-color: #efd2cb;
  background: var(--danger-50);
  color: #8d392f;
}

.auth-alert.is-notice {
  border-color: #d9e4e2;
  background: #f1f6f5;
  color: #405d61;
}

.auth-verification-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  margin: -6px 0 16px;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.6;
}

.auth-login-helper {
  display: flex;
  justify-content: flex-end;
  margin: -8px 0 10px;
}

.auth-text-link {
  color: var(--teal-700);
  font-size: 12.5px;
  font-weight: 600;
}

.auth-text-link:hover {
  color: var(--teal-900);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.auth-form :deep(.el-form-item) {
  margin-bottom: 16px;
}

.auth-form :deep(.el-form-item__label) {
  font-size: 12.5px;
}

.auth-form :deep(.el-input__wrapper) {
  min-height: 44px;
}

.auth-submit {
  width: 100%;
  height: 46px;
  margin-top: 6px;
}

.auth-submit + .el-button {
  margin-left: 0;
}

.auth-submit-icon {
  margin-left: 6px;
  font-size: 14px;
}

.auth-switch {
  margin-top: 18px;
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.auth-switch-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--teal-700);
  font-size: inherit;
  font-weight: 600;
  cursor: pointer;
}

.auth-switch-link:hover {
  color: var(--teal-900);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.auth-switch-link:disabled {
  cursor: not-allowed;
  opacity: 0.55;
  text-decoration: none;
}

.auth-footnote {
  display: flex;
  align-items: flex-start;
  justify-content: center;
  gap: 6px;
  margin-top: 28px;
  padding-top: 18px;
  border-top: 1px solid var(--line-soft);
  color: var(--muted-soft);
  font-size: 11.5px;
  line-height: 1.65;
  text-align: center;
}

.auth-footnote .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  font-size: 12px;
}

@media (max-width: 1120px) {
  .auth-showcase {
    padding-right: clamp(28px, 4vw, 48px);
    padding-left: clamp(28px, 4vw, 48px);
  }

  .showcase-body h1 {
    font-size: clamp(2.2rem, 4vw, 3.2rem);
  }
}

@media (max-width: 920px) {
  .auth-page {
    grid-template-columns: minmax(0, 1fr);
  }

  .auth-showcase {
    min-height: auto;
    padding: 26px clamp(22px, 5vw, 40px) 34px;
  }

  .showcase-orbit {
    display: none;
  }

  .showcase-body {
    max-width: 680px;
    padding: 38px 0 4px;
  }

  .showcase-body h1 {
    font-size: clamp(2rem, 6vw, 2.8rem);
  }

  .showcase-body h1 br {
    display: none;
  }

  .showcase-lede {
    max-width: 600px;
    margin-top: 16px;
    font-size: 14.5px;
  }

  .showcase-flow,
  .showcase-footer {
    display: none;
  }

  .showcase-kicker {
    margin-bottom: 12px;
  }

  .auth-panel {
    align-items: flex-start;
    padding: 30px clamp(20px, 5vw, 40px) 48px;
  }

  .auth-card {
    max-width: 460px;
    margin: 0 auto;
  }
}

@media (max-width: 560px) {
  .auth-showcase {
    padding: 22px 20px 26px;
  }

  .showcase-body {
    padding-top: 28px;
  }

  .showcase-body h1 {
    font-size: clamp(1.8rem, 8vw, 2.35rem);
    line-height: 1.28;
  }

  .showcase-lede {
    margin-top: 14px;
    font-size: 13.5px;
    line-height: 1.8;
  }

  .auth-panel {
    padding: 26px 20px 40px;
  }

  .auth-head h2 {
    font-size: 1.7rem;
  }

  .auth-tabs {
    display: flex;
    width: 100%;
  }

  .auth-tab {
    flex: 1;
  }

  .auth-footnote {
    justify-content: flex-start;
    text-align: left;
  }
}
</style>
