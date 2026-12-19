<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Menu } from '@element-plus/icons-vue'
import AppSidebar from '@/components/AppSidebar.vue'
import BrandLogo from '@/components/BrandLogo.vue'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const auth = useAuthStore()
const sidebarOpen = ref(false)

const mobileInitial = computed(() => {
  const source = (auth.user?.display_name?.trim() || auth.user?.username || '研').trim()
  return Array.from(source)[0]?.toUpperCase() ?? '研'
})

function openSidebar(): void {
  sidebarOpen.value = true
  // 抽屉打开后将焦点移入侧边栏，方便键盘与读屏用户继续操作。
  void nextTick(() => {
    window.requestAnimationFrame(() => {
      document.querySelector<HTMLElement>('#app-sidebar .sidebar-close')?.focus()
    })
  })
}

function closeSidebar(): void {
  sidebarOpen.value = false
}

function handleKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && sidebarOpen.value) closeSidebar()
}

function handleMediaChange(event: MediaQueryListEvent): void {
  if (event.matches) closeSidebar()
}

let desktopMedia: MediaQueryList | null = null

watch(
  () => route.fullPath,
  () => closeSidebar(),
)

watch(sidebarOpen, (isOpen) => {
  document.body.style.overflow = isOpen ? 'hidden' : ''
})

onMounted(() => {
  window.addEventListener('keydown', handleKeydown)
  desktopMedia = window.matchMedia('(min-width: 1024px)')
  desktopMedia.addEventListener('change', handleMediaChange)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
  desktopMedia?.removeEventListener('change', handleMediaChange)
  document.body.style.overflow = ''
})
</script>

<template>
  <div class="app-frame">
    <a class="skip-link" href="#main-content">跳到主要内容</a>

    <Transition name="backdrop">
      <div
        v-if="sidebarOpen"
        class="sidebar-backdrop"
        aria-hidden="true"
        @click="closeSidebar"
      ></div>
    </Transition>

    <AppSidebar id="app-sidebar" :class="{ 'is-open': sidebarOpen }" @close="closeSidebar" />

    <div class="app-main">
      <header class="mobile-topbar">
        <button
          type="button"
          class="menu-button"
          aria-label="打开导航菜单"
          aria-controls="app-sidebar"
          :aria-expanded="sidebarOpen"
          @click="openSidebar"
        >
          <el-icon aria-hidden="true"><Menu /></el-icon>
        </button>
        <RouterLink to="/" class="mobile-brand" aria-label="AI4Research 工作台">
          <BrandLogo size="sm" :show-subtitle="false" />
        </RouterLink>
        <span v-if="auth.user" class="mobile-avatar" aria-hidden="true">{{ mobileInitial }}</span>
      </header>

      <main id="main-content" class="page-container" tabindex="-1">
        <RouterView />
      </main>
    </div>
  </div>
</template>

<style scoped>
.app-frame {
  min-height: 100vh;
}

.skip-link {
  position: fixed;
  top: 10px;
  left: 12px;
  z-index: 200;
  padding: 10px 16px;
  border-radius: 999px;
  background: var(--ink);
  color: #fffdf8;
  font-size: 13px;
  font-weight: 600;
  transform: translateY(-180%);
  transition: transform 0.18s ease;
}

.skip-link:focus {
  color: #fffdf8;
  transform: translateY(0);
}

.app-main {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  margin-left: var(--sidebar-width);
}

.page-container {
  flex: 1;
  width: 100%;
  max-width: calc(var(--content-max) + 96px);
  margin: 0 auto;
  padding: 36px clamp(24px, 4vw, 48px) 56px;
  outline: none;
}

.mobile-topbar {
  display: none;
}

.sidebar-backdrop {
  display: none;
}

@media (max-width: 1023px) {
  .app-main {
    margin-left: 0;
  }

  .mobile-topbar {
    position: sticky;
    top: 0;
    z-index: 60;
    display: flex;
    align-items: center;
    gap: 11px;
    height: 60px;
    padding: 0 clamp(16px, 4vw, 28px);
    border-bottom: 1px solid rgba(213, 201, 182, 0.72);
    background: rgba(247, 243, 235, 0.88);
    backdrop-filter: blur(14px);
  }

  .menu-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 40px;
    height: 40px;
    flex: 0 0 auto;
    padding: 0;
    border: 1px solid var(--line);
    border-radius: 13px;
    background: var(--surface);
    color: var(--ink);
    font-size: 19px;
    cursor: pointer;
    transition: background-color 0.18s ease, border-color 0.18s ease, color 0.18s ease;
  }

  .menu-button:hover {
    border-color: var(--teal-300);
    background: var(--teal-50);
    color: var(--teal-800);
  }

  .mobile-brand {
    display: inline-flex;
    align-items: center;
    min-width: 0;
  }

  .mobile-avatar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    margin-left: auto;
    flex: 0 0 auto;
    border-radius: 11px;
    background: linear-gradient(145deg, #c08a49, #966233);
    color: #fffaf0;
    font-family: var(--font-serif);
    font-size: 15px;
    font-weight: 700;
  }

  .page-container {
    padding: 26px clamp(16px, 4vw, 28px) 44px;
  }

  .sidebar-backdrop {
    position: fixed;
    inset: 0;
    z-index: 90;
    display: block;
    background: rgba(8, 23, 25, 0.5);
    backdrop-filter: blur(3px);
  }
}

@media (max-width: 480px) {
  .page-container {
    padding-top: 22px;
  }
}

.backdrop-enter-active,
.backdrop-leave-active {
  transition: opacity 0.22s ease;
}

.backdrop-enter-from,
.backdrop-leave-to {
  opacity: 0;
}
</style>
