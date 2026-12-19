<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string
    description?: string
    compact?: boolean
  }>(),
  { description: '', compact: false },
)
</script>

<template>
  <div class="empty-state" :class="{ 'is-compact': compact }" role="status">
    <div class="empty-illustration" aria-hidden="true">
      <slot name="icon" />
    </div>
    <h3 class="empty-title">{{ title }}</h3>
    <p v-if="description" class="empty-description">{{ description }}</p>
    <div v-if="$slots.default" class="empty-actions">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 44px 24px 48px;
  text-align: center;
}

.empty-state.is-compact {
  padding: 28px 16px;
}

.empty-illustration {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 74px;
  height: 74px;
  margin-bottom: 18px;
  border: 1px solid #d6e8e4;
  border-radius: 24px;
  background:
    radial-gradient(circle at 30% 24%, rgba(255, 255, 255, 0.85), transparent 52%),
    var(--teal-50);
  color: var(--teal-700);
  font-size: 30px;
  transform: rotate(-3deg);
  box-shadow: 0 18px 30px -24px rgba(15, 118, 110, 0.55);
}

.empty-illustration :deep(.el-icon),
.empty-illustration :deep(svg) {
  width: 30px;
  height: 30px;
  transform: rotate(3deg);
}

.empty-title {
  margin: 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 20px;
  font-weight: 700;
  line-height: 1.4;
}

.empty-state.is-compact .empty-title {
  font-size: 17px;
}

.empty-description {
  max-width: 420px;
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.8;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 10px;
  margin-top: 20px;
}

.empty-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
</style>
