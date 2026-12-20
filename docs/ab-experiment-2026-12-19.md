# Agent RAG 与文本优化 A/B 实验（2026-12-19，最终轮）

## 实验设置

- **Baseline**：Git `HEAD`（`0b79e67`，优化前 Agent），独立运行在端口 `8001`。
- **Optimized**：当前最终代码（v0.16），独立运行在端口 `8002`。
- **样本**：2 个研究问题 × 2 个版本，共 4 个完整任务；每个任务 `reference_count=6`。
- **问题**：
  1. `How does retrieval-augmented generation combine retrieval with language models?`
  2. `How can retrieval-augmented generation reduce hallucinations and improve factuality?`
- 两个版本使用同一主 Chat 模型、Embedding、Rerank、搜索源，并都接受模型大纲（不手工修改大纲）。
- 最终轮优化重点：
  - 分章节写作加入更强的证据约束，限制跨文献推断和仅凭标题推断；
  - 全文候选改为多候选尝试，某个 PDF 失败后继续取后续候选；
  - claim 核验为多引用 claim 先保证每个被引用论文至少一个来源，再补充与 claim 最相关的证据片段；
  - 保留较完整的摘要 / evidence 上下文，避免过度压缩导致支撑率下降；
  - 增加 `claim_support_rate` 自动指标；
  - Reviewer 使用 `deepseek-v4.1-flash`（reasoning 模型），A/B Agent 配置 `REVIEWER_LLM_MAX_TOKENS=32000`。
- 两个版本的最终报告使用同一个 Reviewer / prompt 重新做 claim 核验与 critic 审稿。评估使用的 claim 上下文是最终版多引用来源增强版本。
- **样本量限制**：n=2，只能作为方向性结果，不能做统计显著性结论。

## 总体结果

| 指标 | Baseline | Optimized | 变化 |
|---|---:|---:|---:|
| 参考文献精度（被正文引用 / 参考文献总数） | 91.67% | 100.00% | **+8.33pp** |
| 未被正文引用的参考文献数 | 0.5 | 0.0 | **-0.5** |
| 参考文献数 | 6.0 | 5.5 | -0.5 |
| 报告字符数 | 43,131 | 20,920.5 | **-51.5%** |
| 英文词数 | 5,375 | 2,598 | **-51.7%** |
| 引用标记密度（每 1000 词） | 27.33 | 29.63 | +8.4% |
| Claim 核验支持率 | 68.33% | 83.33% | **+15.0pp** |
| 有支撑 Claim 数（最多抽 30 条） | 20.5 | 25.0 | +4.5 |
| 无支撑 Claim 数 | 9.5 | 5.0 | -4.5 |
| Critic overall score | 0.79 | 0.77 | -0.02 |
| Critic 问题数 | 9.0 | 7.5 | -1.5 |
| Critic 高等级问题数 | 0.5 | 1.0 | +0.5 |
| Critic 中等级问题数 | 4.5 | 2.5 | -2.0 |
| 证据 BGE Rerank Top5 均值 | 0.9899 | 0.9870 | -0.29% |
| 最终证据片段数 | 8.0 | 7.5 | -6.3% |
| 全文覆盖论文数 | 1.0 | 2.0 | **+1.0** |
| 总 token 用量 | 30,351 | 96,307 | **+217.3%** |
| 单任务耗时 | 189.6s | 418.7s | **+120.8%** |

## 分问题结果

| 问题 | 版本 | 引用精度 | Claim 支持率 | Critic 分数 | 全文数 | 报告词数 | Token | 耗时 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| RAG basics | Baseline | 83.3% | 86.7% | 0.72 | 1 | 5,276 | 28,134 | 191.1s |
| RAG basics | Optimized | 100.0% | 90.0% | 0.70 | 2 | 1,643 | 83,368 | 507.7s |
| RAG hallucination | Baseline | 100.0% | 50.0% | 0.86 | 1 | 5,474 | 32,567 | 188.1s |
| RAG hallucination | Optimized | 100.0% | 76.7% | 0.84 | 2 | 3,553 | 109,246 | 329.7s |

说明：Optimized 的 RAG basics 任务在 critic 修订阶段遇到上游 `524`，保留了 critic 审稿后的原稿；RAG hallucination 任务完成了 critic 修订。该次上游超时可能压低了优化版的 critic 分数，也增加了耗时。

## 结论

1. **引用精度达到 100%。** 只保留正文实际引用的文献后，Baseline 中的未引用参考文献被消除。
2. **Claim 支撑率提升明显。** 总体从 68.33% 提升到 83.33%（+15.0pp）；RAG basics 90.0%，RAG hallucination 76.7%。多引用 claim 来源补齐和保留完整上下文是主要贡献。
3. **报告显著压缩。** 报告词数下降约 51.7%，引用密度反而提升 8.4%；输出更紧凑，但需要进一步评估是否牺牲了综述深度。
4. **全文覆盖提升。** 多候选 PDF 尝试使平均全文覆盖从 1 篇提升到 2 篇。
5. **Critic 分数没有提升。** Critic overall 0.79 → 0.77，高等级问题 0.5 → 1.0；其中一次 critic 修订因上游 524 未执行。Critic 可靠性和成本是下一阶段重点。
6. **检索相关性没有显著提升。** 同一 BGE Reranker 的 Top5 均值 0.9899 → 0.9870，差异很小。
7. **成本显著上升。** token 增加约 217%，耗时增加约 121%；主要来自分章节写作、critic、revision 和 reasoning Reviewer 的 claim 核验。

## 建议

- **保留**：被引用参考文献过滤、引用编号重整、多引用 claim 来源补齐、完整 claim 上下文、多全文候选、章节证据约束。
- **继续优化**：critic 审稿（未改善且高等级问题略增）、检索召回（需要 gold evidence）、Reviewer 成本（reasoning 模型单任务消耗高）。
- **成本控制**：考虑非 reasoning Reviewer、合并 critic 与 claim 核验调用、减少重复上下文；本轮验证显示过度压缩 claim 上下文会降低支撑率，不建议用这种方式换成本。
- **扩大样本**：下一轮至少 10–20 个问题，并加入人工或固定 gold 评分；当前 n=2 只能作为方向性实验。

## 相对第一轮优化的成本变化

第一轮 optimized 的 claim 核验用量为 43,553 / 46,126 token；最终轮为 34,184 / 34,714 token，下降约 22%–25%。最终轮总 token 从第一轮 optimized 的 101,438 / 111,668 降到 83,368 / 109,246，平均约下降 9.6%。在 claim 核验成本下降的同时，最终轮 A/B 的 claim 支持率评测为 83.3%。这仍高于 Baseline 约 217%，但比第一轮优化有可见的成本回收。

## 前两轮结果

- 第一轮 A/B 结果保存在 `logs/ab/analysis-v1.json`。
- 第二轮 A/B 结果保存在 `logs/ab/analysis-v2.json`。
- 本轮最终结果保存在 `logs/ab/analysis-v3.json`。三轮之间 claim 核验上下文有调整，claim 支持率不能直接纵向比较；应以同一轮 Baseline / Optimized 的对比为准。

## 原始产物

- 最终聚合结果：`logs/ab/analysis-v3.json`
- 最终任务结果：`logs/ab/results/optimized-*.json`、`optimized-*.md`
- 运行脚本：`logs/ab/run_agent_ab.py`、`logs/ab/analyze_ab.py`
- 这些脚本和结果位于 `.gitignore` 覆盖的 `logs/` 下，仅用于本地复现。
