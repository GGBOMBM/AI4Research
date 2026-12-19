<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { type FormInstance, type FormRules } from 'element-plus'
import { CircleCheckFilled, WarningFilled } from '@element-plus/icons-vue'
import AuthUtilityLayout from '@/components/AuthUtilityLayout.vue'
import { resetPassword } from '@/api/auth'
import { getErrorMessage, isUnauthorizedError } from '@/utils/errors'
import { passwordRule, sameAsRule } from '@/utils/validators'

const route = useRoute()

const token = computed(() => {
  const raw = route.query.token
  if (Array.isArray(raw)) return (raw[0] ?? '').trim()
  return typeof raw === 'string' ? raw.trim() : ''
})

const formRef = ref<FormInstance>()
const form = reactive({
  new_password: '',
  confirm_password: '',
})
const submitting = ref(false)
const error = ref('')
const success = ref(false)
const successMessage = ref('')

const rules: FormRules = {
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
      validator: sameAsRule(() => form.new_password, {
        requiredMessage: '请再次输入新密码',
        mismatchMessage: '两次输入的新密码不一致',
      }),
      trigger: ['blur', 'change'],
    },
  ],
}

watch(
  () => form.new_password,
  () => {
    if (form.confirm_password) {
      void formRef.value?.validateField('confirm_password').catch(() => undefined)
    }
  },
)

watch(
  () => [form.new_password, form.confirm_password],
  () => {
    if (error.value) error.value = ''
  },
)

async function handleSubmit(): Promise<void> {
  if (submitting.value || !token.value) return
  error.value = ''
  const formElement = formRef.value
  if (!formElement) return

  const valid = await formElement.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    const response = await resetPassword({
      token: token.value,
      new_password: form.new_password,
    })
    successMessage.value = response.message || '密码已重置，请使用新密码登录。'
    form.new_password = ''
    form.confirm_password = ''
    success.value = true
  } catch (err) {
    if (!isUnauthorizedError(err)) {
      error.value = getErrorMessage(err, '重置密码失败，请稍后重试。')
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <AuthUtilityLayout
    eyebrow="账户恢复"
    title="重置密码"
    subtitle="设置一个新的登录密码。新密码需为 8–72 位。"
  >
    <div v-if="!token" class="utility-result" role="alert">
      <span class="result-icon is-warning" aria-hidden="true">
        <el-icon><WarningFilled /></el-icon>
      </span>
      <h2>重置链接不完整</h2>
      <p>当前链接缺少重置令牌，请使用邮件中的完整链接，或重新获取一封重置密码邮件。</p>
      <div class="result-actions">
        <RouterLink :to="{ name: 'forgot-password' }" class="result-secondary-link">
          重新获取重置邮件
        </RouterLink>
      </div>
    </div>

    <div v-else-if="success" class="utility-result" role="status" aria-live="polite">
      <span class="result-icon is-success" aria-hidden="true">
        <el-icon><CircleCheckFilled /></el-icon>
      </span>
      <h2>密码已重置</h2>
      <p>{{ successMessage }}</p>
      <div class="result-actions">
        <RouterLink
          :to="{ name: 'login', query: { reset: 'success' } }"
          class="result-primary-link"
        >
          前往登录
        </RouterLink>
      </div>
    </div>

    <el-form
      v-else
      ref="formRef"
      class="utility-form"
      :model="form"
      :rules="rules"
      label-position="top"
      hide-required-asterisk
      novalidate
      :aria-busy="submitting ? 'true' : 'false'"
      @submit.prevent="handleSubmit"
    >
      <el-form-item label="新密码" prop="new_password">
        <el-input
          id="reset-new-password"
          v-model="form.new_password"
          name="new-password"
          type="password"
          autocomplete="new-password"
          maxlength="72"
          placeholder="8–72 位"
          size="large"
          show-password
          :disabled="submitting"
        />
      </el-form-item>

      <el-form-item label="确认新密码" prop="confirm_password">
        <el-input
          id="reset-confirm-password"
          v-model="form.confirm_password"
          name="confirm-password"
          type="password"
          autocomplete="new-password"
          maxlength="72"
          placeholder="请再次输入新密码"
          size="large"
          show-password
          :disabled="submitting"
        />
      </el-form-item>

      <el-alert
        v-if="error"
        class="utility-alert"
        :title="error"
        type="error"
        :closable="false"
        show-icon
        role="alert"
      />

      <el-button
        class="utility-submit"
        type="primary"
        size="large"
        native-type="submit"
        :loading="submitting"
        :disabled="submitting"
      >
        <span>{{ submitting ? '正在重置…' : '重置密码' }}</span>
      </el-button>

      <p class="utility-helper">
        链接无效或已过期？
        <RouterLink :to="{ name: 'forgot-password' }" class="utility-inline-link">
          重新获取重置邮件
        </RouterLink>
      </p>
    </el-form>
  </AuthUtilityLayout>
</template>

<style scoped>
.utility-form {
  margin-top: 2px;
}

.utility-submit {
  width: 100%;
  height: 46px;
  margin-top: 6px;
}

.utility-alert {
  margin-bottom: 16px;
}

.utility-helper {
  margin-top: 16px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.65;
  text-align: center;
}

.utility-inline-link {
  color: var(--teal-700);
  font-weight: 600;
}

.utility-inline-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.utility-result {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 6px 0 2px;
  text-align: center;
}

.result-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 52px;
  margin-bottom: 14px;
  border: 1px solid #cfe3de;
  border-radius: 16px;
  background: var(--success-50);
  color: var(--success-600);
  font-size: 26px;
}

.result-icon.is-warning {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.utility-result h2 {
  font-family: var(--font-serif);
  font-size: 22px;
  line-height: 1.35;
}

.utility-result p {
  max-width: 380px;
  margin-top: 8px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.75;
}

.result-actions {
  margin-top: 18px;
}

.result-primary-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 132px;
  height: 42px;
  padding: 0 22px;
  border-radius: 999px;
  background: var(--teal-700);
  color: #fffdf8;
  font-size: 13.5px;
  font-weight: 600;
  box-shadow: 0 12px 26px -18px rgba(11, 91, 85, 0.85);
  transition:
    background-color 0.18s ease,
    transform 0.18s ease,
    box-shadow 0.18s ease;
}

.result-primary-link:hover {
  background: var(--teal-600);
  transform: translateY(-1px);
  box-shadow: 0 16px 30px -18px rgba(11, 91, 85, 0.8);
}

.result-secondary-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 42px;
  padding: 0 20px;
  border: 1px solid var(--line-strong);
  border-radius: 999px;
  background: var(--surface);
  color: var(--ink-soft);
  font-size: 13px;
  font-weight: 600;
}

.result-secondary-link:hover {
  border-color: var(--teal-300);
  background: var(--teal-50);
  color: var(--teal-800);
}
</style>
