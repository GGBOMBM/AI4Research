# RAG 优化验证记录（2026-12-20）

## 优化项

1. **查询规划**
   - `AGENT_MAX_QUERIES` 从 3 提升到 6（SearchService 上限同步放宽到 6）。
   - Prompt 要求覆盖概念定义、方法机制、效果评测、局限争议、应用场景，并补充缩写/同义词。
2. **引用图扩展**
   - 初始检索后按引用量选择最多 2 篇种子论文；
   - 调用 Semantic Scholar Graph API 获取 references / citations，每方向最多 5 条；
   - 规范化后合并去重，论文新增 `citation_count`；
   - 部分请求失败仅记录 warning。
3. **章节级证据检索**
   - 新增 `retrieve_section_evidence` 节点，位于 `confirm_outline` 和 `write` 之间；
   - 按二级章节标题与要点分别 Embedding + Milvus 检索，并与 BM25 RRF 融合；
   - 章节写作优先使用章节证据，不足时回退全局证据；
   - `quality_metrics` 新增 `section_retrieved_count`。

## 离线检索基准

基准从 2 条查询版本升级为 6 条查询的 planner-style 版本，期望标题召回：

| 版本 | 平均标题召回 |
|---|---:|
| 旧 2 条查询 | 0.875 |
| 新 6 条查询 | **1.000** |

4 个 RAG/IR 问题全部命中；旧版本中 RAG 基础论文问题为 0.50。报告文件：

- `agent/evaluation/retrieval-report.json`（新）
- `agent/evaluation/retrieval-report-v1.json`（旧）

## 真实任务验证

使用 4 篇参考文献配置运行一次完整任务：

- Query 数：6
- 候选论文：30
- 全文覆盖：2 篇
- 全局证据片段：6
- 章节级证据：5 个章节（`section_retrieved_count=5`）
- Claim：28 条，24 条有支撑，4 条无支撑（生产指标，使用规则预筛）
- Critic：14 个问题，完成修订
- 报告字符数：10,204
- 警告：Semantic Scholar 引用图部分请求失败；4 条 claim 无支撑

Semantic Scholar 未配置 API Key，当前使用公开接口；本次引用图扩展为部分成功，后续如要稳定提升引用图覆盖，建议配置 `SEMANTIC_SCHOLAR_API_KEY` 并增加重试/缓存。

## 测试

- Agent 单测：41 项通过
- 新增覆盖：Semantic Scholar 论文规范化、章节证据上下文、预取章节证据、引用图扩展相关配置仍保持兼容。

## 限制与后续

- 本次为单任务 smoke validation + 4 问题检索基准，不是完整多问题 A/B；章节级检索对 Claim 支撑率的独立贡献还需要固定大纲、固定问题集的 A/B 验证。
- 引用图扩展增加候选池，也会增加 dedupe/rerank 的输入量；需要继续观察全文获取耗时和 token 成本。
- 下一步建议：固定 10–20 个问题与 gold DOI/arXiv ID，记录 Recall@20、nDCG@10、章节证据覆盖、Claim 支撑率和引用精度。
