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
   - 章节证据可再经过 BGE Rerank（`AGENT_SECTION_RETRIEVAL_RERANK=true`）；
   - 章节写作优先使用章节证据，不足时回退全局证据；
   - `quality_metrics` 新增 `section_retrieved_count`。
4. **全文与全局证据召回增强**
   - 默认最多抓取 3 篇全文，尝试最多 6 个候选 PDF；
   - 每篇全文最多保留 5 个证据片段；
   - 证据召回使用 `AGENT_EVIDENCE_QUERY_LIMIT=7`，即原问题加最多 6 条扩展查询，而不是之前固定的 4 条。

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

本次 smoke 时 Semantic Scholar 尚未配置 API Key，引用图扩展为部分成功并产生 warning。后续已配置 `SEMANTIC_SCHOLAR_API_KEY`，并以 arXiv `2005.11401` 验证 references / citations 扩展：成功返回 10 篇结果且无 warning。API Key 只保存在本机 `.env`，不进入版本库。

## 第二轮调优 Smoke 结果

第二次真实任务结果：

- Query 数：6（全局证据召回使用原问题 + 6 条扩展查询）
- 候选论文：30
- 全文覆盖：3 篇
- 全局证据片段：7
- 章节级证据：6 个章节
- Claim：30 条，19 条有支撑、11 条无支撑（生产指标；9 条规则预筛、21 条 reasoning）
- Critic：11 个问题，完成修订
- 报告字符数：25,650
- Claim 支撑率：63.3%
- 章节 rerank 使用约 22,327 token，说明章节级 Rerank 会明显增加成本，可在配置中关闭

两次 smoke 任务的报告大纲和篇幅不同，因此 Claim 支撑率不能直接作为同一报告的纵向对比；第二轮验证确认了 6 条查询、3 篇全文、6 个章节证据均正常落库。

## 测试

- Agent 单测：41 项通过
- 新增覆盖：Semantic Scholar 论文规范化、章节证据上下文、预取章节证据、引用图扩展相关配置仍保持兼容。

## 限制与后续

- 本次为单任务 smoke validation + 4 问题检索基准，不是完整多问题 A/B；章节级检索对 Claim 支撑率的独立贡献还需要固定大纲、固定问题集的 A/B 验证。
- 引用图扩展增加候选池，也会增加 dedupe/rerank 的输入量；需要继续观察全文获取耗时和 token 成本。
- 下一步建议：固定 10–20 个问题与 gold DOI/arXiv ID，记录 Recall@20、nDCG@10、章节证据覆盖、Claim 支撑率和引用精度。
