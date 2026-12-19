import {
  createRouter,
  createWebHistory,
  type RouteRecordRaw,
} from 'vue-router'
import AppLayout from '@/layouts/AppLayout.vue'
import AccountPage from '@/pages/AccountPage.vue'
import AdminUsersPage from '@/pages/AdminUsersPage.vue'
import AuthPage from '@/pages/AuthPage.vue'
import DashboardPage from '@/pages/DashboardPage.vue'
import ForbiddenPage from '@/pages/ForbiddenPage.vue'
import ForgotPasswordPage from '@/pages/ForgotPasswordPage.vue'
import NewTaskPage from '@/pages/NewTaskPage.vue'
import NotFoundPage from '@/pages/NotFoundPage.vue'
import ResetPasswordPage from '@/pages/ResetPasswordPage.vue'
import TaskDetailPage from '@/pages/TaskDetailPage.vue'
import VerifyEmailPage from '@/pages/VerifyEmailPage.vue'
import { useAuthStore } from '@/stores/auth'
import { resolveSafeRedirect } from '@/utils/redirect'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: AuthPage,
    meta: { guestOnly: true, title: '登录' },
  },
  {
    path: '/forgot-password',
    name: 'forgot-password',
    component: ForgotPasswordPage,
    meta: { title: '找回密码' },
  },
  {
    path: '/reset-password',
    name: 'reset-password',
    component: ResetPasswordPage,
    meta: { title: '重置密码' },
  },
  {
    path: '/verify-email',
    name: 'verify-email',
    component: VerifyEmailPage,
    meta: { title: '邮箱验证' },
  },
  {
    path: '/',
    component: AppLayout,
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        name: 'dashboard',
        component: DashboardPage,
        meta: { title: '工作台' },
      },
      {
        path: 'tasks/new',
        name: 'task-new',
        component: NewTaskPage,
        meta: { title: '新建研究' },
      },
      {
        path: 'tasks/:id',
        name: 'task-detail',
        component: TaskDetailPage,
        meta: { title: '研究详情' },
      },
      {
        path: 'account',
        name: 'account',
        component: AccountPage,
        meta: { title: '账号设置' },
      },
      {
        path: 'admin/users',
        name: 'admin-users',
        component: AdminUsersPage,
        meta: { requiresAdmin: true, title: '用户管理' },
      },
      {
        path: '403',
        name: 'forbidden',
        component: ForbiddenPage,
        meta: { title: '无访问权限' },
      },
      {
        path: ':pathMatch(.*)*',
        name: 'not-found',
        component: NotFoundPage,
        meta: { title: '页面未找到' },
      },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior(_to, _from, savedPosition) {
    return savedPosition ?? { top: 0 }
  },
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.initialized) await auth.restore()

  if (to.meta.requiresAuth && !auth.isAuthenticated) {
    const query: Record<string, string> = {}
    if (to.fullPath && to.fullPath !== '/') query.redirect = to.fullPath
    return { name: 'login', query }
  }

  if (to.meta.guestOnly && auth.isAuthenticated) {
    const redirect = resolveSafeRedirect(to.query.redirect, '')
    return redirect || { name: 'dashboard' }
  }

  if (to.meta.requiresAdmin && !auth.isAdmin) {
    return { name: 'forbidden' }
  }

  return true
})

router.afterEach((to) => {
  document.title = to.meta.title
    ? `${to.meta.title} · AI4Research`
    : 'AI4Research · 智能文献研究工作台'
})

export default router
