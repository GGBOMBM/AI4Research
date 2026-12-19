<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowRight,
  Clock,
  DocumentAdd,
  Plus,
  Refresh,
  WarningFilled,
} from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'
import HowItWorks from '@/components/HowItWorks.vue'
import QuotaCard from '@/components/QuotaCard.vue'
import TaskStatusBadge from '@/components/TaskStatusBadge.vue'
import { listTasks } from '@/api/tasks'
import { useAuthStore } from '@/stores/auth'
import type { Task } from '@/types'
import {
  clampProgress,
  formatDateTime,
  formatQuotaReset,
  getShanghaiGreeting,
} from '@/utils/datetime'
import { getErrorMessage, isUnauthorizedError } from '@/utils/errors'
import { normalizeTask } from '@/utils/format'
import { getTaskStatusMeta } from '@/utils/taskStatus'

const RECENT_PAGE_SIZE = 5

const auth = useAuthStore()
const router = useRouter()

const greetingInfo = getShanghaiGreeting()
const displayName = computed(() => auth.displayName)

const tasks = ref<Task[]>([])
const total = ref(0)
const listLoading = ref(true)
const listError = ref('')
const quotaLoading = ref(true)
const quotaError = ref('')

let listRequestId = 0

const quotaRemaining = computed(() => auth.quota?.remaining ?? null)
const quotaExhausted = computed(() => quotaRemaining.value === 0)
const resetText = computed(() => formatQuotaReset(auth.quota?.resets_at))

const recentSubtitle = computed(() => {
  if (tasks.value.length === 0) {
    if (listLoading.value) return '正在读取你的研究记录…'
    if (listError.value) return '暂时无法读取最近任务。'
    return '创建第一项研究后，它会出现在这里。'
  }
  if (total.value > tasks.value.length) {
    return `共 ${total.value} 项研究，展示最近 ${tasks.value.length} 项。`
  }
  return `共 ${total.value} 项研究。`
})

function progressOf(task: Task): number {
  if (task.status === 'COMPLETED') return 100
  return Math.round(clampProgress(task.progress))
}

async function loadTasks(): Promise<void> {
  const requestId = ++listRequestId
  listLoading.value = true
  listError.value = ''
  try {
    const response = await listTasks(0, RECENT_PAGE_SIZE)
    if (requestId !== listRequestId) return
    const items = Array.isArray(response.items) ? response.items.map(normalizeTask) : []
    tasks.value = items
    total.value = typeof response.total === 'number' ? response.total : items.length
  } catch (error) {
    if (requestId !== listRequestId || isUnauthorizedError(error)) return
    listError.value = getErrorMessage(error, '最近任务加载失败，请稍后重试。')
  } finally {
    if (requestId === listRequestId) listLoading.value = false
  }
}

async function loadQuota(): Promise<void> {
  quotaLoading.value = true
  quotaError.value = ''
  try {
    await auth.refreshQuota()
  } catch (error) {
    if (isUnauthorizedError(error)) return
    quotaError.value = getErrorMessage(error, '额度加载失败，请稍后重试。')
  } finally {
    quotaLoading.value = false
  }
}

function goNew(): void {
  if (quotaExhausted.value) {
    ElMessage.warning(`今日额度已用完，请于 ${resetText.value}（北京时间）后重试。`)
    return
  }
  void router.push({ name: 'task-new' })
}

function refreshAll(): void {
  void loadTasks()
  void loadQuota()
}

onMounted(() => {
  void loadTasks()
  void loadQuota()
})
</script>

<template>
  <div class="dashboard">
    <section class="dashboard-hero" aria-labelledby="dashboard-title">
      <div class="hero-copy">
        <p class="eyebrow">
          <span class="eyebrow-dot" aria-hidden="true"></span>
          <span>{{ greetingInfo.dateLine }} · 北京时间</span>
        </p>
        <h1 id="dashboard-title">{{ greetingInfo.greeting }}，{{ displayName }}</h1>
        <p class="hero-lede">
          提出一个研究问题，AI4Research 会替你检索论文、抽取证据并拟定大纲；你确认大纲后，它继续撰写综述并逐条核验引用。
        </p>
        <div class="hero-actions">
          <el-button type="primary" size="large" :disabled="quotaExhausted" @click="goNew">
            <el-icon aria-hidden="true"><Plus /></el-icon>
            <span>开始新研究</span>
          </el-button>
          <span v-if="quotaExhausted" class="hero-note is-warning">
            今日额度已用完，{{ resetText }}（北京时间）后恢复
          </span>
          <span v-else-if="auth.quota" class="hero-note">
            今天还可发起 {{ quotaRemaining }} 项研究
          </span>
        </div>
      </div>

      <QuotaCard
        class="hero-quota"
        :quota="auth.quota"
        :loading="quotaLoading"
        :error="quotaError"
        @retry="loadQuota"
      />
    </section>

    <div class="dashboard-grid">
      <section class="recent-panel panel" aria-labelledby="recent-title">
        <header class="panel-header recent-header">
          <div>
            <p class="eyebrow">最近研究</p>
            <h2 id="recent-title" class="panel-title">继续你的研究</h2>
            <p class="panel-subtitle">{{ recentSubtitle }}</p>
          </div>
          <button
            type="button"
            class="icon-button"
            aria-label="刷新最近任务与今日额度"
            title="刷新最近任务与今日额度"
            :disabled="listLoading"
            @click="refreshAll"
          >
            <el-icon aria-hidden="true"><Refresh :class="{ spin: listLoading }" /></el-icon>
          </button>
        </header>

        <div v-if="listError && tasks.length > 0" class="inline-error recent-inline-error" role="alert">
          <el-icon aria-hidden="true"><WarningFilled /></el-icon>
          <span>{{ listError }}</span>
          <button type="button" class="text-button" @click="loadTasks">
            <el-icon aria-hidden="true"><Refresh /></el-icon>
            <span>重试</span>
          </button>
        </div>

        <div
          v-if="listLoading && tasks.length === 0"
          class="recent-skeleton"
          aria-busy="true"
          aria-label="正在加载最近任务"
        >
          <div v-for="row in 4" :key="row" class="skeleton-row" aria-hidden="true">
            <div class="skeleton skeleton-line lg"></div>
            <div class="skeleton skeleton-line sm"></div>
            <div class="skeleton skeleton-bar"></div>
          </div>
        </div>

        <EmptyState
          v-else-if="!listLoading && listError && tasks.length === 0"
          title="最近任务加载失败"
          :description="listError"
        >
          <template #icon><WarningFilled /></template>
          <el-button type="primary" @click="loadTasks">
            <el-icon aria-hidden="true"><Refresh /></el-icon>
            <span>重新加载</span>
          </el-button>
        </EmptyState>

        <EmptyState
          v-else-if="!listLoading && tasks.length === 0"
          title="还没有研究任务"
          description="输入一个你关心的研究问题，从一篇可核验的文献综述开始。"
        >
          <template #icon><DocumentAdd /></template>
          <el-button type="primary" :disabled="quotaExhausted" @click="goNew">
            <el-icon aria-hidden="true"><Plus /></el-icon>
            <span>开始新研究</span>
          </el-button>
        </EmptyState>

        <ul v-else class="task-list" :class="{ 'is-refreshing': listLoading }" aria-label="最近研究任务">
          <li v-for="task in tasks" :key="String(task.id)">
            <RouterLink
              :to="{ name: 'task-detail', params: { id: String(task.id) } }"
              class="task-row"
            >
              <span
                class="task-accent"
                :class="`tone-${getTaskStatusMeta(task.status).tone}`"
                aria-hidden="true"
              ></span>

              <div class="task-main">
                <div class="task-head">
                  <h3 class="task-question">{{ task.question }}</h3>
                  <TaskStatusBadge :status="task.status" size="sm" />
                </div>

                <div class="task-meta">
                  <span class="task-time">
                    <el-icon aria-hidden="true"><Clock /></el-icon>
                    {{ formatDateTime(task.created_at) }}
                  </span>
                  <span v-if="task.keywords.length" class="task-keywords">
                    {{ task.keywords.slice(0, 3).join(' · ') }}
                    <template v-if="task.keywords.length > 3">
                      · +{{ task.keywords.length - 3 }}
                    </template>
                  </span>
                </div>

                <div class="task-progress-row">
                  <div
                    class="task-progress-track"
                    role="progressbar"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    :aria-valuenow="progressOf(task)"
                    :aria-label="`${task.question} 的研究进度`"
                  >
                    <span :style="{ width: `${progressOf(task)}%` }"></span>
                  </div>
                  <span class="task-progress-text">{{ progressOf(task) }}%</span>
                </div>
              </div>

              <el-icon class="task-arrow" aria-hidden="true"><ArrowRight /></el-icon>
            </RouterLink>
          </li>
        </ul>
      </section>

      <aside class="dashboard-aside" aria-label="研究流程说明">
        <HowItWorks />
      </aside>
    </div>
  </div>
</template>

<style scoped>
.dashboard-hero {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(296px, 0.82fr);
  gap: clamp(24px, 4vw, 52px);
  align-items: stretch;
  margin-bottom: 30px;
}

.hero-copy {
  min-width: 0;
  padding-top: 8px;
}

.hero-copy h1 {
  margin-top: 11px;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: clamp(2.2rem, 4.2vw, 3.35rem);
  font-weight: 700;
  letter-spacing: -0.03em;
  line-height: 1.16;
  overflow-wrap: anywhere;
}

.hero-lede {
  max-width: 580px;
  margin-top: 16px;
  color: var(--muted);
  font-size: 15.5px;
  line-height: 1.9;
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 16px;
  margin-top: 28px;
}

.hero-note {
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
}

.hero-note.is-warning {
  color: var(--warning-600);
}

.hero-quota {
  min-width: 0;
}

.dashboard-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.62fr) minmax(300px, 0.88fr);
  gap: 24px;
  align-items: start;
}

.recent-panel {
  min-width: 0;
  padding: 24px 26px 22px;
}

.recent-header {
  margin-bottom: 14px;
}

.recent-header .panel-title {
  margin-top: 4px;
}

.recent-inline-error {
  align-items: center;
  margin-bottom: 12px;
}

.recent-inline-error .text-button {
  flex: 0 0 auto;
  margin-left: auto;
}

.recent-skeleton {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skeleton-row {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 18px;
  border: 1px solid var(--line-soft);
  border-radius: 16px;
  background: #fffefb;
}

.skeleton-line {
  height: 14px;
}

.skeleton-line.lg {
  width: 72%;
  height: 18px;
}

.skeleton-line.sm {
  width: 40%;
  height: 11px;
}

.skeleton-bar {
  width: 36%;
  height: 5px;
}

.task-list {
  display: flex;
  flex-direction: column;
  gap: 9px;
  transition: opacity 0.2s ease;
}

.task-list.is-refreshing {
  opacity: 0.62;
}

.task-row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 15px 14px 15px 20px;
  overflow: hidden;
  border: 1px solid var(--line-soft);
  border-radius: 16px;
  background: #fffefb;
  transition:
    border-color 0.2s ease,
    background-color 0.2s ease,
    box-shadow 0.2s ease,
    transform 0.2s ease;
}

.task-row:hover {
  border-color: #cfe3de;
  background: #ffffff;
  box-shadow: 0 16px 30px -28px rgba(15, 35, 38, 0.5);
  transform: translateY(-1px);
}

.task-accent {
  position: absolute;
  top: 17px;
  bottom: 17px;
  left: 0;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--line-strong);
}

.task-accent.tone-progress {
  background: var(--teal-500);
}

.task-accent.tone-success {
  background: var(--success-600);
}

.task-accent.tone-warning {
  background: var(--gold-500);
}

.task-accent.tone-danger {
  background: var(--danger-500);
}

.task-accent.tone-neutral {
  background: #b8b2a6;
}

.task-accent.tone-muted {
  background: #a7aaa2;
}

.task-main {
  flex: 1;
  min-width: 0;
}

.task-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px 12px;
}

.task-question {
  flex: 1 1 200px;
  margin: 0;
  overflow: hidden;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.55;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.task-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 14px;
  margin-top: 7px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.task-time {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.task-time .el-icon {
  color: var(--muted-soft);
  font-size: 12px;
}

.task-keywords {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-progress-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 9px;
}

.task-progress-track {
  flex: 1;
  max-width: 220px;
  height: 5px;
  overflow: hidden;
  border-radius: 999px;
  background: #eee7dc;
}

.task-progress-track > span {
  display: block;
  height: 100%;
  min-width: 0;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--teal-500), var(--teal-300));
  transition: width 0.4s var(--ease);
}

.task-progress-text {
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.task-arrow {
  flex: 0 0 auto;
  color: var(--line-strong);
  font-size: 16px;
  transition: color 0.2s ease, transform 0.2s ease;
}

.task-row:hover .task-arrow {
  color: var(--teal-600);
  transform: translateX(3px);
}

.dashboard-aside {
  min-width: 0;
}

@media (max-width: 1240px) {
  .dashboard-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 1160px) {
  .dashboard-hero {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
    margin-bottom: 24px;
  }

  .hero-copy {
    padding-top: 0;
  }

  .hero-quota {
    max-width: 480px;
  }
}

@media (max-width: 640px) {
  .recent-panel {
    padding: 20px 16px 16px;
  }

  .task-row {
    align-items: flex-start;
    gap: 8px;
    padding: 14px 10px 14px 17px;
  }

  .task-arrow {
    margin-top: 4px;
  }

  .task-progress-track {
    max-width: none;
  }

  .hero-lede {
    font-size: 14.5px;
    line-height: 1.82;
  }

  .hero-actions {
    margin-top: 22px;
  }

  .hero-actions :deep(.el-button) {
    width: 100%;
  }

  .hero-note {
    width: 100%;
  }
}
</style>
