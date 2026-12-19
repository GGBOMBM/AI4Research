<script setup lang="ts">
import { computed } from 'vue'
import { getTaskStatusMeta } from '@/utils/taskStatus'

const props = withDefaults(
  defineProps<{
    status: string | null | undefined
    size?: 'sm' | 'md'
  }>(),
  { size: 'md' },
)

const meta = computed(() => getTaskStatusMeta(props.status))
</script>

<template>
  <span
    class="task-status-badge"
    :class="[`tone-${meta.tone}`, `size-${size}`]"
    :title="meta.description"
  >
    <span class="status-dot" aria-hidden="true"></span>
    <span>{{ meta.label }}</span>
  </span>
</template>

<style scoped>
.task-status-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  flex: 0 0 auto;
  padding: 4px 10px 4px 9px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-family: var(--font-sans);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
  white-space: nowrap;
}

.size-sm {
  gap: 5px;
  padding: 2px 8px 2px 7px;
  font-size: 11.5px;
}

.status-dot {
  width: 6px;
  height: 6px;
  flex: 0 0 auto;
  border-radius: 50%;
  background: currentColor;
}

.tone-neutral {
  border-color: var(--line);
  background: #f5f0e7;
  color: #59605c;
}

.tone-progress {
  border-color: #c8e4de;
  background: var(--teal-50);
  color: var(--teal-800);
}

.tone-progress .status-dot {
  background: var(--teal-500);
  animation: status-pulse 1.9s ease-out infinite;
}

.tone-success {
  border-color: #cfe6da;
  background: var(--success-50);
  color: var(--success-600);
}

.tone-warning {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.tone-danger {
  border-color: #efd2cb;
  background: var(--danger-50);
  color: var(--danger-600);
}

.tone-muted {
  border-color: var(--line);
  background: #f1eee8;
  color: #777d76;
}

@keyframes status-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba(24, 140, 130, 0.36);
  }
  70% {
    box-shadow: 0 0 0 5px rgba(24, 140, 130, 0);
  }
  100% {
    box-shadow: 0 0 0 0 rgba(24, 140, 130, 0);
  }
}
</style>
