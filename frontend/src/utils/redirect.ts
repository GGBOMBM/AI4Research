/**
 * 仅允许站内绝对路径作为登录后的跳转目标，避免开放重定向。
 */
export function resolveSafeRedirect(raw: unknown, fallback = '/'): string {
  const candidate = Array.isArray(raw) ? raw[0] : raw
  if (typeof candidate !== 'string') return fallback
  const value = candidate.trim()
  if (!value.startsWith('/')) return fallback
  if (value.startsWith('//') || value.startsWith('/\\') || value.includes('\\')) return fallback
  if (value === '/login' || value.startsWith('/login?') || value.startsWith('/login/')) return fallback
  if (/[\u0000-\u001f]/.test(value)) return fallback
  return value
}
