<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  CircleCheckFilled,
  Loading,
  Refresh,
  WarningFilled,
} from '@element-plus/icons-vue'
import AuthUtilityLayout from '@/components/AuthUtilityLayout.vue'
import { runEmailVerification } from '@/utils/emailVerification'

const route = useRoute()

const token = computed(() => {
  const raw = route.query.token
  if (Array.isArray(raw)) return (raw[0] ?? '').trim()
  return typeof raw === 'string' ? raw.trim() : ''
})

const status = ref<'checking' | 'success' | 'error'>('checking')
const message = ref('')

async function verifyCurrentToken(force = false): Promise<void> {
  const current = token.value
  if (!current) {
    status.value = 'error'
    message.value = '验证链接缺少令牌，请使用邮件中的完整验证链接。'
    return
  }
  status.value = 'checking'
  message.value = ''
  const outcome = await runEmailVerification(current, force)
  if (token.value !== current) return
  status.value = outcome.status
  message.value = outcome.message
}

function handleRetry(): void {
  void verifyCurrentToken(true)
}

onMounted(() => {
  // 尝试结果按 token 在当前页面和 sessionStorage 中去重；重复挂载 / 刷新不会重复消费一次性令牌。
  void verifyCurrentToken(false)
})
</script>

<template>
  <AuthUtilityLayout
    eyebrow="邮箱验证"
    title="验证你的邮箱"
    subtitle="邮件中的验证链接只能使用一次；验证成功后即可登录使用研究功能。"
  >
    <div v-if="status === 'checking'" class="utility-status" role="status" aria-live="polite">
      <span class="status-icon is-loading" aria-hidden="true">
        <el-icon class="spin"><Loading /></el-icon>
      </span>
      <h2>正在验证邮箱…</h2>
      <p>正在确认验证链接，请稍候。</p>
    </div>

    <div
      v-else-if="status === 'success'"
      class="utility-status is-success"
      role="status"
      aria-live="polite"
    >
      <span class="status-icon" aria-hidden="true">
        <el-icon><CircleCheckFilled /></el-icon>
      </span>
      <h2>邮箱验证成功</h2>
      <p>{{ message }}</p>
      <p class="status-note">现在可以返回登录页，使用你的账号登录并开始研究。</p>
    </div>

    <div v-else class="utility-status is-error" role="alert">
      <span class="status-icon" aria-hidden="true">
        <el-icon><WarningFilled /></el-icon>
      </span>
      <h2>邮箱验证失败</h2>
      <p>{{ message }}</p>
      <div v-if="token" class="status-actions">
        <el-button @click="handleRetry">
          <el-icon aria-hidden="true"><Refresh /></el-icon>
          <span>重新验证</span>
        </el-button>
      </div>
      <p class="status-note">
        如果验证链接已经失效，请返回登录页重新发送验证邮件，或重新获取验证链接。
      </p>
    </div>
  </AuthUtilityLayout>
</template>

<style scoped>
.utility-status {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 6px 0 2px;
  text-align: center;
}

.status-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 56px;
  height: 56px;
  margin-bottom: 14px;
  border: 1px solid #cfe3de;
  border-radius: 18px;
  background: var(--success-50);
  color: var(--success-600);
  font-size: 27px;
}

.status-icon.is-loading {
  border-color: #c8e4de;
  background: var(--teal-50);
  color: var(--teal-700);
}

.utility-status.is-error .status-icon {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.utility-status h2 {
  font-family: var(--font-serif);
  font-size: 22px;
  line-height: 1.35;
}

.utility-status p {
  max-width: 390px;
  margin-top: 8px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.75;
}

.utility-status .status-note {
  color: var(--muted-soft);
  font-size: 12px;
}

.status-actions {
  margin-top: 16px;
}

.status-actions :deep(.el-button) {
  margin-left: 0;
}
</style>
