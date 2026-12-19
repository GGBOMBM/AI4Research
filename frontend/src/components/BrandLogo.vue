<script setup lang="ts">
withDefaults(
  defineProps<{
    inverted?: boolean
    size?: 'sm' | 'md' | 'lg'
    showSubtitle?: boolean
    compact?: boolean
  }>(),
  {
    inverted: false,
    size: 'md',
    showSubtitle: true,
    compact: false,
  },
)
</script>

<template>
  <span class="brand-logo" :class="[`brand-${size}`, { 'is-inverted': inverted }]">
    <span class="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path
          d="M14.5 34.5 23 14h2.6l8.8 20.5"
          stroke="currentColor"
          stroke-width="3"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
        <path
          d="M19 27.5h10.5"
          stroke="currentColor"
          stroke-width="3"
          stroke-linecap="round"
        />
        <circle cx="38" cy="11" r="4.2" fill="#D9A35B" />
      </svg>
    </span>
    <span v-if="!compact" class="brand-copy">
      <span class="brand-name">AI4Research</span>
      <span v-if="showSubtitle" class="brand-tagline">智能文献研究工作台</span>
    </span>
  </span>
</template>

<style scoped>
.brand-logo {
  display: inline-flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
  color: var(--ink);
}

.brand-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  border-radius: 12px;
  background: linear-gradient(145deg, #12837a 0%, #0a4f4a 100%);
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.14),
    0 10px 20px -14px rgba(8, 42, 41, 0.7);
  color: #f7f3e8;
}

.brand-mark svg {
  display: block;
  width: 100%;
  height: 100%;
}

.brand-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.1;
}

.brand-name {
  color: inherit;
  font-family: var(--font-serif);
  font-size: 1.28rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  white-space: nowrap;
}

.brand-tagline {
  margin-top: 5px;
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.14em;
  white-space: nowrap;
}

.brand-sm .brand-mark {
  width: 32px;
  height: 32px;
  border-radius: 10px;
}

.brand-sm .brand-name {
  font-size: 1.04rem;
}

.brand-sm .brand-tagline {
  margin-top: 3px;
  font-size: 9.5px;
}

.brand-lg .brand-mark {
  width: 46px;
  height: 46px;
  border-radius: 14px;
}

.brand-lg .brand-name {
  font-size: 1.54rem;
}

.brand-lg .brand-tagline {
  font-size: 11px;
}

.brand-logo.is-inverted {
  color: #f8f3e8;
}

.brand-logo.is-inverted .brand-tagline {
  color: rgba(247, 242, 231, 0.55);
}
</style>
