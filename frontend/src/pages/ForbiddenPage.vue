<script setup lang="ts">
import { useRouter } from 'vue-router'
import { Lock, SwitchButton } from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

function goDashboard(): void {
  void router.push({ name: 'dashboard' })
}

function switchAccount(): void {
  auth.logout()
  void router.replace({ name: 'login' })
}
</script>

<template>
  <div class="simple-state-page">
    <section class="panel simple-state-panel" aria-labelledby="forbidden-title">
      <EmptyState
        title="需要管理员权限"
        description="“用户管理”页面仅对管理员开放。如需访问，请使用管理员账号登录。"
      >
        <template #icon><Lock /></template>
        <el-button type="primary" @click="goDashboard">返回工作台</el-button>
        <el-button @click="switchAccount">
          <el-icon aria-hidden="true"><SwitchButton /></el-icon>
          <span>切换账号</span>
        </el-button>
      </EmptyState>
      <p class="state-code" aria-hidden="true">403 · FORBIDDEN</p>
      <h1 id="forbidden-title" class="visually-hidden">需要管理员权限</h1>
    </section>
  </div>
</template>

<style scoped>
.simple-state-page {
  display: flex;
  justify-content: center;
  padding-top: clamp(16px, 8vh, 84px);
}

.simple-state-panel {
  position: relative;
  width: 100%;
  max-width: 620px;
  padding: 12px 18px 34px;
  overflow: hidden;
}

.simple-state-panel::before {
  content: "";
  position: absolute;
  top: -90px;
  right: -70px;
  width: 220px;
  height: 220px;
  border: 1px solid rgba(15, 118, 110, 0.08);
  border-radius: 50%;
  box-shadow: 0 0 0 26px rgba(15, 118, 110, 0.03);
  pointer-events: none;
}

.state-code {
  margin-top: 8px;
  color: var(--muted-soft);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.16em;
  text-align: center;
}
</style>
