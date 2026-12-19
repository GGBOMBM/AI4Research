<script setup lang="ts">
import { reactive, ref } from 'vue'
import { type FormInstance, type FormRules } from 'element-plus'
import { Message } from '@element-plus/icons-vue'
import AuthUtilityLayout from '@/components/AuthUtilityLayout.vue'
import { forgotPassword } from '@/api/auth'
import { getErrorMessage, isUnauthorizedError } from '@/utils/errors'
import { emailRule } from '@/utils/validators'

const formRef = ref<FormInstance>()
const form = reactive({
  email: '',
})
const submitting = ref(false)
const error = ref('')
const submitted = ref(false)

const rules: FormRules = {
  email: [
    {
      validator: emailRule(),
      trigger: ['blur', 'change'],
    },
  ],
}

async function handleSubmit(): Promise<void> {
  if (submitting.value) return
  error.value = ''
  const formElement = formRef.value
  if (!formElement) return

  const valid = await formElement.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    await forgotPassword({ email: form.email.trim() })
    submitted.value = true
  } catch (err) {
    if (!isUnauthorizedError(err)) {
      error.value = getErrorMessage(err, '发送重置密码邮件失败，请稍后重试。')
    }
  } finally {
    submitting.value = false
  }
}

function handleEdit(): void {
  submitted.value = false
  error.value = ''
}
</script>

<template>
  <AuthUtilityLayout
    eyebrow="账户恢复"
    title="找回密码"
    subtitle="输入注册时使用的邮箱，我们会发送一封密码重置邮件。"
  >
    <div v-if="submitted" class="utility-result" role="status" aria-live="polite">
      <span class="result-icon" aria-hidden="true">
        <el-icon><Message /></el-icon>
      </span>
      <h2>请检查你的邮箱</h2>
      <p>
        如果该邮箱已注册，我们已发送密码重置邮件。请查收邮件，并按邮件中的链接设置新密码。
      </p>
      <p class="result-note">
        未收到邮件？请检查垃圾邮件或广告邮件目录，也可以在几分钟后重新提交。
      </p>
      <div class="result-actions">
        <el-button @click="handleEdit">重新填写邮箱</el-button>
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
      <el-form-item label="注册邮箱" prop="email">
        <el-input
          id="forgot-email"
          v-model="form.email"
          name="email"
          type="email"
          autocomplete="email"
          autocapitalize="none"
          :spellcheck="false"
          maxlength="255"
          placeholder="name@example.com"
          size="large"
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
        <span>{{ submitting ? '正在发送…' : '发送重置密码邮件' }}</span>
      </el-button>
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
  background: var(--teal-50);
  color: var(--teal-700);
  font-size: 24px;
}

.utility-result h2 {
  font-family: var(--font-serif);
  font-size: 22px;
  line-height: 1.35;
}

.utility-result p {
  margin-top: 8px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.75;
}

.utility-result .result-note {
  color: var(--muted-soft);
  font-size: 12px;
}

.result-actions {
  margin-top: 18px;
}
</style>
