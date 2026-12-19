import type { Task, TaskEvent } from '@/types'
import { isTerminalStatus } from './taskStatus'

export type StageKey = 'search' | 'rank' | 'extract' | 'recall' | 'outline' | 'write' | 'verify'

export type StageState = 'pending' | 'active' | 'completed' | 'error' | 'paused' | 'cancelled'

export interface StageDefinition {
  key: StageKey
  label: string
  english: string
  description: string
}

export interface StageProgress extends StageDefinition {
  state: StageState
}

/** 面向用户的七个研究阶段；后端更细的节点会归并到这些阶段中展示。 */
export const RESEARCH_STAGES: readonly StageDefinition[] = [
  {
    key: 'search',
    label: '检索',
    english: 'Retrieve',
    description: '拆解研究问题、生成检索式，并在多个学术来源中搜集候选论文。',
  },
  {
    key: 'rank',
    label: '去重排序',
    english: 'Rank',
    description: '合并重复文献，按相关性排序并初筛重点论文。',
  },
  {
    key: 'extract',
    label: '抽取笔记',
    english: 'Extract',
    description: '解析摘要或可用的开放获取全文，抽取可追溯的证据片段与笔记。',
  },
  {
    key: 'recall',
    label: '证据召回',
    english: 'Recall',
    description: '将证据向量化，召回与问题最相关的片段，为写作准备材料。',
  },
  {
    key: 'outline',
    label: '大纲确认',
    english: 'Outline',
    description: '基于证据生成综述大纲，等待你确认或编辑后再继续撰写。',
  },
  {
    key: 'write',
    label: '撰写',
    english: 'Write',
    description: '基于证据分节撰写综述，保留引用编号与论证线索。',
  },
  {
    key: 'verify',
    label: '引用核验',
    english: 'Verify',
    description: '回查引用真实性与证据支持度，生成参考文献与核验结果。',
  },
]

const STAGE_INDEX: Record<StageKey, number> = {
  search: 0,
  rank: 1,
  extract: 2,
  recall: 3,
  outline: 4,
  write: 5,
  verify: 6,
}

function normalizeToken(value: string): string {
  return value
    .trim()
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .toLowerCase()
    .replace(/[^a-z0-9\u3400-\u9fff]+/g, '_')
    .replace(/^_+|_+$/g, '')
}

const NODE_STAGE_ALIASES: Record<string, StageKey> = {}

function registerAliases(target: Record<string, StageKey>, key: StageKey, aliases: string[]): void {
  for (const alias of aliases) target[normalizeToken(alias)] = key
}

registerAliases(NODE_STAGE_ALIASES, 'search', [
  'query_expand',
  'queryexpand',
  'query',
  'plan',
  'planning',
  'planner',
  'search',
  'web_search',
  'paper_search',
  'search_papers',
  'retrieve',
  'retrieval',
  'gather',
  '检索',
  '检索规划',
  '规划',
  '搜索',
  '文献检索',
  '多源检索',
])
registerAliases(NODE_STAGE_ALIASES, 'rank', [
  'dedupe_rank',
  'deduperank',
  'dedupe',
  'dedup',
  'deduplicate',
  'deduplication',
  'rank',
  'rerank',
  'ranking',
  'filter',
  'screen',
  'screening',
  '去重',
  '排序',
  '去重排序',
  '筛选',
  '初筛',
  '相关性排序',
])
registerAliases(NODE_STAGE_ALIASES, 'extract', [
  // 抓取并解析开放获取全文属于抽取笔记阶段；全文不可用时仍回退到摘要证据，不新增单独阶段。
  'fetch_fulltext',
  'fetchfulltext',
  'fulltext',
  'full_text',
  'parse',
  'parse_papers',
  'extraction',
  'extract',
  'extract_notes',
  'extractnotes',
  'note_extraction',
  'reading',
  'read',
  'reader',
  '抽取',
  '抽取笔记',
  '笔记抽取',
  '阅读',
  '精读',
  '全文获取',
  '提取笔记',
])
registerAliases(NODE_STAGE_ALIASES, 'recall', [
  'evidence_recall',
  'recall_evidence',
  'retrieve_evidence',
  'retrieveevidence',
  'recall',
  'evidence',
  'retrieval_evidence',
  '证据召回',
  '召回证据',
  '证据',
])
registerAliases(NODE_STAGE_ALIASES, 'outline', [
  'outline',
  'confirm_outline',
  'confirmoutline',
  'outline_confirm',
  'outline_confirming',
  'synthesize_outline',
  'synthesizeoutline',
  'synthesize',
  'build_outline',
  'outline_ready',
  '大纲',
  '提纲',
  '大纲确认',
  '确认大纲',
  '组织提纲',
  '综述提纲',
  '拟定提纲',
  '提纲拟定',
  '大纲拟定',
  '生成大纲',
])
registerAliases(NODE_STAGE_ALIASES, 'write', [
  'write',
  'writing',
  'writer',
  'draft',
  'drafting',
  'compose',
  'write_review',
  'writing_review',
  'generate_review',
  '撰写',
  '写作',
  '起草',
  '撰写综述',
  '综述撰写',
])
registerAliases(NODE_STAGE_ALIASES, 'verify', [
  'verify_citations',
  'verifycitations',
  'verify',
  'verification',
  'citation_verify',
  'citation_verification',
  'verify_citation',
  'check_citations',
  'finalize',
  'finalizer',
  'finalization',
  '引用核验',
  '核验',
  '验证',
  '引用验证',
  '归档',
])

const AGENT_STAGE_ALIASES: Record<string, StageKey> = {}

registerAliases(AGENT_STAGE_ALIASES, 'search', [
  'planner',
  'query_planner',
  'searcher',
  'search',
  'retriever',
  'researcher',
  '检索',
  '检索智能体',
  '规划',
  '搜索',
])
registerAliases(AGENT_STAGE_ALIASES, 'rank', [
  'ranker',
  'reranker',
  'dedupe',
  'deduper',
  'screener',
  '排序',
  '排序智能体',
  '去重',
])
registerAliases(AGENT_STAGE_ALIASES, 'extract', [
  'reader',
  'extractor',
  'note_extractor',
  'parser',
  '阅读',
  '阅读智能体',
  '抽取',
  '抽取智能体',
])
registerAliases(AGENT_STAGE_ALIASES, 'recall', [
  'evidence_recaller',
  'recaller',
  'retriever',
  'evidence_retriever',
  '证据',
])
registerAliases(AGENT_STAGE_ALIASES, 'outline', [
  'outliner',
  'synthesizer',
  'synthesizer_outline',
  'outline',
  'outline_agent',
  '提纲',
  '提纲智能体',
  '大纲',
  '大纲智能体',
])
registerAliases(AGENT_STAGE_ALIASES, 'write', [
  'writer',
  'drafter',
  'composer',
  'author',
  '撰写',
  '撰写智能体',
  '写作',
])
registerAliases(AGENT_STAGE_ALIASES, 'verify', [
  'verifier',
  'citation_verifier',
  'checker',
  'critic',
  'finalizer',
  '核验',
  '核验智能体',
  '验证',
  '审核',
])

const NODE_LABELS: Record<string, string> = {
  query_expand: '检索规划',
  search: '多源检索',
  dedupe_rank: '去重排序',
  fetch_fulltext: '尝试解析全文',
  extract_notes: '抽取笔记',
  retrieve_evidence: '证据召回',
  outline: '大纲拟定',
  confirm_outline: '确认大纲',
  synthesize_outline: '大纲生成',
  write: '撰写综述',
  verify_citations: '引用核验',
  finalize: '归档整理',
  run: '任务编排',
  system: '系统',
}

const AGENT_LABELS: Record<string, string> = {
  planner: '规划智能体',
  query_planner: '检索规划智能体',
  searcher: '检索智能体',
  search: '检索智能体',
  ranker: '排序智能体',
  reranker: '重排智能体',
  reader: '阅读智能体',
  extractor: '抽取智能体',
  retriever: '证据召回智能体',
  evidence_retriever: '证据召回智能体',
  outliner: '提纲智能体',
  synthesizer: '综合智能体',
  writer: '撰写智能体',
  drafter: '撰写智能体',
  verifier: '核验智能体',
  finalizer: '归档智能体',
  critic: '评审智能体',
  coordinator: '协调智能体',
  supervisor: '调度智能体',
  researcher: '研究智能体',
  orchestrator: '编排器',
  spring_boot: '后端服务',
}

function lookupStage(map: Record<string, StageKey>, raw: string): StageKey | null {
  const key = normalizeToken(raw)
  if (!key) return null
  if (map[key]) return map[key]
  // 容忍节点名前缀，例如 "node.search"、"stage:search"。
  const stripped = key.replace(/^(node|stage|step|agent)_/, '')
  if (map[stripped]) return map[stripped]
  return null
}

export function getStageKeyForNode(node: string | null | undefined): StageKey | null {
  if (!node) return null
  return lookupStage(NODE_STAGE_ALIASES, node)
}

export function getStageKeyForAgent(agent: string | null | undefined): StageKey | null {
  if (!agent) return null
  const key = normalizeToken(agent).replace(/_agent$/, '')
  if (key && AGENT_STAGE_ALIASES[key]) return AGENT_STAGE_ALIASES[key]
  return lookupStage(AGENT_STAGE_ALIASES, agent)
}

export function getStageIndexForNode(node: string | null | undefined): number {
  const key = getStageKeyForNode(node)
  return key ? STAGE_INDEX[key] : -1
}

export function getStageIndexForAgent(agent: string | null | undefined): number {
  const key = getStageKeyForAgent(agent)
  return key ? STAGE_INDEX[key] : -1
}

export function getNodeLabel(node: string | null | undefined): string {
  if (!node) return ''
  const key = normalizeToken(node)
  const label = NODE_LABELS[key] ?? NODE_LABELS[key.replace(/^node_/, '')]
  return label ?? node
}

export function getAgentLabel(agent: string | null | undefined): string {
  if (!agent) return ''
  const key = normalizeToken(agent)
  const stripped = key.replace(/_agent$/, '')
  return AGENT_LABELS[key] ?? AGENT_LABELS[stripped] ?? agent
}

function inferStageFromStatus(task: Task): number {
  switch (task.status) {
    case 'PLANNING':
    case 'SEARCHING':
      return STAGE_INDEX.search
    case 'READING':
      return STAGE_INDEX.extract
    case 'OUTLINING':
    case 'AWAITING_CONFIRM':
      return STAGE_INDEX.outline
    case 'WRITING':
      return STAGE_INDEX.write
    case 'VERIFYING':
      return STAGE_INDEX.verify
    case 'COMPLETED':
      return STAGE_INDEX.verify
    default:
      return -1
  }
}

export function inferStageIndex(task: Task | null | undefined): number {
  if (!task) return -1
  const byNode = getStageIndexForNode(task.current_node)
  if (byNode >= 0) return byNode
  const byAgent = getStageIndexForAgent(task.current_agent)
  if (byAgent >= 0) return byAgent
  return inferStageFromStatus(task)
}

function readStageIndexFromEvent(event: TaskEvent): number {
  const data = event.data && typeof event.data === 'object' ? event.data : {}
  const candidates: unknown[] = [
    event.node,
    data.node,
    data.stage,
    data.current_node,
  ]
  for (const candidate of candidates) {
    if (typeof candidate === 'string') {
      const index = getStageIndexForNode(candidate)
      if (index >= 0) return index
    }
  }
  const agentCandidates: Array<string | null | undefined> = [event.agent]
  if (typeof data.agent === 'string') agentCandidates.push(data.agent)
  for (const candidate of agentCandidates) {
    const index = getStageIndexForAgent(candidate)
    if (index >= 0) return index
  }
  return -1
}

type EventSignalKind = 'start' | 'complete' | 'fail'

function getEventSignal(event: TaskEvent, stageIndex: number): EventSignalKind | null {
  if (stageIndex < 0) return null
  const type = (event.type ?? '').toLowerCase()
  const status = (event.status ?? '').toLowerCase()

  const failed =
    /(^|[._\s-])(failed|failure|error|errored)($|[._\s-])/.test(type) ||
    ['failed', 'failure', 'error', 'errored'].includes(status)
  if (failed) return 'fail'

  const completed =
    /(^|[._\s-])(completed?|confirmed|done|finished|succeeded|success)($|[._\s-])/.test(type) ||
    ['completed', 'complete', 'confirmed', 'done', 'finished', 'succeeded', 'success'].includes(status)
  if (completed) return 'complete'

  const started =
    /(^|[._\s-])(started|start|begin|began|delta|progress|running)($|[._\s-])/.test(type) ||
    ['running', 'in_progress', 'started', 'active', 'processing'].includes(status)
  if (started) return 'start'

  return null
}

function applyStart(states: StageState[], index: number): void {
  for (let i = 0; i < index; i += 1) {
    if (states[i] === 'pending' || states[i] === 'active' || states[i] === 'paused') {
      states[i] = 'completed'
    }
  }
  states[index] = 'active'
}

function applyComplete(states: StageState[], index: number): void {
  for (let i = 0; i < index; i += 1) {
    if (states[i] === 'pending' || states[i] === 'active' || states[i] === 'paused') {
      states[i] = 'completed'
    }
  }
  states[index] = 'completed'
}

function applyFailure(states: StageState[], index: number): void {
  for (let i = 0; i < index; i += 1) {
    if (states[i] === 'pending' || states[i] === 'active' || states[i] === 'paused') {
      states[i] = 'completed'
    }
  }
  states[index] = 'error'
}

/**
 * 根据 SSE 事件与任务快照推导七个阶段的展示状态。
 * 事件是主要依据；当事件不足以判断时，使用 task.current_node / status 兜底。
 */
export function deriveStages(task: Task | null | undefined, events: TaskEvent[]): StageProgress[] {
  const states: StageState[] = RESEARCH_STAGES.map(() => 'pending')

  for (const event of events) {
    const stageIndex = readStageIndexFromEvent(event)
    if (stageIndex < 0) continue
    const signal = getEventSignal(event, stageIndex)
    if (signal === 'fail') applyFailure(states, stageIndex)
    else if (signal === 'complete') applyComplete(states, stageIndex)
    else if (signal === 'start') applyStart(states, stageIndex)
  }

  if (task) {
    const taskStatus = task.status

    if (taskStatus === 'COMPLETED') {
      states.fill('completed')
    } else if (isTerminalStatus(taskStatus)) {
      const activeIndex = states.findIndex((state) => state === 'active' || state === 'paused')
      const inferred = inferStageIndex(task)
      let lastCompleted = -1
      for (let i = 0; i < states.length; i += 1) {
        if (states[i] === 'completed') lastCompleted = i
      }
      let target = activeIndex >= 0 ? activeIndex : inferred >= 0 ? inferred : lastCompleted
      if (target < 0 && taskStatus === 'FAILED') target = 0
      if (target >= 0) {
        for (let i = 0; i < target; i += 1) {
          if (states[i] === 'pending' || states[i] === 'active') states[i] = 'completed'
        }
        states[target] = taskStatus === 'FAILED' ? 'error' : 'cancelled'
      }
    } else if (taskStatus === 'AWAITING_CONFIRM') {
      // 等待人工确认时，大纲阶段是当前活跃阶段；TaskTimeline 会额外显示“等待确认”的视觉状态。
      const target = STAGE_INDEX.outline
      for (let i = 0; i < target; i += 1) {
        if (states[i] !== 'completed') states[i] = 'completed'
      }
      states[target] = 'active'
      for (let i = target + 1; i < states.length; i += 1) {
        if (states[i] === 'completed' || states[i] === 'active') states[i] = 'pending'
      }
    } else {
      const activeIndex = states.findIndex((state) => state === 'active')
      const inferred = inferStageIndex(task)

      if (activeIndex < 0) {
        if (
          inferred >= 0 &&
          states[inferred] !== 'completed' &&
          states[inferred] !== 'error' &&
          states[inferred] !== 'paused'
        ) {
          for (let i = 0; i < inferred; i += 1) {
            if (states[i] === 'pending') states[i] = 'completed'
          }
          states[inferred] = 'active'
        }
      } else if (
        inferred > activeIndex &&
        states[inferred] !== 'completed' &&
        states[inferred] !== 'error'
      ) {
        for (let i = 0; i < inferred; i += 1) {
          if (states[i] !== 'completed' && states[i] !== 'error') states[i] = 'completed'
        }
        states[inferred] = 'active'
      }
    }
  }

  return RESEARCH_STAGES.map((stage, index) => ({ ...stage, state: states[index] }))
}

export function countCompletedStages(stages: StageProgress[]): number {
  return stages.filter((stage) => stage.state === 'completed').length
}

const EVENT_STATUS_LABELS: Record<string, string> = {
  pending: '等待中',
  queued: '排队中',
  running: '进行中',
  in_progress: '进行中',
  started: '已开始',
  active: '进行中',
  processing: '处理中',
  completed: '已完成',
  complete: '已完成',
  done: '已完成',
  success: '成功',
  succeeded: '成功',
  failed: '失败',
  error: '出错',
  cancelled: '已取消',
  canceled: '已取消',
  paused: '已暂停',
  interrupted: '已中断',
  awaiting_confirmation: '等待确认',
  awaiting_confirm: '等待确认',
  confirmed: '已确认',
  warning: '需注意',
}

export function translateEventStatus(status: string | null | undefined): string {
  if (!status) return ''
  return EVENT_STATUS_LABELS[status.toLowerCase()] ?? status
}

export function getEventSummary(event: TaskEvent): string {
  const data = event.data && typeof event.data === 'object' ? event.data : {}
  const message = typeof data.message === 'string' ? data.message.trim() : ''
  const warning = typeof data.warning === 'string' ? data.warning.trim() : ''

  if (message && warning) return `${message}（提示：${warning}）`
  if (warning) return warning
  if (message) return message

  const nodeLabel = getNodeLabel(event.node)
  const type = (event.type ?? '').toLowerCase()

  const direct: Record<string, string> = {
    'run.started': '研究任务已启动',
    'run.completed': '研究任务已完成',
    'run.failed': '研究任务执行失败',
    'run.cancelled': '研究任务已取消',
    'run.canceled': '研究任务已取消',
    'task.completed': '研究任务已完成',
    'task.failed': '研究任务执行失败',
    'outline.ready': '大纲已生成，等待确认',
    'run.awaiting_confirmation': '大纲已生成，等待确认',
    'outline.confirmed': '大纲已确认，继续撰写',
    'interrupt': '任务暂停，等待确认',
    'artifact.created': '已生成新的研究产物',
  }
  if (direct[type]) return direct[type]

  const failed = /(failed|failure|error)/.test(type)
  const completed = /(completed|complete|confirmed|done|finished|succeeded|success)/.test(type)
  const started = /(started|start|begin|began)/.test(type)
  const progress = /(delta|progress|chunk)/.test(type)

  if (failed) return nodeLabel ? `${nodeLabel}失败` : '阶段执行失败'
  if (completed) return nodeLabel ? `${nodeLabel}完成` : '阶段完成'
  if (started) return nodeLabel ? `${nodeLabel}开始` : '阶段开始'
  if (progress) return nodeLabel ? `${nodeLabel}进行中` : '研究推进中'
  if (event.status) return `${nodeLabel || '任务'} · ${translateEventStatus(event.status)}`
  return nodeLabel || '收到新的进度事件'
}

export type EventTone = 'default' | 'success' | 'warning' | 'danger'

export function getEventTone(event: TaskEvent): EventTone {
  const data = event.data && typeof event.data === 'object' ? event.data : {}
  if (typeof data.warning === 'string' && data.warning.trim()) return 'warning'
  const type = (event.type ?? '').toLowerCase()
  const status = (event.status ?? '').toLowerCase()
  if (/(failed|failure|error)/.test(type) || ['failed', 'failure', 'error', 'errored'].includes(status)) {
    return 'danger'
  }
  if (
    type === 'outline.ready' ||
    type === 'run.awaiting_confirmation' ||
    type === 'interrupt' ||
    ['awaiting_confirmation', 'awaiting_confirm'].includes(status)
  ) {
    return 'warning'
  }
  if (
    /(completed|complete|confirmed|done|finished|succeeded|success)/.test(type) ||
    ['completed', 'confirmed', 'success', 'succeeded'].includes(status)
  ) {
    return 'success'
  }
  return 'default'
}
