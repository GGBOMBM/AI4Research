import type { Paper, Task } from '@/types'

/** 归一化后端可能返回的 keywords 字段。 */
export function normalizeKeywords(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value
      .filter((item): item is string => typeof item === 'string')
      .map((item) => item.trim())
      .filter(Boolean)
  }
  if (typeof value === 'string') {
    return value
      .split(/[,，、;；\n]+/)
      .map((item) => item.trim())
      .filter(Boolean)
  }
  return []
}

export function normalizeTask(task: Task): Task {
  return {
    ...task,
    keywords: normalizeKeywords(task.keywords),
    progress: typeof task.progress === 'number' && Number.isFinite(task.progress) ? task.progress : 0,
    error: task.error ?? null,
    current_agent: task.current_agent ?? null,
    current_node: task.current_node ?? null,
  }
}

export function parseKeywordInput(raw: string): string[] {
  const seen = new Set<string>()
  const result: string[] = []
  for (const part of raw.split(/[,，、;；\n]+/)) {
    const value = part.trim()
    if (!value) continue
    const key = value.toLocaleLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    result.push(value)
  }
  return result
}

export function authorsToText(authors: Paper['authors']): string {
  if (Array.isArray(authors)) {
    return authors
      .filter((author): author is string => typeof author === 'string' && author.trim().length > 0)
      .map((author) => author.trim())
      .join('、')
  }
  if (typeof authors === 'string') return authors.trim()
  return ''
}

const SOURCE_LABELS: Record<string, string> = {
  openalex: 'OpenAlex',
  crossref: 'Crossref',
  arxiv: 'arXiv',
  semantic_scholar: 'Semantic Scholar',
  'semantic-scholar': 'Semantic Scholar',
  semanticscholar: 'Semantic Scholar',
  pubmed: 'PubMed',
  'pub med': 'PubMed',
  ieee: 'IEEE Xplore',
  acm: 'ACM Digital Library',
  springer: 'Springer',
  elsevier: 'Elsevier',
  sciencedirect: 'ScienceDirect',
  cnki: '中国知网',
  wanfang: '万方',
  biorxiv: 'bioRxiv',
  medrxiv: 'medRxiv',
  google_scholar: 'Google Scholar',
  dblp: 'DBLP',
  core: 'CORE',
  unpaywall: 'Unpaywall',
  doaj: 'DOAJ',
  europe_pmc: 'Europe PMC',
  europepmc: 'Europe PMC',
}

export function getSourceLabel(source: string | null | undefined): string {
  const value = (source ?? '').trim()
  if (!value) return ''
  return SOURCE_LABELS[value.toLowerCase()] ?? value
}

/**
 * 只允许 http / https 外链，避免把 javascript: 等危险协议直接绑定到 href。
 * 也用于将 DOI 拼接成安全的 doi.org 地址。
 */
export function safeExternalUrl(value: string | null | undefined): string | null {
  const raw = (value ?? '').trim()
  if (!raw) return null
  // 仅接受带协议的 http(s) 链接；协议相对的 //host 链接统一升级为 https。
  const candidate = raw.startsWith('//') ? `https:${raw}` : raw
  try {
    const url = new URL(candidate)
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
    return url.href
  } catch {
    return null
  }
}

export function doiUrl(doi: string | null | undefined): string | null {
  const value = (doi ?? '').trim()
  if (!value) return null
  return safeExternalUrl(`https://doi.org/${value.replace(/^https?:\/\/(dx\.)?doi\.org\//i, '')}`)
}

export function getPaperLink(paper: Paper): { label: string; url: string } | null {
  const primary = safeExternalUrl(paper.url)
  if (primary) return { label: '查看论文', url: primary }
  const fallback = doiUrl(paper.doi)
  if (fallback) return { label: '通过 DOI 查看', url: fallback }
  return null
}
