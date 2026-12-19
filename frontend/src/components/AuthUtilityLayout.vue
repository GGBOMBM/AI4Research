<script setup lang="ts">
import { ArrowLeft } from '@element-plus/icons-vue'
import BrandLogo from '@/components/BrandLogo.vue'

withDefaults(
  defineProps<{
    eyebrow?: string
    title: string
    subtitle?: string
  }>(),
  {
    eyebrow: '账户',
    subtitle: '',
  },
)
</script>

<template>
  <div class="utility-page">
    <div class="utility-orbit orbit-one" aria-hidden="true"></div>
    <div class="utility-orbit orbit-two" aria-hidden="true"></div>

    <div class="utility-shell">
      <header class="utility-brand">
        <BrandLogo />
      </header>

      <main class="panel utility-card">
        <header class="utility-head">
          <p class="eyebrow">
            <span class="eyebrow-dot" aria-hidden="true"></span>
            <span>{{ eyebrow }}</span>
          </p>
          <h1>{{ title }}</h1>
          <p v-if="subtitle" class="panel-subtitle">{{ subtitle }}</p>
        </header>

        <slot />
      </main>

      <footer class="utility-foot">
        <RouterLink :to="{ name: 'login' }" class="utility-back">
          <el-icon aria-hidden="true"><ArrowLeft /></el-icon>
          <span>返回登录</span>
        </RouterLink>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.utility-page {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: clamp(24px, 5vw, 64px) clamp(16px, 4vw, 40px);
  overflow: hidden;
  background:
    radial-gradient(1000px 520px at 4% -10%, rgba(15, 118, 110, 0.12), transparent 60%),
    radial-gradient(900px 520px at 100% 104%, rgba(192, 138, 73, 0.14), transparent 60%),
    var(--bg);
}

.utility-orbit {
  position: absolute;
  border: 1px solid rgba(15, 118, 110, 0.08);
  border-radius: 50%;
  pointer-events: none;
}

.orbit-one {
  top: -170px;
  right: -130px;
  width: 360px;
  height: 360px;
  box-shadow:
    0 0 0 42px rgba(15, 118, 110, 0.025),
    0 0 0 88px rgba(15, 118, 110, 0.015);
}

.orbit-two {
  bottom: -150px;
  left: -110px;
  width: 280px;
  height: 280px;
  border-color: rgba(192, 138, 73, 0.14);
  box-shadow: 0 0 0 36px rgba(192, 138, 73, 0.025);
}

.utility-shell {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 540px;
}

.utility-brand {
  display: flex;
  justify-content: center;
  margin-bottom: 22px;
}

.utility-card {
  position: relative;
  padding: 30px 32px 28px;
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-md);
}

.utility-head .eyebrow {
  margin-bottom: 10px;
}

.utility-head h1 {
  font-family: var(--font-serif);
  font-size: clamp(1.8rem, 3vw, 2.2rem);
  letter-spacing: -0.02em;
  line-height: 1.25;
}

.utility-head .panel-subtitle {
  margin-top: 8px;
}

.utility-foot {
  margin-top: 18px;
  text-align: center;
}

.utility-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--muted);
  font-size: 12.5px;
  font-weight: 600;
}

.utility-back:hover {
  color: var(--teal-700);
}

.utility-card :deep(.el-form-item) {
  margin-bottom: 16px;
}

.utility-card :deep(.el-form-item__label) {
  font-size: 12.5px;
}

.utility-card :deep(.el-input__wrapper) {
  min-height: 44px;
}

@media (max-width: 560px) {
  .utility-shell {
    max-width: 440px;
  }

  .utility-card {
    padding: 24px 20px 22px;
  }
}
</style>
