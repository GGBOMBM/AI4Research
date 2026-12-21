# RAG 搜索源限流修复与验证（2026-12-21）

## 问题来源

RAG A/B 第二轮中，10/10 个 Optimized 任务出现 `OpenAlex 检索部分失败`，7/10 出现“候选文献没有可用的开放获取 PDF”。根因是 6 条查询同时请求 OpenAlex，并叠加多个并发任务，触发 429。PDF reserve 无法从没有 PDF 的候选池里选出全文。

## 本轮改动

### 1. 按来源限制查询数

新增配置：

```dotenv
AGENT_OPENALEX_QUERY_LIMIT=3
AGENT_CROSSREF_QUERY_LIMIT=6
AGENT_ARXIV_QUERY_LIMIT=4
```

- Query Planner 仍可生成最多 6 条查询；
- OpenAlex 只使用前 3 条，降低限流风险；
- Crossref 和 arXiv 继续使用更多查询以保留覆盖。

### 2. 按来源请求间隔

新增配置：

```dotenv
AGENT_OPENALEX_MIN_INTERVAL_SECONDS=0.6
AGENT_CROSSREF_MIN_INTERVAL_SECONDS=0.4
AGENT_ARXIV_MIN_INTERVAL_SECONDS=0.5
AGENT_SEMANTIC_SCHOLAR_MIN_INTERVAL_SECONDS=1.0
```

在进程内按来源串行控制最小请求间隔，多个并发任务共享同一个来源限速器，减少突发请求。

### 3. 429 退避重试

`_get` 从 3 次尝试提高到最多 5 次，对 429/5xx 使用指数退避，并尊重响应中的 `Retry-After`（封顶 20 秒）。仍然失败时才回退到其余来源并记录 warning。

## 快速验证

使用两个并发 `SearchService`，每个使用 6 条查询、`target_papers=6`：

- 每个任务返回 37 篇候选论文；
- 其中 23 篇带 `pdf_url`；
- 两个任务都没有 `OpenAlex 检索部分失败`；
- Semantic Scholar 仍出现部分请求失败 warning；
- 两个并发搜索总耗时约 26.7 秒。

## 端到端复测结果

复用 Baseline 10 题，仅重跑 Optimized 10 题：

- OpenAlex 部分失败：10/10 → **0/10**；
- 全文覆盖：0.2 → **2.5** 篇/任务（Baseline 1.4）；
- Evidence Rerank Top5：0.7928 → **0.9786**（Baseline 0.9294）；
- 外部 Claim 支持率：65.64% → **66.00%**，仍低于 Baseline 75.49%；
- 总 token：99.6k；单任务平均耗时 510.6s，主要受限速、Semantic Scholar 429 和模型 524 重试影响。

限流修复恢复了检索和全文覆盖，但没有改善 Claim 支持率。后续应优先处理写作篇幅/Claim 修订和 critic 稳定性，不要继续增加检索复杂度。

## 2026-12-21 后续调优

针对 A/B v3 中仍然存在的 Semantic Scholar 429 和模型 524：

- Semantic Scholar 引用图 seed 从 2 降到 1；
- Semantic Scholar 最小请求间隔提高到 1.5 秒；
- LLM Chat HTTP 重试从默认 2 提高到 4（共 5 次尝试）；
- 保留 OpenAlex 3 条查询预算和各来源限速。

两个并发搜索任务（每个 6 条查询）验证：

- 每个任务返回 37 篇候选、23 篇带 PDF；
- 无 OpenAlex、Semantic Scholar warning；
- 两个并发搜索总耗时约 47.8 秒。

注意：本轮只验证了搜索层，没有重新跑端到端 A/B；LLM 重试只影响模型 524 等瞬时错误的恢复率。

## OpenAlex 配额的新发现（2026-12-21）

OpenAlex 2026 年官方认证文档已提供免费 API Key；无 Key 时每日额度按网络共享，只有 $0.10/天，容易被共享 IP 或大量实验耗尽。第六轮 3 题 smoke 中 OpenAlex 持续 429，3 题均出现“候选文献没有可用的开放获取 PDF”，全文覆盖为 0。

代码已支持：

```dotenv
OPENALEX_API_KEY=...
```

在 `_openalex` 请求中会附加 `api_key` 参数。获取方式：登录 https://openalex.org/signup 后在 Settings → API key 复制；或通过 `POST https://api.openalex.org/api-keys` 用邮箱申请并点击激活邮件。配置后需重启 Agent。

结论：在 OpenAlex API Key 配置前，不再继续跑完整 A/B；先恢复 OpenAlex 正常候选与 PDF 覆盖。

## OpenAlex API Key 生效验证

用户配置 `OPENALEX_API_KEY` 后：

- `/rate-limit`：`daily_budget_usd=1`、`daily_used_usd=0`、30 requests/s；
- 一次实际搜索返回 200；
- 两个并发搜索任务各返回 37 篇候选、24 篇带 PDF；
- 无 OpenAlex / Semantic Scholar warning；
- 3 题 smoke 全部恢复全文覆盖 3 篇/任务；
- Key 额度实测（smoke 后）：`daily_budget_usd=1.00`、`daily_used_usd=0.016`、`daily_remaining_usd=0.984`，重置时间 `2026-12-22T01:34:00Z`。

当前已重启 Agent 加载该 Key。

## 相关文件

- `agent/app/config.py`
- `agent/app/services/search.py`
- `.env.example`
- `docs/ab-rag-2026-12-20.md`
- `docs/rag-industry-practices-2026-12-21.md`
