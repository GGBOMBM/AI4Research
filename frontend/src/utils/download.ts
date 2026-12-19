const MAX_FILENAME_LENGTH = 180

function sanitizeFilename(raw: string): string {
  // 只保留最后一段文件名，并移除控制字符、路径分隔符和常见非法字符。
  const base = raw.split(/[\\/]/).pop() ?? ''
  const cleaned = base
    .replace(/[\u0000-\u001f\u007f<>:"|?*]/g, '_')
    .replace(/\s+/g, ' ')
    .trim()
  if (!cleaned || cleaned === '.' || cleaned === '..') return ''
  if (cleaned.length <= MAX_FILENAME_LENGTH) return cleaned

  // 过长时尽量保留扩展名，避免截断成难辨认的文件名。
  const dot = cleaned.lastIndexOf('.')
  const extension = dot > 0 && cleaned.length - dot <= 12 ? cleaned.slice(dot) : ''
  return `${cleaned.slice(0, MAX_FILENAME_LENGTH - extension.length)}${extension}`
}

/**
 * 从 Content-Disposition 中解析下载文件名。
 * 优先 RFC 5987 的 filename*，其次普通 filename；无法解析或文件名非法时使用 fallback。
 */
export function parseContentDispositionFilename(
  header: string | null | undefined,
  fallback: string,
): string {
  if (header) {
    const encoded = /filename\*\s*=\s*([^;]+)/i.exec(header)
    if (encoded?.[1]) {
      const value = encoded[1].trim().replace(/^"|"$/g, '')
      const pieces = value.split("'")
      if (pieces.length >= 3) {
        const encodedName = pieces.slice(2).join("'")
        try {
          const decoded = decodeURIComponent(encodedName)
          const safe = sanitizeFilename(decoded)
          if (safe) return safe
        } catch {
          // 无效的 filename* 编码：继续尝试普通 filename 或 fallback。
        }
      }
    }

    const plain = /filename\s*=\s*"((?:\\.|[^"\\])*)"|filename\s*=\s*([^;]+)/i.exec(header)
    if (plain) {
      const rawValue = plain[1] ?? plain[2] ?? ''
      const unescaped = rawValue
        .trim()
        .replace(/^"|"$/g, '')
        .replace(/\\(["\\])/g, '$1')
      const safe = sanitizeFilename(unescaped)
      if (safe) return safe
    }
  }

  return sanitizeFilename(fallback) || 'download'
}

/** 通过临时 object URL 触发浏览器下载，不离开当前页面。 */
export function triggerBlobDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = objectUrl
  anchor.download = sanitizeFilename(filename) || 'download'
  anchor.rel = 'noopener'
  anchor.style.display = 'none'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  // 给浏览器留出开始读取 Blob 的时间，随后释放 object URL。
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
}
