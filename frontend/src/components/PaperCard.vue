<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight, Link, Reading } from '@element-plus/icons-vue'
import type { CitationReportItem, Paper } from '@/types'
import {
  authorsToText,
  doiUrl,
  getPaperLink,
  getSourceLabel,
  safeExternalUrl,
} from '@/utils/format'

const props = defineProps<{
  paper: Paper
  citation?: CitationReportItem | null
}>()

const expanded = ref(false)

const title = computed(() => (props.paper.title ?? '').trim() || '未命名文献')
const authorLine = computed(() => authorsToText(props.paper.authors) || '作者信息暂缺')
const yearText = computed(() => {
  const value = props.paper.year
  if (value === null || value === undefined || value === '' || value === 0 || value === '0') {
    return ''
  }
  return String(value)
})
const venueText = computed(() => (props.paper.venue ?? '').trim())
const sourceText = computed(() => getSourceLabel(props.paper.source))
const abstractText = computed(() => (props.paper.abstract ?? '').trim())
const primaryLink = computed(() => getPaperLink(props.paper))
const doiLink = computed(() => doiUrl(props.paper.doi))
const showDoiLink = computed(
  () => Boolean(doiLink.value) && doiLink.value !== primaryLink.value?.url,
)
const paperAnchorId = computed(() => `paper-${String(props.paper.index ?? '')}`)
const displayIndex = computed(() => {
  const index = props.paper.index
  if (typeof index === 'number' && Number.isFinite(index)) return String(index)
  return String(index ?? '')
})

const cited = computed(() => {
  if (props.citation) return Boolean(props.citation.cited)
  return Boolean(props.paper.cited)
})
const hasCitationInfo = computed(() => Boolean(props.citation) || typeof props.paper.cited === 'boolean')
const verified = computed(() => {
  if (props.citation) return Boolean(props.citation.verified)
  return Boolean(props.paper.verified)
})
const hasVerificationInfo = computed(
  () => Boolean(props.citation) || typeof props.paper.verified === 'boolean',
)

const evidenceLevel = computed<'fulltext' | 'abstract' | null>(() => {
  const raw = props.paper.evidence_level
  const value = typeof raw === 'string' ? raw.toLowerCase() : ''
  if (value === 'fulltext' || value === 'abstract') return value
  return null
})
const fulltextChars = computed<number | null>(() => {
  const value = props.paper.fulltext_chars
  const numeric =
    typeof value === 'number'
      ? value
      : typeof value === 'string' && value.trim()
        ? Number(value)
        : Number.NaN
  return Number.isFinite(numeric) && numeric > 0 ? numeric : null
})
const evidenceLabel = computed(() => {
  if (evidenceLevel.value === 'fulltext') return '全文证据'
  if (evidenceLevel.value === 'abstract') return '摘要证据'
  return ''
})
const evidenceTitle = computed(() => {
  if (evidenceLevel.value === 'fulltext') {
    return fulltextChars.value === null
      ? '已解析开放获取 PDF 全文'
      : `已解析开放获取 PDF 全文，约 ${fulltextChars.value.toLocaleString('zh-CN')} 字符`
  }
  if (evidenceLevel.value === 'abstract') return '未获取到可用全文，使用摘要作为证据'
  return ''
})

const linkUrl = computed(() => {
  const primary = primaryLink.value
  return primary ? safeExternalUrl(primary.url) : null
})
</script>

<template>
  <article :id="paperAnchorId" class="paper-card">
    <header class="paper-top">
      <span class="paper-index" aria-label="文献序号">#{{ displayIndex }}</span>
      <div class="paper-badges">
        <span
          v-if="evidenceLabel"
          class="paper-badge"
          :class="evidenceLevel === 'fulltext' ? 'is-fulltext' : 'is-abstract'"
          :title="evidenceTitle"
        >
          {{ evidenceLabel }}
        </span>
        <template v-if="hasCitationInfo">
          <span class="paper-badge" :class="cited ? 'is-cited' : 'is-plain'">
            {{ cited ? '已引用' : '未引用' }}
          </span>
        </template>
        <template v-if="hasVerificationInfo && (!hasCitationInfo || cited)">
          <span class="paper-badge" :class="verified ? 'is-verified' : 'is-unverified'">
            {{ verified ? '已核验' : '未核验' }}
          </span>
        </template>
      </div>
    </header>

    <h3 class="paper-title" :title="title">{{ title }}</h3>

    <p class="paper-authors" :title="authorLine">{{ authorLine }}</p>

    <p class="paper-meta">
      <span v-if="yearText">{{ yearText }}</span>
      <span v-if="venueText" class="paper-venue" :title="venueText">{{ venueText }}</span>
      <span v-if="sourceText" class="paper-source">{{ sourceText }}</span>
    </p>

    <div v-if="abstractText" class="paper-abstract">
      <button
        type="button"
        class="abstract-toggle"
        :aria-expanded="expanded"
        :aria-controls="`${paperAnchorId}-abstract`"
        @click="expanded = !expanded"
      >
        <el-icon aria-hidden="true"><Reading /></el-icon>
        <span>{{ expanded ? '收起摘要' : '展开摘要' }}</span>
        <span class="abstract-caret" :class="{ 'is-open': expanded }" aria-hidden="true">⌄</span>
      </button>
      <p v-show="expanded" :id="`${paperAnchorId}-abstract`" class="abstract-text">
        {{ abstractText }}
      </p>
    </div>

    <footer class="paper-links">
      <a
        v-if="linkUrl"
        class="paper-link primary"
        :href="linkUrl"
        target="_blank"
        rel="noreferrer noopener"
      >
        <span>{{ primaryLink?.label || '查看论文' }}</span>
        <el-icon aria-hidden="true"><ArrowRight /></el-icon>
      </a>
      <a
        v-if="showDoiLink && doiLink"
        class="paper-link"
        :href="doiLink"
        target="_blank"
        rel="noreferrer noopener"
      >
        <el-icon aria-hidden="true"><Link /></el-icon>
        <span>DOI</span>
      </a>
      <span v-if="!linkUrl && !doiLink" class="paper-no-link">暂无可用链接</span>
    </footer>
  </article>
</template>

<style scoped>
.paper-card {
  padding: 15px 16px 13px;
  border: 1px solid var(--line-soft);
  border-radius: 16px;
  background: #fffefb;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.paper-card:hover {
  border-color: var(--line-strong);
  box-shadow: 0 14px 26px -24px rgba(15, 35, 38, 0.45);
}

.paper-card:target {
  border-color: var(--teal-400);
  box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.12);
}

.paper-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 7px;
}

.paper-index {
  flex: 0 0 auto;
  color: var(--gold-600);
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.03em;
}

.paper-badges {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 5px;
}

.paper-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.65;
  white-space: nowrap;
}

.paper-badge.is-fulltext {
  border-color: #c8e4de;
  background: var(--teal-50);
  color: var(--teal-700);
}

.paper-badge.is-abstract {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.paper-badge.is-cited {
  border-color: #c8e4de;
  background: var(--teal-50);
  color: var(--teal-700);
}

.paper-badge.is-plain {
  border-color: var(--line);
  background: #f6f2ea;
  color: var(--muted);
}

.paper-badge.is-verified {
  border-color: #cfe6da;
  background: var(--success-50);
  color: var(--success-600);
}

.paper-badge.is-unverified {
  border-color: #eeddc3;
  background: var(--warning-50);
  color: var(--warning-600);
}

.paper-title {
  margin: 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.55;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.paper-authors {
  margin-top: 6px;
  color: var(--ink-soft);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.paper-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 9px;
  margin-top: 6px;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.6;
}

.paper-meta > span {
  position: relative;
}

.paper-meta > span + span::before {
  content: "·";
  position: absolute;
  left: -6px;
  color: var(--line-strong);
}

.paper-venue {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.paper-source {
  padding: 0 6px;
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.7;
}

.paper-source::before {
  display: none;
}

.paper-abstract {
  margin-top: 9px;
}

.abstract-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--teal-700);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.6;
  cursor: pointer;
}

.abstract-toggle:hover {
  color: var(--teal-900);
}

.abstract-toggle .el-icon {
  font-size: 13px;
}

.abstract-caret {
  display: inline-block;
  margin-left: 1px;
  font-size: 12px;
  line-height: 1;
  transition: transform 0.2s ease;
}

.abstract-caret.is-open {
  transform: rotate(180deg);
}

.abstract-text {
  margin-top: 7px;
  padding: 9px 11px;
  border-left: 2px solid var(--teal-100);
  border-radius: 0 10px 10px 0;
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 12px;
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.paper-links {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px 12px;
  margin-top: 11px;
  padding-top: 10px;
  border-top: 1px dashed var(--line);
}

.paper-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--teal-700);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
  transition: color 0.18s ease, gap 0.18s ease;
}

.paper-link:hover {
  color: var(--teal-900);
  gap: 7px;
}

.paper-link .el-icon {
  font-size: 12px;
}

.paper-link.primary {
  color: var(--teal-800);
}

.paper-no-link {
  color: var(--muted-soft);
  font-size: 11.5px;
}
</style>
