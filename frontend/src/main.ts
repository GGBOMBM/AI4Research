import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import './styles/index.css'
import App from './App.vue'
import router from './router'
import { setUnauthorizedHandler } from './api/http'
import { useAuthStore } from './stores/auth'

async function bootstrap(): Promise<void> {
  const app = createApp(App)
  const pinia = createPinia()
  app.use(pinia)

  const auth = useAuthStore(pinia)
  let redirectingToLogin = false

  // 全局 401 处理：清理会话并跳转登录页，同时避免并发 401 重复跳转。
  setUnauthorizedHandler(() => {
    auth.clearSession()
    if (redirectingToLogin) return
    const current = router.currentRoute.value
    if (!current.matched.length || current.name === 'login') return

    redirectingToLogin = true
    const query: Record<string, string> = { reason: 'expired' }
    if (current.fullPath && current.fullPath !== '/') query.redirect = current.fullPath
    void router
      .replace({ name: 'login', query })
      .finally(() => {
        redirectingToLogin = false
      })
  })

  // 应用启动时用 localStorage 中的 token 调用 /auth/me 恢复会话。
  await auth.restore()

  app.use(router)
  app.use(ElementPlus, { locale: zhCn })
  await router.isReady()
  app.mount('#app')
}

void bootstrap()
