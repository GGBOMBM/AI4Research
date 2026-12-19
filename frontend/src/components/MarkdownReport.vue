<script setup lang="ts">
import { computed } from 'vue'
import { renderMarkdown } from '@/utils/markdown'

const props = defineProps<{
  markdown: string
}>()

// marked 解析 -> DOMPurify 清洗 -> 为表格添加可滚动容器，全程不会直接注入原始 HTML。
const html = computed(() => renderMarkdown(props.markdown))
</script>

<template>
  <article class="markdown-report" v-html="html"></article>
</template>
