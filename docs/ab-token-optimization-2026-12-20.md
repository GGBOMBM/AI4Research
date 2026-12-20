# Agent Token 优化实验记录（2026-12-20）

## 目标

在不牺牲主要质量指标的前提下降低 A/B 中 Optimized 版本的平均 token 消耗。基线为上一轮最终版（v0.16 / A/B v3），使用 reasoning Reviewer、分章节写作和 critic 修订。

## 实际试验的优化项

1. **Fast Reviewer 两级模型**
   - 增加 `FAST_REVIEWER_LLM_*` 配置和非 reasoning 的快速审稿调用，claim 低置信/不支持时升级 reasoning Reviewer，critic/outline 可回退 reasoning。
   - 试验模型：`gpt-6.2-astra`。
2. **Claim 规则预筛**
   - 只对单引用、无对比/因果/数字/绝对化词、与引用来源关键词重合度高的 claim 做规则支持；其余 claim 交给 Reviewer。
   - 相关配置：`AGENT_CLAIM_PREFILTER_ENABLED`、`AGENT_CLAIM_PREFILTER_MIN_OVERLAP`、`AGENT_CLAIM_PREFILTER_MAX_CITATIONS`、`AGENT_CLAIM_PREFILTER_CONFIDENCE`。
3. **Critic 仅 high 问题触发修订**
   - 试验版本只对 `high` 级别问题触发 Writer 修订。
4. **Reviewer reasoning 兼容**
   - `REVIEWER_LLM_MAX_TOKENS=32000`，确保 reasoning 模型能返回最终 JSON。

## 实验过程与结果

### 1. Fast Reviewer 试验（v4）

- `gpt-6.2-astra` 快速 Reviewer 在当前中转站存在明显的额外隐藏 prompt：简单探针的 `prompt_tokens` 在 18 到 3.5k 之间波动，完整 critic/claim 调用更贵。
- 单个任务结果：
  - `write` 48,850 token
  - `claim_verification.fast` 32,846 token
  - `claim_verification.reasoning` 18,932 token（13 条 claim 升级）
  - 总 token 约 165,027，显著高于上一轮最终版
- 结论：**Fast LLM tier 在该中转站上不省 token，已关闭**（`AGENT_FAST_REVIEWER_ENABLED=false`）。保留代码和配置接口，供没有隐藏 prompt 开销的服务商使用。

### 2. 预筛 + 仅 high 修订试验（v5）

- 关闭 Fast tier，开启规则预筛；critic 只对 high 问题修订。
- 单任务 claim 核验 reasoning token：19,836 / 21,790，比上一轮 v3 的 34,184 / 34,714 下降约 **42% / 37%**。
- 但外部 Judge 指标：
  - Claim 支持率 61.90%（Baseline 68.33%）
  - Critic overall 0.74（Baseline 0.79）
  - 报告词数 1,228（Baseline 5,375）
- 结论：**仅 high 修订会减少修订触发，但本次样本中质量下降；已恢复 medium 触发修订**。

### 3. 最终配置 A/B（v6）

最终配置：规则预筛开启、Fast LLM tier 关闭、critic 恢复 high/medium 修订、claim 其余部分使用 reasoning Reviewer。

样本仍为 2 个问题 × Baseline / Optimized，`reference_count=6`。外部质量评估使用同一 reasoning Reviewer / prompt；报告生成使用最终代码。

| 指标 | Baseline | Optimized | 变化 |
|---|---:|---:|---:|
| 参考文献精度 | 91.67% | 100.00% | +8.33pp |
| Claim 支持率 | 68.33% | 67.95% | -0.38pp |
| Critic overall | 0.79 | 0.75 | -0.04 |
| 证据 Rerank Top5 | 0.9899 | 0.9520 | -7.6% |
| 全文覆盖 | 1.0 | 2.0 | +1.0 |
| 报告词数 | 5,375 | 1,197.5 | -77.7% |
| 总 token | 30,351 | 95,730 | +215% |
| 单任务耗时 | 189.6s | 188.5s | -0.6% |

### Claim 核验阶段的 token 收益

| 任务 | v3 reasoning claim tokens | v6 claim tokens | 变化 |
|---|---:|---:|---:|
| RAG basics | 34,184 | 21,070 | **-38.4%** |
| RAG hallucination | 34,714 | 20,684 | **-40.4%** |

Claim 预筛确实减少了 claim 核验阶段 token；但总 token 没有同步下降，原因是本轮主写作/critic token 受上游 prompt 计数和报告长度波动影响，写作文本反而更短、调用成本更高，样本量仅 n=2。

## 质量结论

- **引用精度**保持 100%，**全文覆盖**提升到 2 篇。
- **Claim 支持率与 Baseline 基本持平**（67.95% vs 68.33%），但没有复现上一轮 A/B 的 83.33%。上一轮与当前轮的报告大纲/篇幅不同，该指标不能直接纵向比较。
- **Critic overall 低于 Baseline**（0.75 vs 0.79），且本轮报告明显更短，不能宣称质量完全保持。
- `claim_verification` 阶段成本下降约 40% 是明确的；但整体 token 优化仍受主写作、critic 和上游隐藏 prompt 计数影响。

## 当前最终配置

```dotenv
REVIEWER_LLM_MODEL=deepseek-v4.1-flash
REVIEWER_LLM_MAX_TOKENS=32000
FAST_REVIEWER_LLM_MODEL=codex-auto-review
AGENT_FAST_REVIEWER_ENABLED=false
AGENT_CLAIM_ESCALATION_CONFIDENCE=0.8
AGENT_CLAIM_PREFILTER_ENABLED=true
AGENT_CLAIM_PREFILTER_MIN_OVERLAP=0.5
AGENT_CLAIM_PREFILTER_MAX_CITATIONS=1
AGENT_CLAIM_PREFILTER_CONFIDENCE=0.75
```

## 建议

1. 下一轮 A/B 固定大纲（不由模型自由生成），避免章节数和报告长度成为主要混杂变量。
2. 扩大到至少 10–20 个问题，按任务记录 `write`、`critic`、`claim` 分阶段 token，而非只看总量。
3. 把 Fast tier 作为可选能力保留；每个服务商上线前先测一次隐藏 prompt 开销。
4. 如果 `claim_verification` 的覆盖率下降不可接受，可关闭规则预筛，回到完整 reasoning 核验。
5. 质量基线建议同时记录 `claim_support_rate`、Critic overall、报告词数和证据 Rerank 分数，避免只看 token 或只看篇幅。

## 产物

- 第三轮（v3）A/B：`logs/ab/analysis-v3.json`
- Fast tier 试验结果：`logs/ab/results/optimized-v4-rag-basics.json`
- 预筛+high-only 试验：`logs/ab/analysis-v5.json`
- 最终预筛配置：`logs/ab/analysis-v6.json`
- 原始任务结果：`logs/ab/results/optimized-*.json` / `.md`
