<script setup lang="ts">
import { computed, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Close, House, Plus, Setting, SwitchButton, User } from '@element-plus/icons-vue'
import BrandLogo from './BrandLogo.vue'
import { useAuthStore } from '@/stores/auth'

interface NavItem {
  name: string
  label: string
  to: string
  icon: Component
}

interface NavGroup {
  label: string
  items: NavItem[]
}

const emit = defineEmits<{ close: [] }>()

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const navGroups = computed<NavGroup[]>(() => {
  const groups: NavGroup[] = [
    {
      label: '研究',
      items: [
        { name: 'dashboard', label: '工作台', to: '/', icon: House },
        { name: 'task-new', label: '新建研究', to: '/tasks/new', icon: Plus },
      ],
    },
    {
      label: '账户',
      items: [{ name: 'account', label: '账号设置', to: '/account', icon: User }],
    },
  ]
  if (auth.isAdmin) {
    groups.push({
      label: '管理',
      items: [{ name: 'admin-users', label: '用户管理', to: '/admin/users', icon: Setting }],
    })
  }
  return groups
})

function isActive(name: string): boolean {
  return route.name === name
}

const displayName = computed(() => auth.displayName)
const username = computed(() => auth.user?.username ?? '')
const roleLabel = computed(() => (auth.isAdmin ? '管理员' : '研究者'))
const avatarInitial = computed(() => {
  const source = (auth.user?.display_name?.trim() || auth.user?.username || '研').trim()
  return Array.from(source)[0]?.toUpperCase() ?? '研'
})

const quotaKnown = computed(() => Boolean(auth.quota))
const quotaLimit = computed(() => {
  const raw = auth.quota?.limit
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw <= 0) return 3
  return Math.floor(raw)
})
const quotaRemaining = computed(() => {
  const raw = auth.quota?.remaining
  if (typeof raw !== 'number' || !Number.isFinite(raw)) return 0
  return Math.max(0, Math.min(quotaLimit.value, Math.floor(raw)))
})
const slotCount = computed(() => Math.max(1, Math.min(quotaLimit.value, 6)))
const quotaExhausted = computed(() => quotaKnown.value && quotaRemaining.value === 0)

function logout(): void {
  auth.logout()
  void router.replace({ name: 'login' })
}
</script>

<template>
  <aside class="app-sidebar" aria-label="主导航">
    <div class="sidebar-top">
      <div class="sidebar-brand-row">
        <RouterLink
          to="/"
          class="sidebar-brand"
          aria-label="AI4Research 工作台"
          @click="emit('close')"
        >
          <BrandLogo inverted />
        </RouterLink>
        <button type="button" class="sidebar-close" aria-label="关闭导航" @click="emit('close')">
          <el-icon aria-hidden="true"><Close /></el-icon>
        </button>
      </div>
      <p class="sidebar-caption" aria-hidden="true">AI RESEARCH WORKSTATION</p>
    </div>

    <nav class="sidebar-nav" aria-label="功能导航">
      <template v-for="group in navGroups" :key="group.label">
        <p class="nav-label">{{ group.label }}</p>
        <RouterLink
          v-for="item in group.items"
          :key="item.name"
          :to="item.to"
          class="nav-item"
          :class="{ 'is-active': isActive(item.name) }"
          :aria-current="isActive(item.name) ? 'page' : undefined"
          @click="emit('close')"
        >
          <el-icon class="nav-icon" aria-hidden="true"><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </RouterLink>
      </template>
    </nav>

    <div class="sidebar-spacer" aria-hidden="true"></div>

    <div class="sidebar-footer">
      <div class="sidebar-quota" :class="{ 'is-exhausted': quotaExhausted }">
        <div class="sidebar-quota-head">
          <span>今日额度</span>
          <span class="sidebar-quota-count">
            {{ quotaKnown ? `剩余 ${quotaRemaining} / ${quotaLimit}` : '加载中' }}
          </span>
        </div>
        <div
          class="sidebar-quota-slots"
          role="img"
          :aria-label="quotaKnown ? `今日剩余 ${quotaRemaining} 次，共 ${quotaLimit} 次` : '今日额度加载中'"
        >
          <span
            v-for="slot in slotCount"
            :key="slot"
            class="sidebar-quota-slot"
            :class="{ 'is-available': slot <= quotaRemaining }"
          ></span>
        </div>
      </div>

      <div v-if="auth.user" class="sidebar-user">
        <RouterLink
          to="/account"
          class="user-profile-link"
          :title="`账号设置：${displayName}`"
          :aria-label="`打开账号设置：${displayName}`"
          @click="emit('close')"
        >
          <span class="user-avatar" aria-hidden="true">{{ avatarInitial }}</span>
          <span class="user-copy">
            <span class="user-name" :title="displayName">{{ displayName }}</span>
            <span class="user-meta">@{{ username }} · {{ roleLabel }}</span>
          </span>
        </RouterLink>
        <button
          type="button"
          class="logout-button"
          aria-label="退出登录"
          title="退出登录"
          @click="logout"
        >
          <el-icon aria-hidden="true"><SwitchButton /></el-icon>
        </button>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.app-sidebar {
  position: fixed;
  inset: 0 auto 0 0;
  z-index: 50;
  display: flex;
  flex-direction: column;
  width: var(--sidebar-width);
  padding: 28px 20px 18px;
  overflow-y: auto;
  color: #f5f0e5;
  background:
    radial-gradient(120% 55% at 0% 0%, rgba(38, 112, 106, 0.38), transparent 62%),
    linear-gradient(180deg, #102e2f 0%, #0c2426 56%, #081c1f 100%);
  border-right: 1px solid rgba(255, 255, 255, 0.06);
  box-shadow: 20px 0 50px -44px rgba(4, 22, 24, 0.55);
}

.app-sidebar::before {
  content: "";
  position: absolute;
  top: -130px;
  right: -120px;
  width: 300px;
  height: 300px;
  border: 1px solid rgba(255, 255, 255, 0.055);
  border-radius: 50%;
  box-shadow:
    0 0 0 34px rgba(255, 255, 255, 0.018),
    0 0 0 76px rgba(255, 255, 255, 0.012);
  pointer-events: none;
}

.sidebar-top,
.sidebar-nav,
.sidebar-footer {
  position: relative;
  z-index: 1;
}

.sidebar-brand-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 5px;
}

.sidebar-brand {
  display: inline-flex;
  border-radius: 14px;
}

.sidebar-caption {
  margin-top: 19px;
  padding: 0 7px;
  color: rgba(247, 242, 231, 0.34);
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.2em;
  line-height: 1.4;
}

.sidebar-close {
  display: none;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex: 0 0 auto;
  border: 1px solid rgba(255, 255, 255, 0.13);
  border-radius: 11px;
  background: transparent;
  color: rgba(247, 242, 231, 0.72);
  font-size: 16px;
  cursor: pointer;
}

.sidebar-close:hover {
  background: rgba(255, 255, 255, 0.08);
}

.sidebar-nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 32px;
}

.nav-label {
  margin: 0 12px 7px;
  color: rgba(247, 242, 231, 0.34);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.16em;
  line-height: 1.4;
}

.nav-label:not(:first-child) {
  margin-top: 20px;
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 11px 13px;
  border-radius: 13px;
  color: rgba(247, 242, 231, 0.68);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.4;
  transition: background-color 0.2s ease, color 0.2s ease;
}

.nav-item:hover {
  background: rgba(255, 255, 255, 0.055);
  color: #fbf7ed;
}

.nav-item.is-active {
  background: linear-gradient(90deg, rgba(98, 190, 176, 0.2), rgba(98, 190, 176, 0.07));
  box-shadow: inset 0 0 0 1px rgba(152, 217, 207, 0.13);
  color: #fdf9ef;
  font-weight: 600;
}

.nav-item.is-active::before {
  content: "";
  position: absolute;
  top: 10px;
  bottom: 10px;
  left: -20px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: linear-gradient(180deg, #8fd3c7, #d9a35b);
}

.nav-icon {
  font-size: 17px;
  color: rgba(247, 242, 231, 0.5);
}

.nav-item.is-active .nav-icon {
  color: #a5ded4;
}

.sidebar-spacer {
  flex: 1;
  min-height: 26px;
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.sidebar-quota {
  padding: 12px 13px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 15px;
  background: rgba(255, 255, 255, 0.045);
}

.sidebar-quota-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: rgba(247, 242, 231, 0.52);
  font-size: 11px;
  letter-spacing: 0.04em;
  line-height: 1.5;
}

.sidebar-quota-count {
  color: rgba(247, 242, 231, 0.84);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.sidebar-quota.is-exhausted .sidebar-quota-count {
  color: #f1d3a8;
}

.sidebar-quota-slots {
  display: flex;
  gap: 5px;
  margin-top: 9px;
}

.sidebar-quota-slot {
  flex: 1;
  height: 5px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.1);
  transition: background-color 0.25s ease;
}

.sidebar-quota-slot.is-available {
  background: linear-gradient(90deg, #8ad3c8, #3fa99d);
}

.sidebar-user {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 14px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.user-profile-link {
  display: flex;
  align-items: center;
  flex: 1;
  gap: 10px;
  min-width: 0;
  padding: 5px 6px;
  border-radius: 12px;
  color: inherit;
  transition: background-color 0.18s ease;
}

.user-profile-link:hover {
  background: rgba(255, 255, 255, 0.055);
}

.user-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  border-radius: 12px;
  background: linear-gradient(145deg, #c08a49, #966233);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.16);
  color: #fffaf0;
  font-family: var(--font-serif);
  font-size: 16px;
  font-weight: 700;
}

.user-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  line-height: 1.35;
}

.user-name {
  overflow: hidden;
  color: rgba(247, 242, 231, 0.92);
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-meta {
  margin-top: 2px;
  overflow: hidden;
  color: rgba(247, 242, 231, 0.42);
  font-size: 10.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.logout-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex: 0 0 auto;
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.035);
  color: rgba(247, 242, 231, 0.58);
  font-size: 15px;
  cursor: pointer;
  transition: background-color 0.18s ease, border-color 0.18s ease, color 0.18s ease;
}

.logout-button:hover {
  border-color: rgba(227, 191, 141, 0.35);
  background: rgba(192, 138, 73, 0.18);
  color: #f5dfc0;
}

@media (max-width: 1023px) {
  .app-sidebar {
    z-index: 100;
    width: min(302px, 86vw);
    padding: 24px 18px 18px;
    transform: translateX(-104%);
    visibility: hidden;
    transition: transform 0.28s var(--ease), visibility 0.28s ease;
    box-shadow: 28px 0 80px -10px rgba(4, 20, 22, 0.55);
  }

  .app-sidebar.is-open {
    transform: translateX(0);
    visibility: visible;
  }

  .sidebar-close {
    display: inline-flex;
  }
}
</style>
