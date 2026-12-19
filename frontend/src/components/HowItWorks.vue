<script setup lang="ts">
import type { Component } from 'vue'
import {
  Collection,
  EditPen,
  InfoFilled,
  Notebook,
  Reading,
  CircleCheck,
  Search,
  Sort,
} from '@element-plus/icons-vue'
import { RESEARCH_STAGES, type StageKey } from '@/utils/stages'

const iconMap: Record<StageKey, Component> = {
  search: Search,
  rank: Sort,
  extract: Reading,
  recall: Collection,
  outline: Notebook,
  write: EditPen,
  verify: CircleCheck,
}

function iconFor(key: StageKey): Component {
  return iconMap[key]
}
</script>

<template>
  <section class="how-card panel" aria-labelledby="how-title">
    <header class="how-head">
      <p class="eyebrow">
        <span class="eyebrow-dot" aria-hidden="true"></span>
        <span>研究流程</span>
      </p>
      <h2 id="how-title" class="panel-title">研究如何完成</h2>
      <p class="panel-subtitle">
        智能体依次推进七个阶段，从检索到引用核验；其中大纲会暂停等待你的确认或编辑，每一步都保留可追溯的证据线索。
      </p>
    </header>

    <ol class="how-list">
      <li v-for="(stage, index) in RESEARCH_STAGES" :key="stage.key" class="how-item">
        <span class="how-icon" aria-hidden="true">
          <component :is="iconFor(stage.key)" />
        </span>
        <div class="how-copy">
          <div class="how-title-row">
            <span class="how-index" aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>
            <h3 class="how-label">{{ stage.label }}</h3>
            <span class="how-english" aria-hidden="true">{{ stage.english }}</span>
          </div>
          <p class="how-desc">{{ stage.description }}</p>
        </div>
      </li>
    </ol>

    <p class="how-foot">
      <el-icon aria-hidden="true"><InfoFilled /></el-icon>
      <span>检索、去重排序、解析摘要或可用的开放获取全文并抽取笔记、证据召回与大纲拟定自动完成；大纲确认后继续撰写与引用核验。</span>
    </p>
  </section>
</template>

<style scoped>
.how-card {
  padding: 24px 24px 20px;
}

.how-head .panel-title {
  margin-top: 7px;
}

.how-list {
  margin-top: 14px;
}

.how-item {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 13px;
  padding: 10px 0;
}

.how-item:not(:last-child)::before {
  content: "";
  position: absolute;
  top: 45px;
  bottom: -7px;
  left: 17px;
  width: 1px;
  background: linear-gradient(180deg, var(--line-strong), transparent);
}

.how-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--surface-soft);
  color: var(--teal-700);
  font-size: 16px;
  transition: background-color 0.2s ease, border-color 0.2s ease, transform 0.2s ease;
}

.how-item:hover .how-icon {
  border-color: var(--teal-300);
  background: var(--teal-50);
  transform: translateY(-1px);
}

.how-copy {
  min-width: 0;
  padding-top: 1px;
}

.how-title-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px 8px;
}

.how-index {
  color: var(--gold-600);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.how-label {
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 14px;
  font-weight: 700;
  line-height: 1.5;
  letter-spacing: 0;
}

.how-english {
  color: var(--muted-soft);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.how-desc {
  margin-top: 2px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.65;
}

.how-foot {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--line-soft);
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.65;
}

.how-foot .el-icon {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--teal-600);
  font-size: 13px;
}

@media (max-width: 420px) {
  .how-card {
    padding: 20px 18px 18px;
  }
}
</style>
