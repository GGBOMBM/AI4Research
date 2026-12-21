# 其他 RAG 项目的优化实践（2026-12-21）

本记录用于给 AI4Research 的 RAG 优化做外部对照，重点看检索链路，而不是模型本身。

## 1. LlamaIndex

LlamaIndex 的 Advanced Retrieval 文档把高级检索拆成多个可组合环节，常见做法包括：

- Query transformations：对用户问题做改写、扩展或生成假设性答案（HyDE）；
- Hybrid retrieval：向量检索与关键词/BM25 检索组合；
- Reranking：用独立 reranker 对候选重新排序；
- Recursive retrieval：先检索高层摘要，再递归检索下层文档；
- Metadata filters：先按元数据缩小范围，再做语义检索。

参考：[LlamaIndex Advanced Retrieval](https://developers.llamaindex.ai/python/framework/optimizing/advanced_retrieval/advanced_retrieval/)

对 AI4Research 的映射：当前已经具备查询扩展、BM25 + 向量混合、BGE Rerank、章节级检索和引用图扩展；缺失的是更可靠的来源限流、归档摘要层级和自适应检索触发。

## 2. RAGFlow

RAGFlow 强调“深度文档理解 + 检索增强生成”，其开源项目把文档解析、分块、混合检索和 reranker 作为完整 pipeline 的一部分，而不是只关注向量库。

参考：[RAGFlow GitHub](https://github.com/infiniflow/ragflow)

对 AI4Research 的映射：当前已有 GROBID / pypdf / OCR 解析和章节识别；后续应关注表格、图注、公式等更复杂版面的证据抽取，避免只从正文段落召回。

## 3. Microsoft GraphRAG

GraphRAG 从文档中抽取实体、关系和关键陈述，构建社区层级和社区摘要，再在查询时使用：

- Global Search：面向整体概念和跨文档总结；
- Local Search：从某个实体沿关系扩展；
- DRIFT Search：结合社区信息的混合搜索；
- Basic Search：普通 top-k 向量检索作为回退。

参考：[Microsoft GraphRAG](https://microsoft.github.io/graphrag/)

对 AI4Research 的映射：当前只有 Semantic Scholar 引用图，还没有“论文内部实体关系图”或“跨论文主题社区摘要”。如果要支持“领域综述”类问题，GraphRAG 思路值得后续研究，但实现成本和索引成本都高。

## 4. Self-RAG

Self-RAG 的核心不是固定检索 top-k，而是让模型在推理时决定：

- 是否需要检索；
- 检索结果是否相关；
- 生成内容是否得到证据支持；
- 是否需要继续检索或修正。

参考：[Self-RAG (arXiv:2310.11511)](https://arxiv.org/abs/2310.11511)

对 AI4Research 的映射：当前已有 claim 支撑核验和 critic，但检索发生在写作之前、主要是一次性的；未来可以根据章节证据覆盖和 claim 支撑结果触发补检索，而不是无条件扩大查询数。

## 5. Corrective RAG（CRAG）

CRAG 增加一个轻量检索质量评估器，根据检索结果置信度选择：

- 直接使用；
- 分解后过滤再重组；
- 回退到外部网页检索；
- 必要时重新检索。

参考：[Corrective RAG (arXiv:2401.15884)](https://arxiv.org/abs/2401.15884)

对 AI4Research 的映射：当前没有检索质量评估器。可以在章节级检索后计算“证据覆盖度/相关性分布”，低于阈值时触发一次定向补检索，而不是每条问题都跑 6–8 条查询。

## 6. RAPTOR

RAPTOR 递归地对文本块做聚类和摘要，构建多层摘要树，检索时可以同时使用底层 chunk 和高层摘要。

参考：[RAPTOR (arXiv:2401.18059)](https://arxiv.org/abs/2401.18059)

对 AI4Research 的映射：这适合长全文论文和跨论文综述，但会显著增加索引和 token 成本。当前阶段不建议直接引入；应先解决全文覆盖和搜索源限流。

## 7. Azure RAG 检索阶段建议

微软 Azure 的 RAG 架构文档在信息检索阶段强调：

- 查询扩展：加入同义词、相关术语和不同表述；
- 混合检索：全文搜索和向量搜索组合；
- 语义重排；
- 对检索结果做过滤、去重和上下文组织。

参考：[Azure RAG - Information Retrieval Phase](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/rag/rag-information-retrieval)

对 AI4Research 的映射：查询扩展和混合检索已经具备；当前最紧迫的问题反而是搜索源稳定性和全文获取，而不是继续加检索步骤。

## 总结：AI4Research 的优先级

已经具备：

- Query expansion / 多查询；
- BM25 + 向量混合召回；
- BGE Rerank、MMR；
- 章节级证据检索；
- Semantic Scholar 引用图扩展；
- claim 级引用支撑核验。

当前最需要补的是：

1. **搜索源限流、重试和按来源查询预算**（本轮已开始修复）；
2. **检索质量评估与自适应补检索**（Self-RAG / CRAG 思路）；
3. **全文覆盖与更复杂的版面解析**；
4. **层次化摘要/跨论文主题索引**（RAPTOR / GraphRAG 思路，成本较高）；
5. **在固定评测集上做消融实验**，避免一次改动太多变量。

结论：其他主流项目并没有“一个银弹”，而是把查询扩展、混合检索、重排、上下文压缩和迭代检索分层组合。AI4Research 当前链路已经不缺检索步骤，缺的是稳定性、可评估和按需触发；应先修复数据源限流，再逐个引入自适应检索和层次化索引。
