# AI4Research

AI4Research 是一个面向科研文献的 AI 研究助手：用户输入研究问题与关键词，系统自动完成多源论文检索、去重排序、摘要 / 开放获取全文证据抽取、向量召回、可编辑大纲确认、综述写作与引用核验，并把过程事件、引用结果和 Markdown 产物持久化。

当前仓库已经包含一个可在本地运行的 MVP：Vue 3 前端、Spring Boot 业务服务、Python FastAPI + LangGraph Agent，以及 MySQL / Redis / MinIO / Milvus 基础设施。用户管理、用户级数据隔离和「每人每天 3 次」配额已经落地；人工大纲确认、持久化 Checkpoint、任务取消、PDF 全文 / 章节 / OCR、Markdown / DOCX / PDF 导出、Redis 任务队列与多实例 SSE、模型用量与预算，以及邮箱验证 / 密码重置也已接入。

- 体验地址：[https://ai4research.yeeeeeellow.fun/](https://ai4research.yeeeeeellow.fun/)
- 架构说明：[docs/architecture.md](docs/architecture.md)
- 架构图：[docs/architecture.png](docs/architecture.png)
- 前端说明：[frontend/README.md](frontend/README.md)

## 当前进度

- [x] 整体架构与工程边界（职责 / 数据归属 / 接口 / 信任 / 失败 / 版本）
- [x] 本地基础设施：MySQL 8.4 / Redis 7.4 / MinIO / Milvus 2.6.27
- [x] 模型接入：Chat（OpenAI-compatible 中转站）+ Embedding / Rerank（硅基流动 BGE）
- [x] Vue 3 前端：登录注册、找回 / 重置密码、工作台、新建研究、实时任务详情、大纲确认 / 取消、模型用量、综述阅读、导出、邮箱验证、用户管理、账号设置
- [x] Spring Boot 后端：认证 / 邮箱验证 / 重置、用户管理、每日配额、任务 / 确认 / 取消、Redis 队列与 SSE 网关、恢复扫描、导出、产物读取
- [x] Python Agent：LangGraph 状态图、三源检索、摘要 / 全文 / 章节 / OCR 证据、失败运行手动重试、向量召回、大纲暂停 / 恢复、自动重试、综述生成、引用核验
- [x] 用户级隔离：API、MySQL、MinIO 与 Milvus 均按用户 / 任务隔离
- [x] 本地端到端验证：管理员与普通用户流程、跨用户拒绝访问、配额 429、SSE、综述刷新
- [x] 人工确认大纲：可编辑 Markdown 大纲、LangGraph interrupt 暂停与确认恢复
- [x] 持久化 Checkpoint：每个 run 的 LangGraph SQLite Checkpoint 与运行快照；Agent 重启后仍可确认
- [x] 任务取消：公共 API、Agent 取消请求与前端确认对话框
- [x] 开放获取 PDF 全文抓取 / 抽取：pypdf 解析、关键词片段选择与摘要回退
- [x] 综述导出：页面下载 Markdown / DOCX / PDF（后端按需调用 Pandoc + XeLaTeX）
- [x] 模型用量：`model_usage` 表、API 与页面；Chat / Embedding / Rerank token 统计与每任务 token 预算
- [x] Redis Streams 任务队列与 Redis pub/sub 多实例 SSE
- [x] 中断恢复：事件持久化、Agent 重启自动续跑 RUNNING/PENDING、Java 恢复扫描与节点自动重试
- [x] 失败任务手动重试：`POST /api/tasks/{id}/retry` 从历史 Checkpoint 续跑；详情页按钮、`RETRYING` 状态与 SSE 过期失败事件过滤
- [x] 已取消任务重新运行：详情页“重新运行”按原问题、关键词和 options 创建新任务；原取消任务保留，重新运行消耗 1 次额度
- [x] 全文增强：GROBID TEI 结构化解析（可选）、章节识别（Abstract / Methods / Results 等）与可选 Tesseract OCR 回退
- [x] 参考文献数量：全局默认 `AGENT_MAX_PAPERS=6`；新建任务可输入 2–200，仅影响当前任务，不填则使用默认值
- [x] 导出缓存（MinIO）与可配置 DOCX / PDF 模板
- [x] 邮箱验证、找回密码、管理员直接重置密码
- [x] 管理员每日额度重置：可在用户管理中重置任意用户当天的已用次数，历史记录和其他日期不受影响
- [x] Agent RAG 质量优化：多查询证据召回、BM25 + 向量混合检索、chunk rerank、MMR 多样性、按章节写作与 critic 修订
- [x] RAG 召回增强：6 条查询规划、Semantic Scholar 引用图一跳扩展、大纲后章节级证据检索
- [x] 引用与评审质量：仅输出正文实际引用的参考文献、claim-level 引用支撑核验、独立 Reviewer 模型、任务质量指标与离线检索基准
- [x] Token 成本优化：可选 Fast Reviewer 两级接口（当前中转站默认关闭）、claim 规则预筛、按阶段 token 统计与 A/B 实验记录
- [x] 共享 Checkpoint / 多 Agent 实例：Postgres Checkpointer + Redis 运行快照 + Postgres advisory lock，跨实例故障转移已联调
- [x] Java 多 Agent 路由：`AGENT_BASE_URLS` 轮询/故障转移；启动、恢复、重试、取消与事件流连接失败自动切换；非 owner 返回 409 后继续尝试
- [x] 解析容器隔离：GROBID 独立容器；可选 per-task pypdf / OCR 解析沙箱（无网络、只读、按用户/任务打标）
- [x] 长期 per-user 解析容器池（可选）：每用户复用容器，空闲回收；默认仍按任务启动一次性容器
- [ ] 团队空间、MinerU 等更深解析

## 目录

```text
AI4Research/
├─ .env                      # 本地环境变量（密钥、数据库密码等；已 gitignore）
├─ .env.example              # 配置模板
├─ docker-compose.yml        # MySQL / Redis / MinIO / etcd / Milvus
├─ backend/                  # Spring Boot 业务服务（Java 21 + Maven）
├─ agent/                    # Python Agent（FastAPI + LangGraph）
├─ frontend/                 # Vue 3 + Vite + TypeScript + Element Plus
├─ docs/
│  ├─ architecture.md        # 架构设计文档
│  └─ architecture.png       # 架构图
├─ scripts/                  # 本地探测 / 生成脚本（已 gitignore，不随仓库提交）
└─ logs/                     # 本地运行日志与临时验证脚本（已 gitignore）
```

`.env`、`logs/`、`scripts/` 均属于本地内容，已列在 `.gitignore` 中；克隆仓库后需要自行准备本地配置和可选脚本。后端、Agent、前端均从项目根目录的 `.env` 读取配置（后端同时支持 `backend/.env`）。不要提交 `.env`。

## 快速启动

环境要求：Docker Desktop、Java 21、Maven 3.9+、Python 3.12、Node.js 20.19+ 或 22.12+、pnpm。综述 DOCX / PDF 导出还需要 Pandoc 与 XeLaTeX（TeX Live）。本机已准备好的路径：

| 组件 | 本机路径 / 版本 |
|---|---|
| Python 环境 | `D:\anaconda\envs\AI4Research\python.exe`，Python 3.12.12 |
| Maven | `D:\apache-maven-3.9.16\bin\mvn.cmd` |
| Docker | `D:\Docker\DockerDesktop\resources\bin\docker.exe` |
| Pandoc | `D:\anaconda\Scripts\pandoc.exe`，Pandoc 2.12 |
| XeLaTeX | `D:\texlive\2026\bin\windows\xelatex.exe`（TeX Live 2026） |
| Tesseract（可选 OCR） | `D:\anaconda\envs\AI4Research\Library\bin\tesseract.exe`，5.5.2；Poppler `pdftoppm` 来自 TeX Live |
| GROBID（可选结构化解析） | Docker Compose `grobid` profile，`grobid/grobid:0.9.1-crf`，本机 8070 / 8071；当前可运行的深层解析方案 |
| PDF 解析沙箱（可选） | `ai4research-pdf-parser:local`（`agent/parser` 构建，python:3.12-alpine + pypdf + Poppler + Tesseract） |
| Postgres（可选共享 Checkpoint） | Docker Compose `cluster` profile，`postgres:16-alpine`，本机 5432 |
| SMTP（可选邮件） | 任意 SMTP；本地默认 `MAIL_ENABLED=false`，管理员可直接重置密码 |

### 1. 启动基础设施

```powershell
docker compose up -d
docker compose ps
```

Milvus 首次启动需要 1–2 分钟；等 MySQL、Redis、MinIO、etcd、Milvus 都变为 healthy 再启动后端。GROBID 不在默认 profile 中，需要结构化解析时再启动：

```powershell
docker compose --profile grobid up -d grobid
```

并在根目录 `.env` 设置 `AGENT_GROBID_URL=http://127.0.0.1:8070`；未设置时自动回退 pypdf / OCR。

### 2. 启动 Spring Boot 后端（端口 8080）

```powershell
cd backend
mvn -DskipTests spring-boot:run
```

- Flyway 会自动执行 [V1__init.sql](backend/src/main/resources/db/migration/V1__init.sql)。
- 首次启动根据 `.env` 的 `APP_ADMIN_USERNAME` / `APP_ADMIN_PASSWORD` 创建管理员；已存在时不会覆盖密码。
- 健康检查：`http://127.0.0.1:8080/actuator/health`。
- 依赖已缓存时可使用 `mvn -o -DskipTests spring-boot:run` 跳过远程检查。

### 3. 启动 Python Agent（端口 8000）

```powershell
cd agent
& "D:\anaconda\envs\AI4Research\python.exe" run_agent.py --port 8000
```

- 健康检查：`http://127.0.0.1:8000/health`。
- Agent 从根目录 `.env` 读取模型、Milvus 与 MinIO 配置；`AGENT_INTERNAL_TOKEN` 必须与后端一致。
- 依赖见 [agent/requirements.txt](agent/requirements.txt)，已固定版本（含 SQLite / Postgres Checkpointer、Redis 与 `pypdf`）。
- Checkpoint 与运行快照默认持久化到 `agent/.data/`（已 gitignore）；可设置 `AGENT_DATA_DIR` 指向其他目录。该数据目录与 MySQL 业务数据相互独立。
- Windows 上启用 `AGENT_CHECKPOINT_BACKEND=postgres` 时必须使用 [agent/run_agent.py](agent/run_agent.py)：它用 `SelectorEventLoop` 启动 Uvicorn，规避 psycopg 异步连接不支持 Windows 默认 `ProactorEventLoop` 的问题。
- 可选构建 PDF 解析沙箱镜像：`docker build -t ai4research-pdf-parser:local agent/parser`；随后在 `.env` 设置 `AGENT_PARSER_SANDBOX_ENABLED=true`（Windows 如 `docker` 不在 PATH，设置 `AGENT_PARSER_DOCKER_PATH`）。需要复用 per-user 容器时再设置 `AGENT_PARSER_POOL_ENABLED=true`（空闲回收 `AGENT_PARSER_POOL_IDLE_SECONDS`）。

#### 共享 Checkpoint / 多实例 Agent（可选）

默认仍是本地 SQLite + 文件运行快照。需要跨 Agent 实例恢复时：

```powershell
docker compose --profile cluster up -d postgres
# 在根目录 .env 中设置：
# AGENT_CHECKPOINT_BACKEND=postgres
# AGENT_RUN_STORE_BACKEND=redis
# AGENT_RECOVERY_SCAN_SECONDS=15
# AGENT_POSTGRES_URL=postgresql://ai4research:<password>@127.0.0.1:5432/ai4research_agent
# Java 后端（8080）使用多个 Agent 时：
# AGENT_BASE_URLS=http://127.0.0.1:8001,http://127.0.0.1:8002
& "D:\anaconda\envs\AI4Research\python.exe" run_agent.py --port 8001
& "D:\anaconda\envs\AI4Research\python.exe" run_agent.py --port 8002
```

各实例共享 Postgres Checkpointer 与 Redis 运行快照；Postgres advisory lock 保证同一 run 只有一个执行者。实例崩溃后，存活实例的周期恢复扫描会等待锁释放，然后用同一 `thread_id` 从 Postgres 恢复。Java 支持逗号分隔的 `AGENT_BASE_URLS`（为空时回退 `AGENT_BASE_URL`）：启动、恢复、重试和取消会依次尝试配置的实例，事件流连接失败会自动切换到下一个实例。非 owner 实例对活跃 run 的 cancel/retry 返回 409，Java 继续尝试直到找到 owner；如果所有实例都不可用，仍不能保证立即停止底层执行。未启用共享模式时，SQLite / 文件路径保持原行为。

### 4. 启动前端（端口 5173）

```powershell
cd frontend
pnpm install
pnpm dev
```

打开 `http://127.0.0.1:5173`。前端通过 Vite 代理把 `/api` 转发到 `http://localhost:8080`，不直接访问 Agent。

### 5. 登录

- 注册：登录页的「注册」标签，默认开放；`.env` 中设置 `APP_REGISTRATION_ENABLED=false` 可关闭。
- 管理员：用户名 `admin`，初始密码见 `.env` 的 `APP_ADMIN_PASSWORD`。
- 登录后可从左侧进入「账号设置」，修改显示名称、邮箱和密码；修改密码会吊销旧 Token 并返回新 Token。
- 管理员进入「用户管理」可搜索用户、查看今日剩余额度并重置任意用户当天的额度、停用 / 启用账号、调整角色与重置密码。管理员不能停用自己或修改自己的角色。

> 管理员密码只保存在 `.env` 中，不会出现在前端或日志里。登录后请先在「账号设置」中修改默认密码；仅修改 `.env` 不会更新已存在管理员的密码。

### 6. 全文、OCR、导出与邮件配置

- 导出使用后端配置项 `PANDOC_PATH`、`PANDOC_PDF_ENGINE`、`PANDOC_CJK_FONT`、`PANDOC_TIMEOUT_SECONDS`；本机默认指向 `D:/anaconda/Scripts/pandoc.exe` 与 `xelatex`。修改后需重启后端。`PANDOC_DOCX_REFERENCE_DOC`、`PANDOC_PDF_HEADER_INCLUDE`、`PANDOC_PDF_TEMPLATE` 支持自定义模板；修改模板内容后递增 `EXPORT_CACHE_VERSION` 可使导出缓存失效。
- 全文抓取使用 Agent 配置项 `AGENT_MAX_FULLTEXT_PAPERS`、`AGENT_FULLTEXT_CANDIDATE_PAPERS`、`AGENT_FULLTEXT_CHUNKS_PER_PAPER`、`AGENT_FULLTEXT_MAX_PAGES`、`AGENT_FULLTEXT_MAX_BYTES`、`AGENT_FULLTEXT_MAX_CHARS` 与 `AGENT_FULLTEXT_TIMEOUT_SECONDS`。修改后需重启 Agent。默认最多 3 篇全文、尝试 6 个候选 PDF、每篇取 5 个全文证据片段；抽取文本会识别常见论文章节标题，证据 `section` 形如 `fulltext:methods`；原文未识别出章节时回退 `fulltext`。`AGENT_FULLTEXT_CANDIDATE_PAPERS` 控制最多尝试的候选 PDF 数，某个 PDF 失败后会继续尝试后续候选。
- 参考文献/入选论文默认数量由 `AGENT_MAX_PAPERS` 控制（默认 6）；新建任务可输入 2–200 的整数并写入该任务的 `options.reference_count`，只影响当前任务，未填写时使用全局默认值。目标数量较大时 Agent 会扩大各检索源的候选结果数和去重/排序上限；实际参考文献数仍可能少于上限（检索结果不足、去重后较少或上游接口限流）。数量越大，检索和写作耗时、token 消耗也会明显增加。
- 检索与引用图扩展：`AGENT_MAX_QUERIES`（默认 6）、`AGENT_CITATION_EXPANSION_ENABLED`、`AGENT_CITATION_SEED_LIMIT`（默认 1）、`AGENT_CITATION_RESULTS_PER_SEED`；OpenAlex 建议配置免费的 `OPENALEX_API_KEY`（2026 年官方 API 已提供免费 Key，无 Key 时按网络共享每日额度，容易 429）；OpenAlex/Crossref/arXiv 查询预算分别为 `AGENT_OPENALEX_QUERY_LIMIT`（默认 3）、`AGENT_CROSSREF_QUERY_LIMIT`（6）、`AGENT_ARXIV_QUERY_LIMIT`（4）；请求限速使用 `AGENT_OPENALEX_MIN_INTERVAL_SECONDS`、`AGENT_CROSSREF_MIN_INTERVAL_SECONDS`、`AGENT_ARXIV_MIN_INTERVAL_SECONDS` 与 `AGENT_SEMANTIC_SCHOLAR_MIN_INTERVAL_SECONDS`（默认 1.5）；LLM 瞬时错误重试次数使用 `LLM_CHAT_HTTP_RETRIES`（默认 4）。章节级证据检索使用 `AGENT_SECTION_RETRIEVAL_ENABLED`、`AGENT_SECTION_RETRIEVAL_CANDIDATES` 与 `AGENT_SECTION_RETRIEVAL_RERANK`；证据召回使用 `AGENT_EVIDENCE_QUERY_LIMIT`（默认 7，包含原问题和最多 6 条扩展查询）。Semantic Scholar 的 `SEMANTIC_SCHOLAR_API_KEY` 可选，未配置时使用公开接口并可能部分失败。
- 证据召回使用 `AGENT_EVIDENCE_CANDIDATES`（默认 24）、`AGENT_EVIDENCE_RERANK_TOP_N`（默认 12）、`AGENT_EVIDENCE_TOP_K`（默认 8）与 `AGENT_EVIDENCE_MMR_LAMBDA`（默认 0.7）：对问题、关键词和扩展检索式分别做向量召回，与 BM25 词法结果融合，再经过 chunk rerank 和 MMR；大纲确认后再按章节执行一轮章节级检索。修改后需重启 Agent。
- 分章节写作使用 `AGENT_SECTION_WRITING_ENABLED`、`AGENT_MAX_WRITE_SECTIONS`、`AGENT_SECTION_SOURCE_PAPERS`、`AGENT_SECTION_EVIDENCE`、`AGENT_SECTION_CONCURRENCY` 与 `AGENT_CRITIC_ENABLED`；大纲超过最大章节数时自动回退整篇写作。critic 修订使用 Reviewer 模型审稿、Writer 模型局部修订。
- 引用与评审配置：`REVIEWER_LLM_BASE_URL` / `REVIEWER_LLM_API_KEY` / `REVIEWER_LLM_MODEL`（未配置时复用 `LLM_*`）、`REVIEWER_LLM_TIMEOUT_SECONDS`、`REVIEWER_LLM_MAX_TOKENS`、`AGENT_CLAIM_VERIFICATION_ENABLED`、`AGENT_CLAIM_VERIFICATION_MAX_CLAIMS`、`AGENT_CLAIM_ESCALATION_CONFIDENCE`、`AGENT_CLAIM_PREFILTER_*`、`AGENT_FAST_REVIEWER_ENABLED`、`FAST_REVIEWER_LLM_*`。当前实现只把正文实际引用的文献写入参考文献列表，并在 `result.json` 中写入 `claim_report`、`critic_report`、`outline_review` 与 `quality_metrics`；`quality_metrics` 包含 `claim_support_rate`、`claim_escalated_count`、`claim_rule_count`。如果 Reviewer 使用带 reasoning 的模型，需要把 `REVIEWER_LLM_MAX_TOKENS` 调高，否则可能只返回 `reasoning_content` 而最终 JSON 为空；本地按当前模型配置为 32000，代码默认值为 16000。Fast tier 默认关闭：部分中转站会对快速模型注入额外隐藏 prompt，上线前需先测成本。
- 无人工大纲确认：设置 `AGENT_AUTO_CONFIRM_OUTLINE=true` 后，大纲由 Reviewer 模型自动审稿；不通过时由 Writer 模型修订一次，仍按自动流程继续。默认仍为 `false`，保留人工确认与前端编辑。
- 质量评测：`agent/evaluation/run_retrieval_benchmark.py` 运行固定检索基线与期望标题召回率；`agent/evaluation/aggregate_quality.py` 聚合 `result.json` 中的 `quality_metrics`。说明见 `agent/evaluation/README.md`。
- GROBID 默认关闭；启动 `docker compose --profile grobid up -d grobid` 后，在根目录 `.env` 设置 `AGENT_GROBID_URL=http://127.0.0.1:8070`（超时 `AGENT_GROBID_TIMEOUT_SECONDS`，默认 120 秒）。GROBID 返回过短或失败时自动回退 pypdf / OCR。
- PDF 解析沙箱默认关闭；构建 `ai4research-pdf-parser:local` 并设置 `AGENT_PARSER_SANDBOX_ENABLED=true` 后，pypdf 回退解析在一次性容器中执行：无网络、只读根文件系统、cap drop、只读临时目录、内存/PID 限额、以非 root UID 运行，并带 `ai4r.user_id` / `ai4r.task_id` 标签。容器只接收当前任务的一个 PDF；GROBID 仍是独立的共享服务。Linux 上容器启动较快；当前 Windows Docker Desktop 实测容器启动可能需数十秒，故默认关闭。
- 长期 per-user 容器池：设置 `AGENT_PARSER_POOL_ENABLED=true` 后，Agent 在首次解析时为每个用户启动一个长期容器，后续请求通过帧协议在同一容器内复用，空闲超过 `AGENT_PARSER_POOL_IDLE_SECONDS` 后回收。容器仍无网络、只读、非 root、内存/PID 限额并带 `ai4r.user_id` 标签；同一用户的解析串行执行，不同用户使用不同容器。容器池失败会自动回退一次性容器。多 Agent 同机部署建议为每个 Agent 设置不同的 `AGENT_INSTANCE_ID`（留空使用 hostname-pid）。
- OCR 默认关闭；设置 `AGENT_OCR_ENABLED=true` 后，扫描版 PDF 的文本过短时会调用 `pdftoppm` + `tesseract`，语言由 `AGENT_OCR_LANGUAGES` 指定。二进制可通过 `AGENT_OCR_TESSERACT_PATH` / `AGENT_OCR_PDFTOPPM_PATH` / `AGENT_OCR_TESSDATA_DIR` 覆盖。启用解析沙箱时 OCR 在同一容器内运行，Agent 会把语言、页数、DPI、最小字符数和超时传入容器；镜像默认只安装英文 Tesseract 数据，其他语言需在 `agent/parser/Dockerfile` 添加对应的 `tesseract-ocr-data-*` 包。本地 Tesseract/Poppler 仅在未启用沙箱时使用。
- 邮件默认关闭。设置 `MAIL_ENABLED=true`、`MAIL_HOST` 等后启用验证邮件、找回密码邮件；`MAIL_SMTP_AUTH` / `MAIL_STARTTLS` 可按 SMTP 服务调整。管理员的不依赖邮件的直接重置密码始终可用。
- 模型预算：`AGENT_TOKEN_BUDGET` 默认 200000（0 表示不限制）；Agent 在继续调用 Chat 前检查，超出预算会终止任务。统计包含 Chat、Embedding 与 Rerank。
- Redis 任务队列、恢复扫描与断线重连参数：`AGENT_STREAM_MAX_RECONNECTS`、`TASK_RECOVERY_INTERVAL_MS`、`TASK_RECOVERY_INITIAL_DELAY_MS`、`TASK_RECOVERY_STALE_SECONDS`。
- 共享 Checkpoint：`AGENT_CHECKPOINT_BACKEND=postgres`、`AGENT_RUN_STORE_BACKEND=redis`、`AGENT_RECOVERY_SCAN_SECONDS`、`AGENT_POSTGRES_URL`；Postgres 由 `docker compose --profile cluster up -d postgres` 提供。默认保持 SQLite / 文件模式。
- 大纲确认 / Checkpoint 数据位于 `agent/.data/`；如需备份或彻底清理测试运行状态，可在 Agent 停止后处理该目录。运行元数据与事件在每次事件后落盘。

## 用户、隔离与配额

### 用户管理（v0.7 已实现）

- 注册 / 登录：BCrypt 密码哈希（强度 12）、JWT HS256、24 小时过期、`token_version` 版本校验。
- 登录失败限流：按用户名在 Redis 中记录，15 分钟内最多 5 次失败。
- 邮箱验证：注册 / 修改邮箱后发送一次性验证链接；`account_token` 仅存 SHA-256 哈希，24 小时过期，单次使用；验证后 `email_verified=true`。已有账号在迁移时保留可用状态。
- 找回密码：`forgot-password` 仅对已存在邮箱发送 30 分钟一次性重置链接，接口返回统一提示以避免枚举账号；重置成功会轮换 `token_version` 吊销旧会话。
- 管理员重置：管理员可在用户管理中直接设置新密码（不影响邮箱验证状态），也可配置 SMTP 让用户自行验证 / 重置；管理员不能重置自己的密码。
- 邮箱验证强制模式：`APP_EMAIL_VERIFICATION_REQUIRED=true` 时普通用户未验证邮箱不能登录，注册接口返回 `token: null` 与 `email_verification_pending: true`，前端等待用户完成验证；默认关闭。
- 管理员用户管理：搜索、分页、角色调整（`USER` / `ADMIN`）、启用 / 停用、今日剩余额度查看与重置。
- 安全约束：管理员不能停用自己；不能修改自己的角色；停用账号、修改角色或改密码都会递增 `token_version`，旧 Token 立即失效。
- 自助账号设置：更新显示名称 / 邮箱、修改密码（旧密码校验；改密后原会话失效，当前会话自动换新 Token）；邮箱变更会重新进入待验证状态。
- 管理员初始账号：由启动时的 `.env` 配置创建；已存在时不会覆盖。

### 用户环境隔离

当前是**逻辑隔离**，不是每个用户单独的操作系统容器：

- MySQL：`project` 归属 `owner_id`，`research_task`、`task_run`、`task_event`、`task_artifact` 归属 `user_id`，`daily_quota` 以 `user_id + quota_date` 归属；业务查询都带当前登录用户过滤。
- API：任务详情、SSE 事件、综述读取的路径都会校验 `task.user_id == currentUser.id`；越权返回 404。管理员也不能查看其他用户的任务正文。
- MinIO：对象键固定为 `users/{user_id}/tasks/{task_id}/{artifact}`，Agent 写入前校验归属。
- Milvus：`paper_chunks` 集合使用 `user_id` 作为 partition key，检索与删除都带 `user_id` + `task_id` 过滤。
- Redis：用于登录失败限流、`ai4r:queue:research` 任务队列、`ai4r:task-events` SSE pub/sub、恢复扫描 leader 锁，以及可选共享模式下的 Agent 运行快照；LangGraph Checkpoint 默认仍是 Agent 本地 SQLite 文件，启用 `AGENT_CHECKPOINT_BACKEND=postgres` 后迁移到 Postgres，不放在 Redis。

### 每日配额

- 每个用户每天最多创建 3 个研究任务（`APP_QUOTA_DAILY_LIMIT`，默认 3），时区为 `Asia/Shanghai`，次日 00:00 重置。管理员可重置任意用户当天的额度：只把当天的 `used_count` 置 0，不改变历史日期或全局上限。
- 配额在「创建任务」的同一数据库事务中原子扣减：`daily_quota` 表先 `INSERT IGNORE`，再 `SELECT ... FOR UPDATE`，最后 `used_count + 1`。并发创建也不会超发。
- 幂等键重试不会重复扣配额；创建任务后即便任务失败，当前实现也不退回配额。
- 任务创建成功后返回最新额度；超限返回 HTTP 429 `QUOTA_EXCEEDED`。

## 已实现的研究流程

Agent 的主流程现在是带人工确认与持久化暂停的 LangGraph 状态图：

```text
query_expand → search → dedupe_rank → fetch_fulltext → extract_notes → retrieve_evidence
  → outline → confirm_outline (interrupt) → retrieve_section_evidence → write → verify_citations → finalize
```

- **检索**：OpenAlex、arXiv、Crossref 三个适配器；Query expansion 默认生成最多 6 条查询，覆盖概念、方法、评测、局限和应用，可配置 `AGENT_MAX_QUERIES`。搜索结果会以引用量较高的种子论文调用 Semantic Scholar Graph API 做 references / citations 一跳扩展，再统一去重；单个来源或引用图请求失败记录警告并继续，不中断任务。
- **排序**：去重后用 BGE Rerank 选出重点论文；Rerank 不可用时会按检索顺序降级。
- **全文**：对选中文献中的直接开放获取 PDF 抓取正文（默认最多 2 篇、30 页、8 万字、20MB）。配置 `AGENT_GROBID_URL` 时优先调用 GROBID，解析 TEI 的摘要、章节段落与图表标题并渲染为带章节标题的文本；未配置或解析失败时用 `pypdf` 抽取并按 Abstract / Introduction / Methods / Results / Discussion 等章节标题标注片段；扫描件可选用 Tesseract OCR（需 `pdftoppm`）。没有 PDF、解析失败或 OCR 不可用时回退使用摘要并记录 warning。
- **证据**：摘要或全文片段经 BGE Embedding 写入 Milvus；证据召回对问题、关键词和扩展检索式分别做向量检索，与 BM25 词法结果 RRF 融合，再经过 chunk rerank 与 MMR；检索失败时回退到本地片段。大纲确认后新增 `retrieve_section_evidence`，按二级章节标题和要点再次检索章节级证据，供对应章节写作使用。`result.json` 的记录包含 `evidence_level`（`fulltext` / `abstract`）、`fulltext_chars` 和证据片段所属 `section`（如 `fulltext:methods`）。
- **大纲确认**：`outline` 生成可编辑 Markdown 大纲；`confirm_outline` 默认使用 LangGraph `interrupt()` 暂停。Java 把任务状态置为 `AWAITING_CONFIRM`，浏览器可编辑大纲后提交确认，也可取消。设置 `AGENT_AUTO_CONFIRM_OUTLINE=true` 时改由 Reviewer 模型自动审稿/确认，不暂停任务。
- **Checkpoint 与恢复**：默认每个 run 使用 LangGraph `AsyncSqliteSaver`，运行元数据与事件每次事件后写入 `agent/.data/runs/{run_id}.json`。启用共享模式后使用 `AsyncPostgresSaver`，运行快照写入 Redis，执行权由 Postgres advisory lock 分配；`AGENT_RECOVERY_SCAN_SECONDS` 周期扫描可从其他实例恢复 RUNNING / PENDING run。节点异常在预算允许时自动从 Checkpoint 重试（`AGENT_AUTO_RETRIES`），Java 事件流断线后自动重连，恢复扫描会重新挂接长时间无进展的非终态任务。自动重试耗尽后仍为 FAILED 的任务可通过前端“从失败处重试”或 `POST /api/tasks/{id}/retry` 手动从 Checkpoint 续跑；没有 Checkpoint 或 Agent 运行已终结的失败任务需重新发起。
- **失败任务重试**：Java 先调用 Agent `/internal/runs/{run_id}/retry`，再以 `RETRYING` 状态重新挂接事件流；Agent 会追加 `run.retried` 审计事件（不重置事件序号），随后从 Checkpoint 恢复。若 Java 之前因事件流中断把任务判为 FAILED、而 Agent 仍在运行，重试只重新挂接该 run，不会重复启动。SSE 在重试后会过滤 `run.retried` 之前的旧终态事件，避免重连立即关闭。重试不会再次扣减每日配额。
- **已取消任务重新运行**：仅 `CANCELLED` 任务支持 `POST /api/tasks/{id}/rerun`。它创建新的 task_id/run_id，复制原任务的 question、keywords 和 options（含 `reference_count`），返回与创建任务相同的 `CreateTaskResponse`，并消耗 1 次每日额度；原取消任务及其事件、Checkpoint 和产物保持不变。该接口支持可选 `Idempotency-Key`，重复提交返回同一个新任务。非取消状态返回 400 `TASK_NOT_CANCELLED`。
- **Redis 任务队列**：任务创建后写入 Redis Stream `ai4r:queue:research`，各后端实例作为 `ai4r-workers` 消费组成员取出并交给本地编排器；Redis 不可用时回退为本地启动。任务队列是调度层，不是业务真相源；业务任务和事件仍落 MySQL。
- **多实例 SSE**：事件由 Java 经 `ai4r:task-events` Redis pub/sub 转发，随后本机/远端实例向各自的 SSE 连接推送；MySQL `task_event` 仍负责重放和 `Last-Event-ID` 续传。单实例场景下行为保持不变。
- **写作**：默认按已确认大纲分章节检索证据并写作，控制每节篇幅；之后由 Reviewer 模型做 critic，中高等级问题交给 Writer 修订一次。章节过多或分章节调用不可用时回退整篇写作；整篇写作使用 Chat 流式 SSE 请求，避免长输出被中转站网关超时截断。
- **引用核验**：验证引用编号，只把正文实际引用的文献写入参考文献并重新编号；同时用 Reviewer 抽取带引用的句子、结合论文摘要与证据做 claim-level 支撑核验。`result.json` 记录 `citation_report`、`claim_report`、`critic_report` 与 `outline_review`。
- **产物**：`review.md` 和 `result.json` 上传到 MinIO，同时通过 `task_artifact` 记录；`result.json` 还记录 `outline`、证据、`budget`、`model_usage` 与 `quality_metrics`。
- **模型用量**：Java 在 `result_json` 产物事件到达时解析用量，写入 `model_usage` 表；记录 Chat、Embedding、Rerank 各节点的模型与 prompt / completion / total tokens。`GET /api/tasks/{id}/usage` 返回逐节点明细和预算进度；任务详情页以可折叠面板展示。预算由 `AGENT_TOKEN_BUDGET` 控制，默认 200000。
- **导出**：Java 在下载时从已保存的 `review.md` 生成 Markdown、DOCX 或 PDF（Pandoc + XeLaTeX，CJK 字体可通过环境变量配置）。DOCX / PDF 结果会按内容与模板配置哈希缓存到 MinIO，响应带 `X-Export-Cache: HIT|MISS`；模板可通过 `PANDOC_*_TEMPLATE` / `PANDOC_DOCX_REFERENCE_DOC` 配置。
- **实时进度**：Agent 事件由 Java 持久化到 MySQL 并经 Redis 广播；浏览器用 `fetch` + `Authorization` 消费 SSE，支持 `Last-Event-ID` 续传和序号去重。Agent 暂停时其内部事件流结束，但 Java 对浏览器的 SSE 保持连接，确认后会继续推送。
- **取消**：`POST /api/tasks/{id}/cancel` 先在 Java 侧立即把任务置为 `CANCELLED` 并发布事件，再尽力通知 Agent 停止对应 run；即使 Agent 暂时不可用，任务也不会保持运行状态。
- **账号安全**：注册 / 改邮箱会发送验证链接；支持找回密码、管理员直接重置；`account_token` 只存哈希，一次性且带过期时间。相关前端页面与 API 见下方。

前端页面：

| 路径 | 说明 |
|---|---|
| `/login` | 登录 / 注册、忘记密码入口、邮箱验证提示 |
| `/forgot-password` | 输入注册邮箱，发送密码重置链接 |
| `/reset-password?token=…` | 设置新密码，成功后跳转登录 |
| `/verify-email?token=…` | 邮箱验证结果页；重复挂载不会重复消费令牌 |
| `/` | 工作台：今日额度、最近任务、研究流程说明 |
| `/tasks/new` | 新建研究：问题、关键词、可选参考文献数量、额度提示、幂等提交 |
| `/tasks/:id` | 进度环、节点时间线、实时动态、可编辑大纲确认、取消任务、失败重试、已取消任务重新运行、综述正文、来源与证据等级、模型用量面板、Markdown / DOCX / PDF 下载 |
| `/account` | 账号设置：资料与密码、邮箱验证状态与重发 |
| `/admin/users` | 管理员用户管理（仅 ADMIN）；支持邮箱验证状态查看、今日剩余额度展示与重置、直接重置密码 |
| `/403`、404 | 无权限 / 页面不存在 |

## API 摘要

认证与账号（除注册 / 登录 / 找回密码 / 验证邮箱外均需 `Authorization: Bearer <token>`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/auth/register` | 注册；默认自动登录；强制邮箱验证模式下返回 `token: null`、`email_verification_pending: true` |
| POST | `/api/auth/login` | 登录；强制验证模式下未验证账号返回 `EMAIL_NOT_VERIFIED` |
| GET | `/api/auth/me` | 当前用户（含 `email_verified`）与额度 |
| PATCH | `/api/auth/profile` | 更新显示名称 / 邮箱；邮箱变化后重新待验证 |
| POST | `/api/auth/change-password` | 校验当前密码并修改，返回新 Token |
| POST | `/api/auth/verify-email` | 消费一次性验证令牌并设置邮箱已验证 |
| POST | `/api/auth/resend-verification` | 按邮箱重发验证链接（统一提示，避免枚举） |
| POST | `/api/auth/forgot-password` | 按邮箱发送 30 分钟重置链接（统一提示） |
| POST | `/api/auth/reset-password` | 消费一次性重置令牌并设置新密码，轮换 Token 版本 |
| GET | `/api/quota` | 当日额度 |

任务：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/tasks` | 当前用户的任务列表 |
| POST | `/api/tasks` | 创建任务；可带 `Idempotency-Key`；同时扣当日配额 |
| GET | `/api/tasks/{id}` | 任务详情（仅所有者） |
| GET | `/api/tasks/{id}/events` | SSE；支持 `Last-Event-ID` |
| GET | `/api/tasks/{id}/review` | 综述 Markdown 与结构化引用结果 |
| POST | `/api/tasks/{id}/confirm` | 提交编辑后的大纲并恢复暂停的 Agent 图；`TASK_NOT_AWAITING_CONFIRM` / `TASK_BUSY` 返回 409 |
| POST | `/api/tasks/{id}/retry` | 失败任务从最近 Checkpoint 手动恢复；不重新扣配额；无 Checkpoint 返回 409 `TASK_NOT_RETRYABLE` |
| POST | `/api/tasks/{id}/rerun` | 基于已取消任务创建新任务；复制问题、关键词和 options，消耗 1 次额度；原任务保留 |
| POST | `/api/tasks/{id}/cancel` | 取消任务；先落业务状态，再通知 Agent 停止 |
| GET | `/api/tasks/{id}/exports/{format}` | 下载综述；`format` 为 `md` / `docx` / `pdf`；DOCX/PDF 命中 MinIO 缓存，响应带 `X-Export-Cache` |
| GET | `/api/tasks/{id}/usage` | 模型用量汇总、逐节点明细、token 预算与剩余额度；旧任务首次访问会从 `result.json` 回填 |

管理员（仅 ADMIN）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/admin/users` | 搜索 / 分页用户并附带今日额度与邮箱验证状态 |
| PATCH | `/api/admin/users/{id}` | 停用 / 启用或调整角色 |
| POST | `/api/admin/users/{id}/reset-password` | 管理员直接设置目标用户的新密码；不能重置自己 |
| POST | `/api/admin/users/{id}/reset-quota` | 管理员重置目标用户当天已用额度；历史日期不变 |

JSON 字段统一使用 `snake_case`（Spring Jackson 配置）。错误响应格式为 `{code, message, details?}`。

## 当前边界与后续工作

这不是架构设计中的全部能力，当前 MVP 保留以下边界：

- **自动恢复与手动重试范围**：Agent 重启会恢复 RUNNING / PENDING run；同一 run 内节点异常会按 `AGENT_AUTO_RETRIES` 从 Checkpoint 重试；Java 恢复扫描会重新挂接长时间无进展的任务。自动重试耗尽、模型错误或预算耗尽的任务仍为 FAILED，但可在存在 Checkpoint 时从失败处手动重试；没有 Checkpoint、Agent 侧 run 已 COMPLETED/CANCELLED 或任务已取消的情况不能重试，需要重新发起。默认 Checkpoint 是每 run 一个本地 SQLite 文件；共享模式使用 Postgres Checkpointer + Redis 运行快照 + advisory lock。解析沙箱可选择 per-task 一次性容器或 per-user 长期容器池，OCR 也在容器内执行。
- **全文范围**：只尝试所选论文中的直接开放获取 PDF，默认最多 2 篇、30 页、8 万字、20MB；GROBID 为可选独立容器，其章节 / 摘要 / 图表标题解析默认关闭；未配置时仍使用基于标题规则的 pypdf 抽取与可选 Tesseract + Poppler OCR。可选 `AGENT_PARSER_SANDBOX_ENABLED` 让 pypdf 与 OCR 在无网络、只读的容器中按用户/任务运行；`AGENT_PARSER_POOL_ENABLED` 可进一步切换为 per-user 长期复用容器。
- **MinerU 评估**：当前环境未安装 `mineru` / `magic-pdf`，也没有 MinerU 镜像或 GPU；MinerU 的模型权重与镜像体积不适合作为默认本地依赖。因此未接入未经验证的 MinerU；GROBID 作为当前可运行的深层解析方案。后续若接入，应作为独立可选服务、与 GROBID 同级回退，并通过配置切换，而不是进入 Agent 进程。
- **检索范围**：仅 OpenAlex / arXiv / Crossref；未接 Semantic Scholar / Unpaywall / Serper，也未实现 BM25 + 稠密向量的完整混合检索。
- **Redis 用途**：登录限流、`ai4r:queue:research` 任务队列、`ai4r:task-events` SSE pub/sub、恢复扫描 leader 锁；MySQL 仍是任务、事件与配额真相源，LangGraph Checkpoint 不在 Redis。任务队列 worker 在调度本地编排器后确认消息，极端崩溃窗口依赖任务级恢复扫描兜底。
- **模型用量与成本**：`model_usage` 表与页面记录 Chat / Embedding / Rerank token；预算是 token 上限，不是货币成本，也没有供应商价格表、页面内预算编辑或按用户/项目成本预算。预算在每次继续调用 Chat 前检查；单次 writer 输出可能超过剩余额度后才在结果中标记 warning。
- **导出**：依赖本机 Pandoc 与 XeLaTeX；模板路径可配置但没有内置模板文件；缓存键包含内容和模板配置哈希，修改模板文件内容后需要递增 `EXPORT_CACHE_VERSION`。旧缓存对象不会自动清理。
- **取消语义**：Java 立即把任务置为终态并发布事件，随后尽力通知 Agent 停止；如果 Agent 不可达，底层执行可能短暂继续，但任务不会重新变为运行中。
- **单实例 / 扩展**：任务队列和 SSE 已支持多后端实例；Agent 还提供可选 Postgres Checkpointer + Redis 运行快照 + advisory lock 的多实例恢复模式。Java 可通过 `AGENT_BASE_URLS` 配置多个 Agent 并自动轮询/故障转移，事件流连接失败会切换实例，非 owner 的 cancel/retry 返回 409 后由 Java 继续尝试。默认 SQLite / 文件模式仍按本机目录运行；per-user 解析容器池是可选优化。
- **深层解析**：当前只接入 GROBID 与本地 pypdf/OCR；MinerU 仅完成可行性评估，未安装、未接入，也没有尚未验证的 MinerU 运行路径。
- **账户治理**：已有邮箱验证、找回密码和管理员直接重置；邮件功能需要自备 SMTP，未配置时只能使用管理员直接重置。暂无注册验证码、2FA、邮箱变更的双向确认或管理员批量操作。
- **隔离级别**：业务数据为逻辑租户隔离；GROBID 与可选 pypdf/OCR 解析容器提供了进程级隔离。默认按任务创建容器并标注用户/任务；启用容器池后同一用户的任务复用同一容器，不同用户不共享容器。PDF/OCR 仍应视为不可信输入，后续仍需关注容器运行时与镜像供应链的安全。

## 本地基础设施（Docker Compose）

[docker-compose.yml](docker-compose.yml) 启动本地开发依赖；所有端口都只绑定 `127.0.0.1`。

| 服务 | 镜像 | 本机端口 | 说明 |
|---|---|---|---|
| MySQL | `mysql:8.4` | 3306 | 数据库名与账号见 `.env` |
| Redis | `redis:7.4-alpine` | 6379 | 登录限流；AOF 开启 |
| MinIO | `milvusdb/minio:RELEASE.2024-12-18T13-15-44Z` | 9000 / 9001 | S3 API / Console |
| etcd | `quay.io/coreos/etcd:v3.5.25` | 仅容器网络 | Milvus 元数据 |
| MinIO（Milvus 内部） | `milvusdb/minio:RELEASE.2024-12-18T13-15-44Z` | 仅容器网络 | Milvus 对象存储 |
| Milvus | `milvusdb/milvus:v2.6.27` | 19530 / 9091 | Standalone |

```powershell
docker compose up -d
docker compose ps
docker compose logs -f milvus
docker compose down          # 保留数据
# docker compose down -v     # 危险：删除所有本地数据卷
```

- MySQL root / 应用密码、MinIO 凭据都在 `.env`，不要提交。
- 数据卷为 `ai4research_*` 命名卷，数据在 Docker Desktop 数据目录（本机已迁到 D 盘）。
- 若 Docker Hub 拉取慢，可在 Docker Desktop 的 Docker Engine 设置中配置国内镜像源；本机已配置。

## 模型与外部 API

- Chat：OpenAI-compatible 中转站（`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_CHAT_MODEL`）。
- 独立 Reviewer / Verifier：可配置不同的 OpenAI-compatible 地址、Key 与模型（`REVIEWER_LLM_*`）；未配置时回退到 Chat 模型。用于大纲自动审稿、critic 审稿和 claim-level 引用支撑核验。
- Embedding：`BAAI/bge-m3`，1024 维。
- Rerank：`BAAI/bge-reranker-v2-m3`。
- 当前实测：中转站 Chat 与 tool calling 可用，但中转站不提供 Embedding / Rerank；这两类模型由硅基流动 BGE API 提供。配置示例：

```dotenv
LLM_BASE_URL=https://你的中转站/v1
LLM_API_KEY=sk-...
LLM_CHAT_MODEL=...

# 独立 Reviewer / Verifier API；留空则复用上面的 LLM_* 配置
REVIEWER_LLM_BASE_URL=
REVIEWER_LLM_API_KEY=
REVIEWER_LLM_MODEL=另一个模型名
REVIEWER_LLM_TIMEOUT_SECONDS=180
REVIEWER_LLM_MAX_TOKENS=32000
# 可选快速 Reviewer；当前中转站实测隐藏 prompt 开销不稳定，默认关闭
FAST_REVIEWER_LLM_MODEL=codex-auto-review
AGENT_FAST_REVIEWER_ENABLED=false
AGENT_CLAIM_PREFILTER_ENABLED=true
AGENT_CLAIM_PREFILTER_MIN_OVERLAP=0.5

EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
EMBEDDING_API_KEY=...
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DIM=1024

RERANK_BASE_URL=https://api.siliconflow.cn/v1
RERANK_API_KEY=...
RERANK_MODEL=BAAI/bge-reranker-v2-m3
```

- 模型接入探测 / 本地 mock 脚本属于本机 `scripts/`，该目录已加入 `.gitignore`，不随仓库分发；需要时请在本地维护。
- 完整变量见 [.env.example](.env.example)。
- 模型 Key 只放服务端 `.env`；前端不持有、不转发任何 Key。

## 本地验证记录（2026-12-18 ～ 2026-12-19）

以下验证均在本地完成：

- 后端 API：管理员登录 / 用户列表 / 角色调整 / 禁用与重新启用、跨用户任务与综述访问 404、管理员访问他人任务 404、创建任务、幂等重试、SSE 事件、综述读取。
- 配额：数据库配额置满后创建任务返回 429 `QUOTA_EXCEEDED`，且不新增任务；旧用例中消费 1 次后剩余 2 次。
- 账号接口：资料更新、空字段回退 / 清空、错误当前密码、相同密码、改密后旧 Token 401、新 Token 可用、新密码登录。
- 登录限流：连续 5 次错误密码后，第 6 次返回 429。
- SSE 回放：用合成任务事件验证 `Last-Event-ID: 0` 返回事件 1、2，`Last-Event-ID: 1` 仅返回事件 2。
- 最终验收专项：为 A 用户创建含 MinIO 产物的合成任务，B 用户与管理员读取任务 / SSE / 综述均返回 404；Milvus 在相同 task 下为两个用户写入向量，检索只返回各自用户的数据；配额置满后创建任务返回 429。
- 人工大纲流程：浏览器编辑大纲并确认，Agent 在进程重启后从 SQLite Checkpoint 恢复，最终综述与 `result.json` 均包含用户编辑的大纲标记；确认面板在完成前关闭。
- 全文证据：开放获取 PDF 通过 `pypdf` 抽取，测试任务中 2 篇文献使用全文证据，`result.json` 的 `evidence_level` 与页面证据徽标一致。
- 取消：暂停中的任务通过浏览器确认对话框取消，页面显示已取消，API 返回 `CANCELLED`。
- 导出：已完成任务的 Markdown / DOCX / PDF 均可下载；DOCX 文件包含用户编辑内容，PDF 为有效 `%PDF`；跨用户导出返回 404，非法格式返回 400。
- 参考文献导出回归：修复旧 `review.md` 中参考文献条目仅单换行、被 GFM / Pandoc 合并成一段的问题；Agent 新产物以空行分隔，后端读取旧产物时兼容归一化。5 个 Java 单元测试、2 个 Agent 单元测试、合成任务的 review API / Markdown / DOCX / PDF 回归均识别出 6 条独立参考文献。
- Redis 队列与多实例 SSE：直接向 Stream 入队后 worker 消费并确认；两个后端实例（8080 / 8081）共享 Redis 时，8080 上取消的任务事件在 8081 的 SSE 连接收到并关闭流。
- 恢复专项：真实任务经过 Redis 队列、大纲确认进入 WRITING 后终止 Agent，重启 Agent 后自动从 Checkpoint 恢复并完成；Java 重连后任务状态变为 COMPLETED。另用合成运行验证了 Java 恢复扫描可重新挂接 Agent run，并验证 LangGraph `ainvoke(None)` 从 Checkpoint 续跑与节点自动重试的单测。
- 失败任务手动重试：真实任务在 Java 判定 `Agent 服务事件流中断` 后进入 FAILED，Agent run 仍保持 RUNNING；重启 Agent 后通过 `POST /api/tasks/{id}/retry` 重新挂接，任务经 RETRYING 最终 COMPLETED。SSE 从 Last-Event-ID 0 重放时只收到 `run.retried`，不重放旧 `run.failed`；前端失败页“从失败处重试”按钮、确认弹窗、恢复后的综述展示均通过浏览器 E2E。Agent 端同时覆盖“FAILED run 从 Checkpoint 续跑”和“缺失 Checkpoint 拒绝重试”单测。
- GROBID 结构化解析：本地 `grobid/grobid:0.9.1-crf` 容器在 8070 启动，样例 arXiv PDF 抽取 28,304 字符，分离出 Abstract / Introduction / Background / Results / Conclusion 章节；`PdfTextService.fetch_text` 完整路径确认优先使用 GROBID。Agent 单测 43 项（含 TEI 解析、mock HTTP、解析沙箱参数、OCR 参数、帧协议、集群取消归属、单任务参考文献数量、claim 支撑核验、BM25/MMR、Semantic Scholar 引用图规范化、章节级证据上下文、PDF 候选保留、Claim 清理与大纲自动审稿）、Java 单测 19 项（含多 Agent 启动/重试/取消/事件流故障转移、重试事件状态变更、参考文献数量校验、管理员额度重置与已取消任务重新运行）通过；前端 `pnpm typecheck` / `pnpm build` 通过。
- 解析沙箱：`ai4research-pdf-parser:local` 镜像构建成功（184 MB，含 Poppler/Tesseract 英文数据），3 页样例 PDF 通过无网络/只读/非 root 容器解析出 8,930 字符；验证命令包含 `--network none`、`--read-only`、`--cap-drop ALL`、内存/PID 限制及 `ai4r.user_id` / `ai4r.task_id` 标签。图像型扫描 PDF 在容器内通过 Tesseract OCR 提取出 642 字符，完整 `PdfTextService.fetch_text` 路径返回 642 字符。Windows Docker Desktop 下单次容器启动波动较大（几十秒），因此默认关闭，GROBID 仍为主要的结构化解析路径。
- 长期 per-user 解析容器池：同一用户连续两次解析耗时 2.19s 与 0.13s，容器复用后第二次解析不再承担启动开销；同一容器随后完成 OCR（1.73s，642 字符），测试结束容器被回收。单元测试覆盖帧协议在错误响应后继续处理下一请求。
- 共享 Checkpoint / 多实例 Agent 恢复：两个使用不同本地数据目录的 Agent 实例共享 Postgres Checkpointer 与 Redis 运行快照；A 创建 run 并进入 WRITING 后被终止，B 通过周期恢复扫描在等待 advisory lock 释放后从同一 `thread_id` 续跑并完成，Postgres 中该 run 有 13 条 Checkpoint 记录。B 在 A 运行前能读取到 AWAITING_CONFIRM 状态，证明运行快照不是本地文件共享。Windows 下通过 `run_agent.py` 的 SelectorEventLoop 启动器通过。
- Java 多 Agent 联调：测试后端配置 `AGENT_BASE_URLS` 指向两个集群 Agent。Task 启动落在 A、事件流连接 B；终止 B 后 Java 自动切换到 A 的事件流；重启 B 后终止持有 run 的 A，Java 事件流切回 B，B 通过周期恢复扫描从共享 Postgres Checkpoint 续跑，最终任务 COMPLETED，综述 40,464 字符。验证了 Java 启动/事件流故障转移、跨实例事件读取与 Agent 恢复的完整组合。测试后端与临时 Agent 已停止，测试用户/任务/产物已清理，生产 `8080` 恢复为单 Agent 默认配置。
- Java 多 Agent cancel/retry 联调：同一双 Agent 测试后端在 WRITING 阶段调用任务取消，Java 成功路由到持有 run 的 Agent，任务进入 CANCELLED；另建任务后停止两个有效 Agent，并以不可用 LLM 地址启动故障 Agent，任务真实进入 FAILED（错误为模型服务暂时不可用），随后重启两个有效 Agent 调用 `POST /api/tasks/{id}/retry`，任务从共享 Checkpoint 恢复并 COMPLETED，综述 41,508 字符。验证了多 Agent cancel 归属、真实失败后的 retry 与共享 Checkpoint 续跑。
- 单任务参考文献数量：`reference_count=1` 被后端以 400 `INVALID_REFERENCE_COUNT` 拒绝且不消耗额度；`reference_count=4` 的任务在 Checkpoint 中选出 4 篇 `ranked_papers`（index 1–4）；该任务写作阶段曾遇到上游 LLM 503，重试后完成，最终综述 26,557 字符且包含 4 条参考文献；未设置时回退全局 `AGENT_MAX_PAPERS=6`。
- 管理员重置每日额度：测试用户的今日额度先置为已用 2/3，普通用户调用管理员重置接口返回 403；管理员调用 `POST /api/admin/users/{id}/reset-quota` 返回 `used=0, remaining=3`，用户侧 `/quota` 同步为 0；不存在的用户返回 404。验证后测试用户与额度记录已清理。
- 已取消任务重新运行：任务在 AWAITING_CONFIRM 取消后调用 `POST /api/tasks/{id}/rerun`，返回 201 和新 task_id；新任务复制原问题、关键词与 `reference_count=4`，额度剩余从 2 变为 1；使用同一幂等键重复调用返回同一新任务；新任务取消后原任务保持 CANCELLED。测试用户、任务、额度、Run/Checkpoint 与 Milvus 数据已清理。
- RAG 质量优化实测：`reference_count=4` 的完整任务生成 23 篇候选、8 条证据、2 篇全文、4 条参考文献；critic 报告 11 个问题并完成一轮修订；claim-level 核验抽取 30 条带引用 claim，21 条有支撑、9 条标记无支撑（warning，未静默删除）；`quality_metrics`、`claim_report`、`critic_report`、`write.revision` 与 Reviewer 模型用量均写入 `result.json`。测试用户、任务、Run/Checkpoint、Milvus 与 MinIO 产物已清理。
- 离线检索基准：4 个 RAG / IR 问题在 6 条查询的 planner-style benchmark 下期望标题平均召回为 **1.00**（旧 2 条查询版本为 0.875，RAG 基础论文问题 0.50）；基准脚本与报告位于 `agent/evaluation/`。
- RAG 链路实测：一次真实任务使用 6 条扩展查询、30 篇候选、2 篇全文、6 条证据；大纲后为 5 个章节补充了章节级证据，`quality_metrics` 记录 `section_retrieved_count=5`；Semantic Scholar 引用图扩展部分失败但其余结果正常返回。第二轮调优任务使用 6 条查询、30 篇候选、3 篇全文、7 条证据，并为 6 个章节补充证据；配置 Semantic Scholar API Key 后单次 references/citations 扩展测试返回 10 篇且无 warning；详见 [RAG 优化验证记录](docs/rag-optimization-2026-12-20.md)。
- RAG A/B（n=10）：Baseline `12aea4e` vs Optimized `f258606`，候选从 16.2 增至 28.2、章节证据从 0 增至 5.6，但外部 Claim 支持率 75.49% → 70.15%、Critic 0.774 → 0.750、全文覆盖 1.4 → 0.6、总 token 增加约 15.9%；第二轮关闭章节 Rerank 并加入 PDF reserve 后，外部 Claim 支持率 65.64%、全文覆盖 0.2；第三轮修复搜索源限流后 OpenAlex 失败从 10/10 降到 0/10、全文覆盖恢复到 2.5、证据 Rerank 0.9786，但 Claim 支持率仍为 66.00%；第四轮限制报告长度并保护 critic 修订后报告词数 3,450 → 1,202、外部 Claim 74.67%、任务内 Claim 82.00%、Critic 0.732；10/10 个 critic 修订因长度增长被拒绝，Critic 实际未生效；第五轮增加 Claim 清理节点后外部 Claim 77.80%、任务内 Claim 87.16%，但全文覆盖 1.0、Critic 0.681、high issues 2.5，仍未通过综合验收；第六轮将删除改为最多 2 条、其余定向改写后，3 题 smoke 的 Claim 支持率达到 93.3%/100%/100%，但 OpenAlex 无 API Key 的共享日额度耗尽，3 题全文均为 0；配置免费 OpenAlex API Key 后第七轮完整 10 题外部评估：全文覆盖 2.7、Evidence Rerank 0.9829、外部 Claim 88.00%、任务内 Claim 91.75%、参考文献精度 100%，但 Critic 0.740、总 token 124.9k，Claim 指标首次明确提升。详见 [RAG A/B 报告](docs/ab-rag-2026-12-20.md)、[搜索源限流记录](docs/rag-rate-limit-2026-12-21.md) 与 [行业 RAG 优化记录](docs/rag-industry-practices-2026-12-21.md)。
- Agent A/B 实验（最终轮）：Baseline（`0b79e67`）与最终优化版各跑 2 个问题，参考文献精度 91.7% → 100%，claim 支持率 68.3% → 83.3%，全文覆盖 1 → 2 篇，报告词数下降 51.7%；但 Critic 分数 0.79 → 0.77，token 增加约 217%、耗时增加约 121%。详见 [A/B 报告](docs/ab-experiment-2026-12-19.md)。
- Token 优化实验：Fast Reviewer 因当前中转站隐藏 prompt 开销而未能省 token，已默认关闭；规则预筛使 claim 核验阶段 token 从 34,184/34,714 降到 21,070/20,684（约 -39%），但总 token 在本轮 n=2 中仍约 95.7k，未稳定下降；质量指标与上轮差异较大，详见 [Token 优化报告](docs/ab-token-optimization-2026-12-20.md)。
- 模型用量：任务完成后 `model_usage` 表自动写入 6 条记录（Chat / Embedding / Rerank），`GET /api/tasks/{id}/usage` 返回 31,125 tokens 与 200,000 限额；任务详情页用量面板显示总计、输入/输出、预算条（16%）和逐节点明细，浏览器测试无控制台错误。
- 全文增强：对 arXiv PDF 抽取文本并识别章节（测试任务出现 `fulltext:methodology`）；OCR 用本机 Tesseract 5.5.2 + Poppler 对扫描 PDF 完成抽取，证据章节与全文文本均正确。
- 账号安全：使用本地 SMTP 测试服务完成“注册验证邮件 → 验证邮箱 → 忘记密码邮件 → 重置密码 → 旧 Token 失效”；管理员直接重置密码后用户可用新密码登录。邮箱令牌一次性校验通过。
- 导出缓存：同一任务的 DOCX / PDF 首次下载返回 `X-Export-Cache: MISS`，第二次返回 `HIT`，且缓存对象落在任务前缀下。
- 前端安全页面：浏览器 smoke 验证 `/forgot-password`、`/reset-password`（缺少令牌状态）、`/verify-email`（缺少令牌状态）、登录页“忘记密码”入口，以及管理员用户页的重置密码入口。
- Agent：三源检索、摘要 / 全文证据、Milvus 向量写入 / 检索 / 清理、BGE Rerank / Embedding、综述生成、引用核验 6/6、Chat 流式输出去重与超时重试。
- 前端：`pnpm typecheck` 与 `pnpm build` 通过；用本机 Edge 无头模式执行了登录、工作台、用户管理、新建任务、完整任务流程（创建 → SSE 实时进度 → 大纲确认 → 全文证据 → 综述加载 → 刷新后仍可阅读）、账号设置（修改资料、修改密码、旧 Token 失效、刷新后保持登录）和综述导出下载，无浏览器控制台报错。
- 验证脚本位于 `logs/`，已被 `.gitignore` 忽略；测试用户与产物在验证后清理。

## 说明

- conda 环境 `AI4Research` 是从本机已有的 `py12` 环境离线克隆的（含部分科学计算包）；网络恢复后可以重建干净环境。当前 Agent 使用 API 方式调用 Embedding / Rerank，未加载本地权重。
- 模型接入统一走 OpenAI-compatible 协议；Chat、Embedding、Rerank 可以分提供方配置。Chat 的流式解析与 usage 读取已用于大纲、写作节点。
- 检索到的论文摘要、PDF 全文与网页内容按不可信输入处理；引用必须回查来源，未知引用不写入参考文献。
- 本地 PDF 抽取依赖 `pypdf`；导出依赖 Pandoc 与 TeX Live（XeLaTeX）。换机器部署时需要安装这些工具或调整 `PANDOC_*` 配置。
- 当前为一个本地开发 / 单机部署的 MVP；上线前需要补充 HTTPS、独立密钥、反向代理、备份、监控以及上面列出的边界能力。
- Redis 队列与 SSE 支持多个后端实例；Agent 可通过 Postgres Checkpointer + Redis 运行快照启用多实例共享 Checkpoint，默认仍保留 SQLite / 文件模式。
- OCR 需要本机 Tesseract 与 Poppler（未启用沙箱时）；当前本机 conda 环境已安装 Tesseract 5.5.2，`.env` 已开启 OCR。启用解析沙箱后 OCR 使用镜像内的 Poppler/Tesseract，默认只含英文数据。SMTP 为可选配置，未配置时管理员仍可直接重置用户密码。
