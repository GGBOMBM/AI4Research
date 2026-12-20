# Agent 质量评测

该目录提供两类离线评测工具，不依赖前端页面。

## 1. 检索基准

`retrieval_benchmark.json` 保存固定的研究问题、检索式、关键词和期望标题。运行：

```powershell
cd agent
python evaluation/run_retrieval_benchmark.py --output evaluation/retrieval-report.json
```

输出包括每个问题的候选数量、来源分布、期望标题命中情况，以及所有问题平均的 `expected_title_recall`。当前 planner-style 6 查询基准为 1.00（4 个问题全部命中；旧 2 查询版本为 0.875，RAG 基础论文问题 0.50）。这是检索层的快速回归指标；后续应逐步补充 DOI/arXiv ID 级 gold labels，并增加 Recall@K、nDCG 和 MRR。

## 2. 完整任务质量指标

每次 Agent 任务会在 `result.json` 中写入 `quality_metrics`、`claim_report`、`critic_report`、`outline_review` 和 `citation_report`。可对一批结果文件或目录聚合：

```powershell
python evaluation/aggregate_quality.py path/to/results --output evaluation/quality-report.json
```

当前自动指标包括：

- 查询数量、候选文献数、入选文献数
- 全文字文献数、证据片段数、参考文献数
- claim 总数、支持数、无支撑数、未完成语义核验数
- critic 问题和修订标记
- 大纲审稿标记与 warning 数量

离线基准应固定版本并与 prompt、检索配置一起记录；跑完基准后不要把包含 API Key 的配置写入报告。
