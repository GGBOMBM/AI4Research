<script setup lang="ts">
import { useRouter } from 'vue-router'
import { Compass } from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'

const router = useRouter()

function goDashboard(): void {
  void router.push({ name: 'dashboard' })
}

function goNewTask(): void {
  void router.push({ name: 'task-new' })
}
</script>

<template>
  <div class="simple-state-page">
    <section class="panel simple-state-panel" aria-labelledby="not-found-title">
      <EmptyState
        title="页面没有找到"
        description="你访问的地址不存在，或链接已经失效。可以返回工作台，继续查看研究任务。"
      >
        <template #icon><Compass /></template>
        <el-button type="primary" @click="goDashboard">返回工作台</el-button>
        <el-button @click="goNewTask">新建研究</el-button>
      </EmptyState>
      <p class="state-code" aria-hidden="true">404 · NOT FOUND</p>
      <h1 id="not-found-title" class="visually-hidden">页面没有找到</h1>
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
