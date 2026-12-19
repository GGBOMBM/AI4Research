<script setup lang="ts">
import { computed } from 'vue'
import { Clock, Refresh, Tickets, WarningFilled } from '@element-plus/icons-vue'
import type { Quota } from '@/types'
import { formatQuotaReset } from '@/utils/datetime'

const props = withDefaults(
  defineProps<{
    quota: Quota | null
    loading?: boolean
    error?: string
  }>(),
  { loading: false, error: '' },
)

const emit = defineEmits<{ retry: [] }>()

const limit = computed(() => {
  const raw = props.quota?.limit
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw <= 0) return 3
  return Math.floor(raw)
})

const remaining = computed(() => {
  const raw = props.quota?.remaining
  if (typeof raw !== 'number' || !Number.isFinite(raw)) return 0
  return Math.max(0, Math.min(limit.value, Math.floor(raw)))
})

const used = computed(() => {
  const raw = props.quota?.used
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    return Math.max(0, Math.min(limit.value, Math.floor(raw)))
  }
  return Math.max(0, limit.value - remaining.value)
})

const slotCount = computed(() => Math.max(1, Math.min(limit.value, 8)))
const exhausted = computed(() => Boolean(props.quota) && remaining.value === 0)
const resetText = computed(() => formatQuotaReset(props.quota?.resets_at))
</script>

<template>
  <section
    class="quota-card"
    :class="{ 'is-exhausted': exhausted }"
    aria-label="今日研究额度"
    :aria-busy="loading && !quota ? 'true' : 'false'"
  >
    <div class="quota-orbit" aria-hidden="true"></div>

    <header class="quota-head">
      <p class="quota-eyebrow">
        <el-icon aria-hidden="true"><Tickets /></el-icon>
        <span>今日研究额度</span>
      </p>
      <span v-if="quota" class="quota-chip">{{ exhausted ? '已用完' : '可用' }}</span>
    </header>

    <template v-if="quota">
      <div class="quota-main">
        <div
          class="quota-number"
          :aria-label="`今日剩余 ${remaining} 次，共 ${limit} 次研究额度`"
        >
          <strong aria-hidden="true">{{ remaining }}</strong>
          <span aria-hidden="true">/ {{ limit }} 次</span>
        </div>
        <div class="quota-slots" aria-hidden="true">
          <span
            v-for="slot in slotCount"
            :key="slot"
            class="quota-slot"
            :class="{ 'is-available': slot <= remaining }"
          ></span>
        </div>
      </div>

      <div class="quota-legend">
        <span>已用 {{ used }}</span>
        <span class="legend-sep" aria-hidden="true">·</span>
        <span>剩余 {{ remaining }}</span>
      </div>

      <p class="quota-reset">
        <el-icon aria-hidden="true"><Clock /></el-icon>
        <span v-if="exhausted">今日额度已用完，将于 {{ resetText }}（北京时间）重置</span>
        <span v-else>额度将于 {{ resetText }}（北京时间）重置</span>
      </p>

      <p v-if="error" class="quota-stale">
        <span>额度刷新失败，当前显示的是上次结果。</span>
        <button type="button" class="quota-retry-link" @click="emit('retry')">重试</button>
      </p>
    </template>

    <div v-else-if="loading" class="quota-loading">
      <span class="visually-hidden">正在加载今日额度</span>
      <div class="quota-skel quota-skel-number" aria-hidden="true"></div>
      <div class="quota-skel quota-skel-line" aria-hidden="true"></div>
      <div class="quota-skel quota-skel-line short" aria-hidden="true"></div>
    </div>

    <div v-else class="quota-error" role="alert">
      <el-icon aria-hidden="true"><WarningFilled /></el-icon>
      <p>{{ error || '暂时无法获取今日额度。' }}</p>
      <button type="button" class="quota-retry-button" @click="emit('retry')">
        <el-icon aria-hidden="true"><Refresh /></el-icon>
        <span>重新加载额度</span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.quota-card {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 100%;
  padding: 24px 24px 20px;
  overflow: hidden;
  border-radius: 24px;
  background:
    radial-gradient(130% 100% at 100% 0%, rgba(66, 169, 157, 0.22), transparent 48%),
    linear-gradient(155deg, #123f3d 0%, #0c2c2e 58%, #081f22 100%);
  color: #f7f2e7;
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.07),
    0 28px 52px -36px rgba(8, 42, 41, 0.85);
}

.quota-orbit {
  position: absolute;
  top: -92px;
  right: -66px;
  width: 208px;
  height: 208px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 50%;
  box-shadow:
    0 0 0 28px rgba(255, 255, 255, 0.026),
    0 0 0 58px rgba(255, 255, 255, 0.018);
  pointer-events: none;
}

.quota-head {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.quota-eyebrow {
  display: flex;
  align-items: center;
  gap: 7px;
  color: rgba(247, 242, 231, 0.68);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.13em;
}

.quota-eyebrow .el-icon {
  font-size: 14px;
  color: var(--gold-300);
}

.quota-chip {
  flex: 0 0 auto;
  padding: 3px 10px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.07);
  color: rgba(247, 242, 231, 0.82);
  font-size: 11px;
  font-weight: 600;
  line-height: 1.5;
}

.quota-number strong {
  color: #fdf8ed;
}

.is-exhausted .quota-chip {
  border-color: rgba(227, 191, 141, 0.4);
  background: rgba(192, 138, 73, 0.18);
  color: #f1d3a8;
}

.quota-main {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-top: 14px;
}

.quota-number {
  display: flex;
  align-items: baseline;
  gap: 9px;
  min-width: 0;
}

.quota-number strong {
  font-family: var(--font-serif);
  font-size: clamp(3.2rem, 4.2vw, 4rem);
  font-weight: 700;
  line-height: 0.92;
  letter-spacing: -0.045em;
}

.is-exhausted .quota-number strong {
  color: #f1d3a8;
}

.quota-number span {
  color: rgba(247, 242, 231, 0.6);
  font-size: 12.5px;
  letter-spacing: 0.03em;
  white-space: nowrap;
}

.quota-slots {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
  padding-bottom: 7px;
}

.quota-slot {
  display: block;
  width: 21px;
  height: 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.12);
  transition: background-color 0.25s ease, box-shadow 0.25s ease;
}

.quota-slot.is-available {
  background: linear-gradient(90deg, #8ad3c8, #3fa99d);
  box-shadow: 0 0 14px -3px rgba(122, 200, 189, 0.55);
}

.quota-legend {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  color: rgba(247, 242, 231, 0.72);
  font-size: 12.5px;
}

.legend-sep {
  color: rgba(247, 242, 231, 0.3);
}

.quota-reset {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: auto;
  padding-top: 18px;
  color: rgba(247, 242, 231, 0.55);
  font-size: 12px;
  line-height: 1.6;
}

.quota-reset .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  font-size: 13px;
}

.quota-stale {
  position: relative;
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  color: #f1d3a8;
  font-size: 11.5px;
  line-height: 1.6;
}

.quota-retry-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: #f7f2e7;
  font-size: inherit;
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}

/* 加载 / 错误状态 */

.quota-loading {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 20px;
}

.quota-skel {
  border-radius: 8px;
  background: rgba(247, 242, 231, 0.12);
  animation: quota-breathe 1.6s ease-in-out infinite;
}

.quota-skel-number {
  width: 112px;
  height: 52px;
  margin-bottom: 6px;
  border-radius: 12px;
}

.quota-skel-line {
  width: 86%;
  height: 11px;
}

.quota-skel-line.short {
  width: 58%;
}

@keyframes quota-breathe {
  50% {
    background: rgba(247, 242, 231, 0.2);
  }
}

.quota-error {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  margin-top: 18px;
  color: rgba(247, 242, 231, 0.74);
  font-size: 13px;
  line-height: 1.7;
}

.quota-error > .el-icon {
  font-size: 20px;
  color: var(--gold-300);
}

.quota-retry-button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.08);
  color: #f7f2e7;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.4;
  cursor: pointer;
  transition: background-color 0.18s ease, border-color 0.18s ease;
}

.quota-retry-button:hover {
  border-color: rgba(255, 255, 255, 0.35);
  background: rgba(255, 255, 255, 0.14);
}

.quota-error :deep(.el-icon),
.quota-retry-button .el-icon {
  flex: 0 0 auto;
}

@media (max-width: 420px) {
  .quota-card {
    padding: 20px 18px 18px;
  }

  .quota-main {
    align-items: center;
  }

  .quota-slot {
    width: 16px;
  }
}
</style>
