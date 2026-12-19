import DOMPurify from 'dompurify'
import { marked } from 'marked'

let sanitizerHookInstalled = false

function installSanitizerHook(): void {
  if (sanitizerHookInstalled) return
  sanitizerHookInstalled = true

  DOMPurify.addHook('afterSanitizeAttributes', (node) => {
    if (node.tagName === 'A') {
      const href = node.getAttribute('href') ?? ''
      if (href && !href.startsWith('#')) {
        node.setAttribute('target', '_blank')
        node.setAttribute('rel', 'noreferrer noopener')
      } else {
        node.removeAttribute('target')
      }
    }
    if (node.tagName === 'IMG') {
      node.setAttribute('loading', 'lazy')
      node.setAttribute('referrerpolicy', 'no-referrer')
    }
  })
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

/** 将宽表格包进可滚动的容器，避免移动端撑破页面。输入必须已经过 DOMPurify。 */
function wrapTables(html: string): string {
  const template = document.createElement('template')
  template.innerHTML = html
  const tables = Array.from(template.content.querySelectorAll('table'))
  for (const table of tables) {
    if (table.parentElement?.classList.contains('table-scroll')) continue
    const wrapper = document.createElement('div')
    wrapper.className = 'table-scroll'
    wrapper.setAttribute('tabindex', '0')
    wrapper.setAttribute('role', 'region')
    wrapper.setAttribute('aria-label', '综述表格，可横向滚动')
    table.replaceWith(wrapper)
    wrapper.appendChild(table)
  }
  return template.innerHTML
}

/**
 * Markdown -> 安全 HTML。
 * 使用 marked 解析、DOMPurify 清洗，并为外链添加 target/rel；绝不直接注入未清洗内容。
 */
export function renderMarkdown(markdown: string): string {
  installSanitizerHook()

  let rawHtml: string
  try {
    // breaks: true 让模型输出 / 参考文献中的单行换行在页面上保留下来，阅读体验更清晰。
    rawHtml = marked.parse(markdown, { gfm: true, breaks: true, async: false }) as string
  } catch {
    rawHtml = `<p>${escapeHtml(markdown)}</p>`
  }
  if (typeof rawHtml !== 'string') rawHtml = String(rawHtml)

  const sanitized = DOMPurify.sanitize(rawHtml, {
    USE_PROFILES: { html: true },
    SANITIZE_NAMED_PROPS: true,
    ADD_ATTR: ['target', 'rel'],
    FORBID_TAGS: [
      'style',
      'form',
      'input',
      'button',
      'textarea',
      'select',
      'option',
      'iframe',
      'object',
      'embed',
      'link',
      'meta',
      'base',
    ],
    FORBID_ATTR: ['style', 'srcset'],
  }) as string

  return wrapTables(sanitized)
}
