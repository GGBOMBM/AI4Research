# AI4Research 整体架构设计

> 版本：v0.21（Claim 定向改写与 OpenAlex API Key 支持）  
> 日期：2026-12-19  
> 配套文件：[架构图 PNG](architecture.png)、[`.env.example`](../.env.example)、[项目 README](../README.md)。本地探测/生成脚本位于 `scripts/`，该目录已加入 `.gitignore`，不随仓库分发。

## 1. 目标与范围

AI4Research 的目标：用户输入关键词或研究问题，系统自动完成「多源检索 → 去重筛选 → 摘要 / 全文获取 → 结构化抽取 → 大纲确认 → 分节写作 → 引用核验 → 导出综述」的流程，并保留全过程可追溯。

本期明确的技术选型：

| 层 | 选型 |
|---|---|
| Web 业务服务 | Java + Spring Boot |
| Agent 服务 | Python 3.12 + FastAPI + LangGraph |
| 前端 | Vue 3 |
| 关系数据库 | MySQL 8.x |
| 缓存 / 队列 / 锁 | Redis 7.x |
| 向量检索 | Milvus（Standalone 起步） |
| 对象存储 | MinIO |
| 模型接入 | Chat：OpenAI-compatible 中转站；Embedding / Rerank：硅基流动 BGE API（`BAAI/bge-m3` 1024 维 + `BAAI/bge-reranker-v2-m3`，已实测） |

**非目标（本期不做）**：通用低代码 Agent 平台、以单独微服务承载每个 Agent、CNKI / 万方等商业中文库接入、复杂知识图谱、移动端、多人实时协作。

## 2. 架构原则与工程边界

### 2.1 架构原则

1. **业务与智能分离**：Spring Boot 管认证、项目、任务、配额、存储和对外 API；Agent 管检索、解析、推理和写作。Spring Boot 不写 prompt，Python 不直接改业务表。
2. **节点状态机化**：Agent 从一开始就是 LangGraph 状态图，节点输入输出结构化；不写一个巨型 prompt + while 循环。
3. **任务异步、可恢复**：检索和写作可能持续数分钟到数十分钟，任务状态、节点产物、事件全部持久化，节点失败可重试，进程重启可续跑。
4. **结构化产物**：论文、笔记、大纲、引用、核验报告都有明确 Schema；节点之间传对象，不传自然语言长文。
5. **检索内容不可信**：论文正文、网页、工具返回值都是不可信输入，只作为数据，不允许它们修改系统指令或调用高危工具。
6. **引用可验证**：每条引用必须能被回查（DOI / arXiv ID / 标题），每个结论尽量绑定证据片段；查不到就明确标注，不允许编造参考文献。
7. **为演进留接口**：单 Agent 状态图 → 节点 Agent 化 → Supervisor → 并行子 Agent。演进只改动 Agent 服务内部，业务 API、事件协议、状态与产物契约保持不变。
8. **单 Agent 优先**：只有在上下文隔离、并行读取、明确分工或评审闭环带来明显收益时，才引入多 Agent。

### 2.2 工程边界与契约

边界首先是职责、数据和契约的边界，其次才是进程 / 服务的拆分；边界不等于「每个 Agent 一个微服务」。接口细节见第 7 节，安全与可靠性见第 9 节。

| 边界 | 规则 | AI4Research 的落地 |
|---|---|---|
| 业务 / 智能 | 业务层负责身份、任务、配额、审批、导出；智能层负责检索、解析、写作、核验 | Spring Boot 不写 prompt；Python 不直接写业务主表 |
| 同步 / 异步 | 浏览器只连 Spring；研究任务异步 run + SSE；Agent 内部拓扑对外不可见 | 对外只暴露 run 状态、事件、产物引用；LangGraph State / Checkpoint 不进入公共 API |
| 数据归属 | MySQL 是业务与元数据真相源；Milvus 是可重建的派生索引；MinIO 存大对象；Redis 存缓存 / 执行态 / 队列 | Milvus 与 MySQL 不一致时按源数据重建；Agent 不写业务主表；Checkpoint 单独设置持久化策略 |
| 接口契约 | `run / resume / cancel / events`、任务状态机、错误码、事件 schema 固定；`task_id` 为幂等键 | 事件带 `seq`、`node`、`agent`、`schema_version`；支持 `Last-Event-ID` 续传；事件落 MySQL 供回放 |
| 模型网关 | Chat / Embedding / Rerank 按能力配置 provider；Key 只放服务端；每次调用可追踪 | 当前 Chat 用中转站，Embedding / Rerank 用硅基流动 BGE API；记录 provider、model、prompt 版本、tokens |
| 工具 / 数据源 | 每个来源一个 adapter，统一返回内部 `Paper` 结构；工具入参 JSON Schema 校验 | 来源、URL、抓取时间、限速、超时、缓存记录在 adapter 内；外部内容按不可信数据处理 |
| 失败 / 资源 | 节点超时、重试、总预算、并发上限、取消与降级语义要明确 | 单个检索源失败可部分降级；Embedding / Rerank 失败不静默降级；超出预算暂停或终止 |
| 安全 / 信任 | 只暴露 Spring；Agent 走内网 + 内部 Token；检索内容、网页、工具返回值不可信 | 防 prompt injection、工具白名单、PDF 解析沙箱、日志脱敏；开发 / 生产 Key 隔离 |
| 可观测 / 评测 | trace 贯穿 task / run / node / tool；事件可回放；评测离线运行 | 事件写入 `task_event`；Langfuse 可选；不让 LLM-as-judge 进入生产主链路 |
| 版本 / 演进 | 产物记录 graph、prompt、model、embedding、chunking、schema 版本 | 换 Embedding 模型必须重建 collection；单 ↔ 多 Agent 拓扑变化不改变公共契约 |
| 本地推理（如启用） | 模型推理与 Agent 解耦，通过模型网关 / HTTP API 接入 | 不把 torch 模型加载逻辑放进 Agent 进程，避免重依赖和 GPU 资源互相影响 |

多人协作时，上表每一类边界都应有明确 owner；跨边界契约变更需要双方评审与契约测试。

**当前必须先定的最小契约：**

1. Spring ↔ Agent 的 `run / resume / cancel / events` 接口与状态机。
2. `task_id` 幂等语义、事件 `seq` 与 `Last-Event-ID` 续传。
3. 数据写入权限：谁写 MySQL、Milvus、MinIO、Redis；Agent 不直接写业务表。
4. 节点失败 / 超时 / 预算 / 降级策略。
5. 产物版本字段：graph、prompt、model、embedding_model/dim、chunking、schema。

**两个容易踩的边界问题：**

- Redis 同时承担缓存、队列、Checkpoint 和实时事件：需要隔离 key 前缀和淘汰策略；Checkpoint 需要持久化；SSE 实时推送丢失后从 MySQL 的 `task_event` 回放，不依赖 Redis pub/sub。
- LangGraph State 不是业务数据：业务层只认自己的任务表和产物引用；从单 Agent 到多 Agent 时，Spring 和 Vue 都不需要跟着改。

**先不要做：** 每个 Agent 一个微服务、Kafka、K8s、完整事件溯源、通用 Agent 平台、复杂多租户计费、Neo4j / GraphRAG。先把边界和契约定好，再根据瓶颈增加组件。

### 2.3 用户、隔离与配额（v0.5 落地）

- **身份源**：Spring Boot 是唯一身份源；Vue 只持有 JWT，Agent 只接受后端内部 Token；浏览器不直接连接 Agent。
- **登录与会话**：BCrypt（强度 12）存储密码；JWT HS256，24 小时过期；`token_version` 支持停用账号、调整角色、修改密码后旧 Token 立即失效；登录失败按用户名在 Redis 中限流（15 分钟 5 次）。
- **角色与用户管理**：`USER` / `ADMIN`；管理员可搜索、分页、停用 / 启用、调整角色、重置密码与重置任意用户当天额度；管理员不能停用自己或修改自己的角色；初始管理员由启动配置创建。
- **数据隔离（逻辑租户隔离 + 可选容器隔离）**：
  - MySQL：`project`、`research_task`、`task_run`、`task_event`、`task_artifact`、`daily_quota` 都有用户归属；业务查询同时按当前用户过滤。
  - API：任务详情、SSE、综述与产物读取都校验 `task.user_id == current_user.id`，越权返回 404；管理员也不读取用户任务正文。
  - MinIO：对象键固定为 `users/{user_id}/tasks/{task_id}/...`。
  - Milvus：`paper_chunks` 使用 `user_id` 作为 partition key；检索与删除同时过滤 `user_id` 与 `task_id`。
- **每日配额**：`daily_quota(user_id, quota_date, used_count)`；每用户每天 `APP_QUOTA_DAILY_LIMIT`（默认 3）次任务创建，时区 `Asia/Shanghai`；任务创建时在事务内 `INSERT IGNORE`、`SELECT ... FOR UPDATE`、`used_count + 1` 原子扣减。幂等重试不重复扣配额；任务创建后失败当前不退回。超限返回 HTTP 429 `QUOTA_EXCEEDED`。管理员可通过 `POST /api/admin/users/{id}/reset-quota` 将目标用户当天 `used_count` 置 0；只处理当天行，历史日期和全局上限不变。
- **账号安全（v0.7）**：邮箱验证、找回密码与管理员直接重置密码已实现；详见 2.5。仍然不包含团队 / 项目级权限、注册验证码、2FA 等。

### 2.4 人工确认、持久化与导出（v0.6 落地）

- **大纲确认**：Agent 在 `retrieve_evidence` 后增加 `outline` 与 `confirm_outline` 节点；`confirm_outline` 使用 LangGraph `interrupt()` 暂停。Java 将任务状态置为 `AWAITING_CONFIRM`，SSE 下发可编辑大纲。
- **确认与取消**：`POST /api/tasks/{id}/confirm` 携带编辑后的 Markdown 大纲，Java 调用 Agent `/internal/runs/{run_id}/resume` 并用 `Command(resume=...)` 恢复图；`POST /api/tasks/{id}/cancel` 先在 Java 事务内落 `CANCELLED` 并广播，再尽力调用 Agent `/cancel`。
- **Agent 侧持久化**：每个 run 使用独立 LangGraph `AsyncSqliteSaver` 文件 `agent/.data/checkpoints/{run_id}.sqlite3`；运行元数据 / 事件快照保存在 `agent/.data/runs/{run_id}.json`。Agent 重启后可加载暂停 run 并继续；确认与取消接口均支持重启后的恢复。
- **SSE 语义**：Agent 在 `AWAITING_CONFIRM` 时关闭其内部事件流；Java 对浏览器的 SSE 保持打开，确认后由新的 Agent 事件流继续推送。`run.cancelled` 为新的终态事件。
- **全文证据**：`fetch_fulltext` 在 `dedupe_rank` 后尝试抓取开放获取 PDF（默认 2 篇、30 页、8 万字、20MB），`pypdf` 抽取文本，按问题 / 关键词选择片段；失败时回退摘要并生成 warning。结果记录 `evidence_level` 与 `fulltext_chars`。
- **导出**：Java 在下载时按需用 Pandoc（DOCX）或 Pandoc + XeLaTeX（PDF）从 `review.md` 生成文件；`PANDOC_PATH` / `PANDOC_PDF_ENGINE` / `PANDOC_CJK_FONT` 可配置。导出依赖外部二进制，需在部署环境安装。
- **Chat 流式**：大纲与正式写作调用使用 OpenAI-compatible streaming；流式响应仍累积为完整 Markdown 后进入引用核验，避免长输出被中转站网关 524 超时。
- **模型用量（v0.6 记录、v0.7 扩展）**：v0.7 起 `model_usage` 表与页面记录 Chat、Embedding、Rerank 用量；每任务 token 预算由 `AGENT_TOKEN_BUDGET` 控制。

### 2.5 多实例调度、恢复与账号安全（v0.7 落地）

- **任务队列**：Java 创建任务后把 `task_id` 写入 Redis Stream `ai4r:queue:research`；所有后端实例以 `ai4r-workers` 消费组成员读取并交给本地 `AgentOrchestrator`；Redis 不可用时回退本地启动。业务状态仍在 MySQL。
- **SSE 多实例**：`TaskEventBroker` 本机 fan-out 后发布到 `ai4r:task-events`，其他实例的 `RedisTaskEventBridge` 投递给本机 SSE 连接；事件带 `seq`，MySQL `task_event` 负责断线回放。事件发布失败不影响 MySQL 持久化。
- **中断恢复**：`RunState` 每次 emit 都原子写入 `agent/.data/runs/{run_id}.json`；`RunManager` 在 Agent 启动时自动恢复 RUNNING / PENDING run（有 Checkpoint 则 `ainvoke(None)`，否则重建初始状态）。Java 流断线按 `AGENT_STREAM_MAX_RECONNECTS` 重连；`TaskRecoveryService` 以 Redis leader 锁周期扫描长时间无进展的非终态任务并重新挂接。节点级异常按 `AGENT_AUTO_RETRIES` 在预算允许时从 Checkpoint 重试；预算错误不重试。
- **用量与预算**：Agent 的 `result.json.model_usage` 记录 Chat、Embedding、Rerank 节点用量；Java 在 `result_json` 产物事件到达时写入 `model_usage`，读取 `GET /api/tasks/{id}/usage` 时可按需从旧结果回填。`AGENT_TOKEN_BUDGET` 默认 200000，0 为不限制；Chat 调用前检查，writer 超限在结果中标记 warning。
- **账号安全**：`app_user.email_verified` 与 `account_token`（存 SHA-256 哈希、目标邮箱、过期时间、used_at）支持注册验证、改邮箱验证、找回密码；管理端支持直接设置新密码。默认验证不强制；`APP_EMAIL_VERIFICATION_REQUIRED=true` 时普通用户未验证不能登录，注册不返回 Token。已有账号迁移时保留已验证状态。
- **全文增强**：`pypdf` 文本按章节标题标注为 `fulltext:methods` 等；`AGENT_OCR_ENABLED=true` 且安装 Tesseract / Poppler 时可对扫描件走 OCR，回退失败仍使用摘要。OCR 默认为可选。
- **导出缓存 / 模板**：DOCX / PDF 按 Markdown 与模板配置哈希缓存在 MinIO；对外返回 `X-Export-Cache`。模板路径由 `PANDOC_DOCX_REFERENCE_DOC`、`PANDOC_PDF_HEADER_INCLUDE`、`PANDOC_PDF_TEMPLATE` 配置，修改模板内容后需递增 `EXPORT_CACHE_VERSION`。

### 2.6 失败任务手动重试与 GROBID 结构化解析（v0.8 落地）

- **手动重试**：`POST /api/tasks/{id}/retry` 仅接受 `FAILED` 任务；Java 同步调用 Agent `/internal/runs/{run_id}/retry`，成功后把任务置为 `RETRYING` 并重新挂接事件流。Agent 根据运行状态处理：`FAILED` 且有 Checkpoint 时以 `ainvoke(None)` 续跑；`RUNNING` 但已无本地执行任务时从 Checkpoint 重新挂接；`RUNNING` 且仍有执行任务时只追加重试标记，不重复启动。`FAILED` 必须有 Checkpoint，`RUNNING` 且已无执行任务时也必须有 Checkpoint；其他状态返回 409。重试不重复扣每日配额。
- **重试审计与 SSE**：Agent 追加 `run.retried` 事件，`data.task_status=RETRYING`，事件序号延续同一 run；Java `TaskEventService` 可在任务为 `FAILED` 时接收该事件并清除错误、finished_at，将 TaskRun 重新置为 `RUNNING`。`TaskSseService` 查询最新 `run.retried`，重放时过滤该事件之前的旧终态事件；`RETRYING` 且尚无重试标记时也过滤历史终态，避免新连接被旧失败事件立即关闭。
- **前端**：失败详情页显示“从失败处重试”，确认后调用重试 API，再重新初始化任务并消费 SSE；旧失败事件不会重新出现在新连接中。任务状态新增 `RETRYING`。
- **GROBID 结构化解析**：`AGENT_GROBID_URL` 配置后，`PdfTextService` 在 pypdf / OCR 之前把 PDF 发送到 GROBID `/api/processFulltextDocument`，解析 TEI 的 abstract、body div（head + p，含 figure/table caption）并渲染为带章节标题的纯文本，再交给既有章节切分；GROBID 不可用、返回过短或格式异常时回退 pypdf（及可选 OCR）。本地通过 `docker-compose.yml` 的 `grobid` 服务（`grobid/grobid:0.9.1-crf`）在 8070 提供，默认不启用。GROBID 解析运行在独立容器中；pypdf / OCR 可选择 per-task 或 per-user 解析容器（见 2.8）。

### 2.7 共享 Checkpoint 与多实例 Agent（v0.9 落地）

- **共享存储**：默认仍是 `AsyncSqliteSaver` + 文件运行快照。设置 `AGENT_CHECKPOINT_BACKEND=postgres` 后改用 `AsyncPostgresSaver`；设置 `AGENT_RUN_STORE_BACKEND=redis` 后运行快照写入 `ai4r:agent:run:{run_id}` 并登记到 `ai4r:agent:runs`。任一实例都能读取运行状态、事件与 Checkpoint。
- **执行权**：每个执行中的 run 通过 Postgres session advisory lock（`pg_try_advisory_lock`，key 由 run_id 哈希）持有租约，连接在 run 完成、失败、取消或暂停确认时释放；进程崩溃时连接关闭自动释放。Agent 只恢复取得租约的 RUNNING / PENDING run。
- **恢复扫描**：Postgres 模式下默认每 15 秒（`AGENT_RECOVERY_SCAN_SECONDS`）扫描共享 run 列表并刷新状态；存活实例观察到 RUNNING 但租约不可得时跳过，持有者退出后由下一个扫描周期接管。启动时仍先执行一次扫描。
- **跨实例事件读取**：`get_run` 与 `event_stream` 在 Redis 模式下刷新运行快照，因此连接到非执行实例的事件流也能读取其他实例写入的新事件。事件流从 Last-Event-ID 续传，仍由 MySQL/JVM 侧负责对外回放。
- **Windows 启动**：psycopg 异步连接不支持 Uvicorn 在 Windows 上强制使用的 ProactorEventLoop；[agent/run_agent.py](../agent/run_agent.py) 使用 SelectorEventLoop 运行 Uvicorn，专门用于 Postgres 共享模式。普通 SQLite 模式仍可用 uvicorn。
- **Java 多实例路由**：`AgentClient` 支持 `AGENT_BASE_URLS` 逗号分隔列表（为空回退 `AGENT_BASE_URL`），按轮询选择实例；启动、恢复、重试、取消以及事件流连接失败时会依次尝试其他实例并记录日志。Agent 对非 owner 的活跃 run cancel/retry 返回 409，Java 继续尝试直到找到持有租约的实例；事件流可连接任意实例，由 Redis 运行快照刷新获得新事件。
- **已验证范围**：两个使用独立本地数据目录的 Agent 实例共享 Postgres/Redis，A 在 WRITING 阶段被杀后，B 等待租约释放并从同一 `thread_id` 续跑至 COMPLETED。Java 测试后端配置两个 Agent 地址后，验证了启动落 A、事件流落 B、B 故障时 Java 切回 A、A 故障后 Java 切回 B 并由 B 恢复直到 COMPLETED。当前限制：长期 per-user 解析容器池已提供可选实现（见 2.8），但容器启动开销与运行时安全仍需持续治理；所有 Agent 实例都不可用时仍无法保证立即停止底层执行。

### 2.8 可选的 PDF 解析沙箱与 per-user 容器池（v0.11）

- **构建**：`agent/parser` 提供 `python:3.12-alpine` + 本地 pypdf wheel + Poppler + Tesseract 英文数据的镜像 `ai4research-pdf-parser:local`；镜像运行时以 UID 65534 读取 stdin PDF 并输出文本。
- **per-task 调用**：`AGENT_PARSER_SANDBOX_ENABLED=true` 且 GROBID 未命中时，`PdfTextService.fetch_text(user_id, task_id)` 用 `docker run --rm -i` 启动一次性容器，参数包括 `--network none`、`--read-only`、`--cap-drop ALL`、`no-new-privileges`、临时 `/tmp`、内存/PID 限额和 `ai4r.user_id` / `ai4r.task_id` 标签。容器只看到当前一个 PDF，不挂载宿主机目录。
- **per-user 容器池**：`AGENT_PARSER_POOL_ENABLED=true` 时，`ParserSandboxPool` 在用户首次解析时启动一个带 `ai4r.parser_pool=per_user` 标签的长期容器，使用 `PARSER_PROTOCOL=frames` 的二进制长度前缀协议通过 stdin/stdout 复用；同一用户请求串行，不同用户容器隔离。空闲超过 `AGENT_PARSER_POOL_IDLE_SECONDS` 或 Agent 退出时回收，容器池失败会回退 per-task 容器。多实例同机部署建议设置不同 `AGENT_INSTANCE_ID`。
- **OCR**：`AGENT_OCR_ENABLED=true` 时 Agent 把 OCR 语言、最大页数、DPI、最小字符数与超时传入容器；pypdf 文本过短时在容器内用 `pdftoppm` + `tesseract` 回退，进程内 OCR 不再使用。镜像默认只安装英文 Tesseract 数据，其他语言需要改 Dockerfile。
- **回退与边界**：启用后如果容器不可用会抛出 `PdfTextError`，由 `fetch_fulltext` 回退摘要，不会静默回到进程内 pypdf/OCR。GROBID 仍是共享服务。Windows Docker Desktop 上容器启动可能有明显波动，默认关闭。
- **验证**：镜像构建成功（184 MB），3 页样例 PDF 在无网络/只读容器中解析出 8,930 字符；图像型扫描 PDF 在容器内经 Tesseract 提取 642 字符，完整 `PdfTextService.fetch_text` 路径返回 642 字符。per-user 容器池首次解析 2.19s、复用后 0.13s，OCR 复用 1.73s；测试结束容器回收。单元测试检查命令包含网络隔离、只读、cap drop、标签、限额、OCR 与帧协议参数，并验证失败容器会抛错。

### 2.9 MinerU 评估（v0.11）

- 当前环境未安装 `mineru` / `magic-pdf`，也没有 MinerU 镜像或 GPU；未获取模型权重，因此不能在本轮给出经过验证的 MinerU 解析结果。
- 结论：不把 MinerU 作为默认本地依赖，也不接入未经联调的路径；当前可运行的深层解析方案仍是独立 GROBID 服务，pypdf + OCR 保持通用回退。
- 后续接入建议：作为独立可选服务，与 GROBID 同级回退，通过独立配置（如 `AGENT_MINERU_URL`）切换；模型、许可证、GPU/内存资源与镜像体积需单独评估，不应进入 Agent 进程。

### 2.10 已取消任务重新运行（v0.14）

- 只有 `CANCELLED` 任务支持重新运行；完成后任务、失败任务和其他状态不通过该接口处理。
- Java `POST /api/tasks/{id}/rerun` 读取原任务归属与状态，复制 `question`、`keywords_json`、`options_json`（含 `reference_count`），调用创建任务流程生成新的 task_id/run_id；不恢复原 run，也不复用原事件流或 Checkpoint。
- 重新运行会消耗 1 次每日额度；原取消任务及其事件、Checkpoint、产物保留。接口接受可选 `Idempotency-Key`，重复提交返回同一个新任务；非取消状态返回 400 `TASK_NOT_CANCELLED`。
- 前端任务详情的取消面板提供“重新运行”按钮，确认后跳转到新任务详情；任务列表和原取消页面都不会把旧任务改写为运行中。
- E2E 验证：原任务在 `AWAITING_CONFIRM` 取消后重新运行，返回 201 和新 task_id，复制 `reference_count=4`，额度剩余从 2 变为 1；使用同一幂等键重复调用返回同一新任务；测试用户与产物已清理。

### 2.11 RAG 召回与文本质量优化（v0.15）

- **多查询 + 混合证据召回**：`retrieve_evidence` 把问题、关键词与前几条扩展检索式分别 Embedding，Milvus 结果与 BM25 词法结果用 RRF 融合；随后对 chunk 做 BGE rerank，并用 MMR 按论文/片段多样性选出最终证据。候选数、rerank 上限、top_k 与 MMR lambda 分别由 `AGENT_EVIDENCE_*` 配置。
- **独立 Reviewer/Verifier 模型**：新增 `REVIEWER_LLM_BASE_URL` / `REVIEWER_LLM_API_KEY` / `REVIEWER_LLM_MODEL`；未配置时回退主 Chat 模型。Reviewer 用于大纲自动审稿、成稿 critic 和 claim-level 引用支撑核验，不参与常规检索与初稿写作。Reviewer 使用 reasoning 模型时需配置足够的 `REVIEWER_LLM_MAX_TOKENS`，否则可能只产生 `reasoning_content` 而没有最终 JSON。
- **按章节写作与 critic**：大纲确认后解析二级章节，每节按小节标题/要点做词法选择，取少量相关来源和证据独立写作；默认最多 8 节、2 路并发。写作完成后由 Reviewer 检查结构/重复/引用/过度推断，高或中等级问题交给 Writer 修订一次；失败保留原稿并写入 warning。
- **只输出实际引用的参考文献**：验证节点先过滤无效引用编号，再按正文引用编号重新编号，并只把被引用文献写入 `citation_report`、最终 `papers` 和参考文献列表；未引用文献不再进入最终产物。
- **Claim-level 引用支撑**：`verify_citations` 抽取带引用的句子，为每条 claim 拼接引用论文摘要与召回证据，调用 Reviewer 判断是否支持，结果写入 `claim_report`；不支持的 claim 产生 warning，不静默删除正文。
- **质量指标与离线基准**：`result.json` 新增 `quality_metrics`（查询/候选/入选/全文/证据/参考文献/claim/critic/大纲/warning 指标）；`agent/evaluation/` 提供检索基准、结果聚合脚本与说明。
- **无人工大纲模式**：`AGENT_AUTO_CONFIRM_OUTLINE=true` 时由 Reviewer 自动审稿，不通过则 Writer 修订一次；默认关闭，保留前端人工确认。当前任务是否自动确认仍由 Agent 环境配置决定。
- **验证**：Agent 单测 43 项、Java 单测 19 项通过。检索基准 4 个 RAG/IR 问题使用 planner-style 6 查询版本时期望标题平均召回 1.00（旧 2 查询版本为 0.875）；该指标作为后续改动基线，详见 `agent/evaluation/README.md`。

### 2.12 A/B 驱动的第二轮优化（v0.16）

- **实验反馈**：首轮 A/B 显示引用精度和篇幅改善，但 claim 支撑率、检索相关性和 Critic 分数没有稳定提升，token 成本明显上升。
- **claim 上下文修正**：为多引用 claim 先保证每个被引用论文至少有一个来源，再用 BM25 补充与 claim 最相关的证据片段；增加 `claim_support_rate` 质量指标。过度压缩 claim 上下文的尝试会降低支撑率，最终保留较完整的摘要与证据上下文。
- **全文候选重试**：新增 `AGENT_FULLTEXT_CANDIDATE_PAPERS`（默认 4）；某个 PDF 失败后继续尝试后续候选，直到达到 `AGENT_MAX_FULLTEXT_PAPERS`。第二轮 A/B 的平均全文覆盖从 1 篇提高到 2 篇。
- **更严格的章节约束**：要求带引用断言的结论能在来源摘要或 evidence 片段中直接找到依据，限制跨文献拼接推断。
- **Reviewer 兼容**：`deepseek-v4.1-flash` 是 reasoning 模型；`REVIEWER_LLM_MAX_TOKENS` 本地设为 32000，避免 critic/claim 调用只返回 `reasoning_content` 而最终 JSON 为空。
- **最终轮 A/B**：n=2，Baseline 与 Optimized 各 2 个任务；参考文献精度 91.7% → 100%，claim 支持率 68.3% → 83.3%，全文覆盖 1 → 2，报告词数下降 51.7%；Critic 分数 0.79 → 0.77，token +217%、耗时 +121%。详见 [A/B 报告](ab-experiment-2026-12-19.md)。结果仍为小样本方向性结论。

### 2.13 Token 成本优化实验（v0.17）

- **Fast Reviewer 两级模型**：新增 `FAST_REVIEWER_LLM_*` 与 `AGENT_FAST_REVIEWER_ENABLED`，支持非 reasoning 快速审稿并在低置信时升级 reasoning Reviewer。A/B 发现当前中转站对 `gpt-6.2-astra` 等模型注入不稳定隐藏 prompt（简单探针 prompt_tokens 在 18–5k 间波动），Fast tier 实际更贵，因此默认关闭，代码与配置保留。
- **Claim 预筛**：单引用、无数字/比较/因果/绝对化词且与来源关键词重合度达阈值的 claim 直接规则支持，其余 claim 仍交给 Reviewer。`AGENT_CLAIM_PREFILTER_*` 控制阈值；reported `claim_report` 增加 `verified_by`（rule/fast/reasoning）与 `escalated` 字段。
- **Critic 修订级别**：曾测试仅 high 问题触发修订，A/B 样本中质量下降，已恢复 high/medium 修订。
- **最终 A/B**（n=2）：claim 核验 token 34,184/34,714 → 21,070/20,684（约 -39%）；但总 token 95,730 vs 上一轮 96,307，基本持平，主写作与上游 prompt 计数波动抵消了收益；Claim 支持率 67.95% vs Baseline 68.33%，Critic 0.75 vs 0.79，报告词数 1,197.5 vs 5,375。报告生成代码与上一轮相同，质量差异主要来自模型大纲/篇幅波动，样本不足以判定稳定影响。
- 详细过程与量化数据见 [Token 优化报告](ab-token-optimization-2026-12-20.md)。

### 2.14 RAG 查询规划、引用图与章节级检索（v0.18）

- **查询规划**：`AGENT_MAX_QUERIES` 默认从 3 提高到 6；Query expansion prompt 要求覆盖概念、方法、评测、局限和应用等不同检索意图，并补充常见缩写/同义词。SearchService 去掉了固定 3 条查询的硬上限，arXiv 查询可由关键词和生成查询组合为最多 4 条。
- **引用图扩展**：初始检索后按引用量选择最多 2 篇种子论文，调用 Semantic Scholar Graph API 获取各最多 5 条 references 和 citations，规范化后合并去重。`SEMANTIC_SCHOLAR_API_KEY` 可选；部分请求失败仅记 warning。论文归一化新增 `citation_count` 字段。
- **章节级检索**：新增 `retrieve_section_evidence` 节点，位于 `confirm_outline` 与 `write` 之间；解析大纲二级章节，对每个章节标题和要点分别做 Embedding + Milvus 检索，并与 BM25 结果 RRF 融合，至多返回 `AGENT_SECTION_EVIDENCE` 条章节证据；可再经过 `AGENT_SECTION_RETRIEVAL_RERANK` 的 BGE Rerank。章节写作优先使用章节证据，若不足则回退全局证据。
- **全文与证据召回增强**：全局证据召回使用 `AGENT_EVIDENCE_QUERY_LIMIT=7`（原问题 + 最多 6 条扩展查询）；全文默认最多 3 篇、尝试 6 个候选 PDF、每篇保留 5 个全文片段。
- **验证**：4 个 RAG/IR 问题的 6 查询 planner-style 检索基准期望标题召回为 1.00（旧 2 查询版本 0.875）。第一次 smoke 任务：6 条扩展查询、30 篇候选、2 篇全文、6 条全局证据、5 个章节证据；第二次调优 smoke：6 条查询、30 篇候选、3 篇全文、7 条全局证据、6 个章节证据。Semantic Scholar 引用图扩展在两次任务中均部分失败但有结果返回；后续配置 API Key 后以 arXiv `2005.11401` 验证 references/citations 扩展成功返回 10 篇且无 warning。章节级 Rerank 约为 22k token，成本较高，可配置关闭。
- **A/B 结果（n=10）**：Baseline `12aea4e` vs Optimized `f258606` 的外部评估 Claim 支持率 75.49% → 70.15%，Critic 0.774 → 0.750，证据 Rerank 0.9294 → 0.8919，全文覆盖 1.4 → 0.6，总 token +15.9%；候选数和章节证据显著增加，但未转化为端到端质量收益。第二轮关闭章节 Rerank、加入 PDF reserve 后 Claim 支持率进一步降到 65.64%，全文覆盖 0.2；10/10 任务出现 OpenAlex 检索部分失败，7/10 没有可用 OA PDF。第三轮修复搜索源限流后，OpenAlex 失败降到 0/10，全文覆盖回到 2.5，证据 Rerank 0.9786、Critic 0.790，但 Claim 支持率仍为 66.00%；10 个优化任务平均耗时 510.6s，3/10 任务 critic 修订不可用。当前 RAG 配置仍未通过端到端质量验收，下一步应聚焦写作约束、Claim 修订和 critic 稳定性。详见 [RAG A/B 报告](ab-rag-2026-12-20.md)。

### 2.15 搜索源限流与 RAG 稳定性（v0.19）

- **A/B 根因**：第二轮 10 题 A/B 中，10/10 个 Optimized 任务出现 OpenAlex 部分失败，7/10 没有可用 OA PDF；6 条查询叠加并发任务触发 OpenAlex 429，PDF reserve 无法从没有 PDF 的候选池中选出全文。
- **按来源查询预算**：新增 `AGENT_OPENALEX_QUERY_LIMIT=3`、`AGENT_CROSSREF_QUERY_LIMIT=6`、`AGENT_ARXIV_QUERY_LIMIT=4`；Query Planner 仍生成最多 6 条查询，但 OpenAlex 只消费前 3 条。
- **按来源限速**：新增 `AGENT_OPENALEX_MIN_INTERVAL_SECONDS=0.6`、`AGENT_CROSSREF_MIN_INTERVAL_SECONDS=0.4`、`AGENT_ARXIV_MIN_INTERVAL_SECONDS=0.5`、`AGENT_SEMANTIC_SCHOLAR_MIN_INTERVAL_SECONDS=1.0`；每个 Agent 进程共享来源级请求间隔，降低突发请求。
- **重试**：请求最多 5 次，429/5xx 使用指数退避并尊重 `Retry-After`，仍失败才回退。
- **快速验证**：两个并发搜索任务、每个 6 条查询、target=6：每个返回 37 篇候选、23 篇带 PDF，均无 OpenAlex 失败；Semantic Scholar 仍有部分失败 warning；总耗时约 26.7s。
- **行业实践**：LlamaIndex 的 query transformations/hybrid/rerank、RAGFlow 的深度解析与混合检索、GraphRAG 的社区摘要、Self-RAG/CRAG 的自适应与纠错检索、RAPTOR 的层次摘要。当前 AI4Research 已具备查询扩展、BM25+向量混合、重排、MMR、章节检索和引用图；下一步优先做检索质量评估与自适应补检索，而不是继续增加固定检索步骤。详见 `rag-industry-practices-2026-12-21.md`。
- **端到端复测**：复用 Baseline 10 题、仅重跑 Optimized 10 题，OpenAlex 失败从 10/10 降到 0/10，全文覆盖 0.2→2.5，Evidence Rerank 0.7928→0.9786，Critic 0.770→0.790；Claim 支持率 66.00%，仍低于 Baseline 75.49%，且 3/10 任务 critic 修订不可用。详见 `rag-rate-limit-2026-12-21.md`。
- **Claim 定向改写（v0.21）**：新增 `AGENT_CLAIM_REPAIR_MAX_DELETIONS=2`；未支持 Claim 优先由 Writer 定向改写，删除仅作为兜底；改写后重新清理引用、重编号、重建参考文献和 Claim 复验。3 题 smoke 的 Claim 支持率为 93.3%/100%/100%，但 OpenAlex 无 Key 导致全文 0，暂无法做完整 A/B。
- **OpenAlex API Key**：2026 年 OpenAlex 提供免费 API Key；无 Key 时每日额度按网络共享，研究机器容易 429。已新增 `OPENALEX_API_KEY` 并随请求发送；用户配置后已重启 Agent。`/rate-limit` 返回 `$1/天`、30 requests/s；两个并发搜索各 37 篇候选/24 篇带 PDF，无 warning。
- **Key 恢复后 smoke（v0.21）**：3 题全文覆盖均恢复为 3，Claim 支持率 93.3%/92.3%/96.7%，Claim 改写 4/7/8、删除 0/1/0，报告 1,359–1,453 词。
- **第七轮完整 10 题外部评估**：全文覆盖 2.7，Evidence Rerank 0.9829，外部 Claim 88.00%，任务内 Claim 91.75%，参考文献精度 100%；Critic 0.740（Baseline 0.774），总 token 124.9k（Baseline 84.0k）。Claim 指标首次明确提升，下一步优化 Claim 改写成本和 Critic medium issues。
- **后续稳定性调优**：Semantic Scholar seed 从 2 降到 1、最小间隔 1.5 秒；LLM Chat HTTP 重试默认提高到 4（共 5 次尝试）。搜索层复测中无 OpenAlex/Semantic Scholar warning，每个并发任务返回 37 篇候选、23 篇带 PDF，两个并发搜索耗时约 47.8 秒。
- **报告长度与 critic 保护（v4）**：章节 prompt 限制 120–200 英文词、最多 2 段；章节写作 max_tokens 800；critic 修订 max_tokens 2600 且长度异常增长时拒绝修订。10 题 A/B：报告词数 3,450→1,202，全文 2.3，Evidence Rerank 0.9717，外部 Claim 74.67%，任务内 Claim 82.00%，Critic 0.732（issues 11.2）；但 10/10 个 critic 修订都因长度增长被拒绝，Critic 实际未生效。下一步应调整修订 prompt 使其保持篇幅，再实现未支持 Claim 的定向修正/删除节点。

## 3. 总体架构

![AI4Research 整体架构](architecture.png)

```mermaid
flowchart TB
    subgraph CL["用户层"]
        V["Vue 3 SPA<br/>任务 / 阅读 / SSE 进度"]
    end

    subgraph JV["业务层 · Spring Boot"]
        J["认证 / 项目 / 任务 / 配额<br/>状态机 / SSE 网关 / 导出"]
    end

    subgraph AG["智能层 · Python Agent（FastAPI + LangGraph）"]
        G["StateGraph<br/>Planner → Searcher → Reader → Writer → Verifier"]
        T["Tools<br/>search / fetch / extract / verify"]
        C[("Checkpoint<br/>Redis 或 Postgres")]
    end

    D[("MySQL 8.x")]
    R[("Redis 7.x")]
    M[("Milvus 2.5+")]
    O[("MinIO")]

    subgraph EXT["外部数据与模型"]
        SRC["Semantic Scholar · OpenAlex · arXiv<br/>Crossref · Unpaywall · Serper"]
        GW["模型网关<br/>Chat · Embedding · Rerank<br/>（可按能力分开接入）"]
    end

    V -->|HTTPS REST / SSE| J
    J -->|内部 Token · run / resume / cancel| G
    G -->|节点事件 / artifacts| J
    G <--> C
    G --> T
    T --> SRC
    G --> M
    G --> GW
    J --> D
    J --> R
    J --> O
    G --> R
    G --> O
    J -.-> LF["Langfuse（可选）"]
```

## 4. 组件职责

### 4.1 Vue 3 SPA

- 创建研究任务、选择检索范围、填写关键词 / 研究问题，并可输入当前任务的参考文献数量（2–200 的整数，未填则使用系统默认）；已取消任务可从详情页按原配置重新运行。
- 展示检索到的文献列表、筛选状态、大纲确认界面。
- 展示综述正文（Markdown + KaTeX）、点击引用定位到论文与证据片段。
- PDF 预览、导出（Markdown / DOCX / PDF）。
- 订阅 SSE，展示节点级进度与流式输出。
- 不存放任何模型 API Key；不直接连接 Agent 服务。

### 4.2 Spring Boot 业务服务

- 认证与鉴权（JWT）、用户与配额、审计日志。
- 项目 / 任务 / 步骤 / 产物元数据管理。
- 任务状态机与调度：创建 run、下发 Agent、处理 resume / cancel、超时重试。
- SSE 网关：订阅 Agent 事件，转发给浏览器，并持久化关键事件。
- 引用库、导出任务、文件下载授权（MinIO 预签名 URL）。
- 对 Agent 仅暴露内部 API（REST + 内部 Token）；不包含检索、解析、写作逻辑。

### 4.3 Python Agent 服务

- 使用 LangGraph 编排节点、checkpoint、人工中断与恢复。
- 封装工具：论文检索、全文抓取、文本解析、结构化抽取、引用校验、网页抓取。
- 维护 `ResearchState` 与产物（笔记、大纲、章节、核验报告）。
- 向 Spring Boot 提供 run 接口与 SSE 事件流。
- 模型调用统一走模型网关层，按节点配置模型、参数、预算。

### 4.4 数据与检索

| 组件 | 职责 | 关键约束 |
|---|---|---|
| MySQL | 用户、项目、任务、步骤、产物元数据、引用、用量 | 作为业务真相源；大文本、向量、PDF 不放这里 |
| Redis | 缓存、限流、分布式锁、队列、SSE 缓存、LangGraph Checkpoint | 数据可丢失部分需要 TTL / 可重建策略 |
| Milvus | 论文分块向量、稀疏 / BM25 混合检索 | `embedding` 维度在集合创建时固定，换模型需重建 |
| MinIO | PDF、解析后的 Markdown、导出文件 | 通过 object key 与 MySQL 记录关联；下载走预签名 URL |
| Neo4j（可选） | 引用网络、作者 / 概念关系、研究脉络 | 后补；首期不阻塞主流程 |
| Langfuse（可选） | trace、token、成本、延迟观测 | 后补；不要把含敏感内容的数据发送到第三方 |

### 4.5 模型接入

- 模型网关按 OpenAI-compatible 协议调用；`base_url`、`api_key`、模型名均通过配置指定。
- 2026-12-17 实测：Chat 中转站只提供 Chat 模型，Chat 与 Function / tool calling 通过；Embedding / Rerank 已接入硅基流动 BGE API 并探测通过（`BAAI/bge-m3` 输出 1024 维，`BAAI/bge-reranker-v2-m3`）。当前 Chat 走 `LLM_*`，Embedding / Rerank 走独立的 `EMBEDDING_*`、`RERANK_*`。
- 通过探测脚本确认：Chat / tools、Embedding、Rerank 是否可用；Embedding 维度是多少。`--list-models` 可列出中转站暴露的模型 ID。
- 按节点路由模型：规划 / 审稿用强推理模型，相关性打分用便宜的小模型，写作使用成本和效果均衡的模型。
- 预留官方 API 作为回退，避免中转站的可用性或合规风险影响生产。

### 4.6 外部数据源与文本解析

- 元数据与检索：Semantic Scholar、OpenAlex、arXiv、Crossref、PubMed / Europe PMC、Unpaywall。
- 网页 / Google Scholar 类检索：SerpAPI / Serper 等付费接口，按合规要求使用。
- 解析：优先在 `AGENT_GROBID_URL` 配置后走 GROBID 的 TEI 结构化结果（abstract、章节 head / p、图表标题）；否则用 `pypdf` 抽取文本并按章节标题标注片段。启用 `AGENT_PARSER_SANDBOX_ENABLED` 时 pypdf 与可选 OCR 路径改为一次性容器（按用户/任务打标），容器内含 Poppler/Tesseract；未启用时扫描件仍走本机 Poppler + Tesseract。GROBID 与解析容器均为独立容器；更深的公式 / 表格结构化、MinerU 仍属后续能力。
- 所有外部请求统一封装：超时、重试、限速、缓存、来源记录、合规 UA。

## 5. Agent 编排设计

### 5.1 节点划分（v0.6 当前实现）

| 节点 | 职责 | 输入 | 输出 | 模型建议 |
|---|---|---|---|---|
| `query_expand` | 研究问题 → 中英文检索短语、同义词 | `question` | `queries[]` | Chat |
| `search` | OpenAlex / arXiv / Crossref 多源检索、来源记录 | `queries[]` | `papers[]` | 工具为主，无 LLM |
| `dedupe_rank` | 去重、相关性排序与初筛；按任务的 `options.reference_count` 或全局 `AGENT_MAX_PAPERS` 截断 | `papers[]` | `ranked_papers[]` | BGE Rerank |
| `fetch_fulltext` | 抓取开放获取 PDF、GROBID 结构化解析 / pypdf（或一次性容器沙箱含 OCR）/ 章节标注；失败退回摘要并标记证据等级 | 论文引用 | `fulltexts{}`、证据等级 | GROBID（可选）/ parser 沙箱（可选，含 Poppler/Tesseract）/ pypdf / Tesseract（可选），无 LLM |
| `extract_notes` | 从摘要 / 全文切分证据片段，保留 `fulltext:methods` 等章节标签，按问题关键词选片段 | 论文文本 | `notes[]` | 规则为主；LLM 结构化抽取为后续 |
| `retrieve_evidence` | 对候选片段做 BGE Embedding、写入 Milvus 并召回 | 笔记、问题 | `evidence[]` | Embedding + 向量检索 |
| `outline` | 基于论文与证据生成可编辑 Markdown 大纲 | 证据、论文 | `outline` | Chat（流式） |
| `confirm_outline` | 调用 `interrupt()` 暂停，等待人工确认 / 修改 | 大纲 | 确认后的大纲 | 无 LLM |
| `write` | 按确认大纲撰写综述，带引用编号 | 大纲、证据、论文 | `report_body` | Chat（流式） |
| `verify_citations` | 引用编号清理、来源可回查检查、生成参考文献 | 初稿、论文 | `citation_report[]` | 规则为主；claim 级 LLM 核验后续 |
| `finalize` | 保存 `review.md` / `result.json`，发出产物事件 | 初稿、核验报告 | `artifacts` | 规则 / 非 LLM |

人工节点（Human-in-the-loop）：v0.6 实现大纲确认、取消；文献增删与写作前其他确认节点仍在规划中。通过 LangGraph `interrupt()` + Spring Boot `/api/tasks/{id}/confirm` 实现。暂停 run 的 Checkpoint 在 Agent 进程重启后仍可恢复。

### 5.2 状态与产物契约

```python
class ResearchState(TypedDict, total=False):
    task_id: str
    question: str
    queries: list[dict]
    papers: list[dict]            # 按 DOI / arXiv ID / 标题+年份去重
    ranked_papers: list[dict]
    fulltexts: dict[str, str]     # paper_id -> 已解析 PDF 文本
    notes: list[dict]             # 证据片段
    evidence: list[dict]          # 向量召回 / 本地回退片段
    outline: str                  # 可编辑 Markdown 大纲
    report_body: str
    report_markdown: str
    citation_report: list[dict]
    artifacts: dict[str, str]     # kind -> MinIO object_key
    status: str
    budget: dict                  # token / cost / time 预算
    current_agent: str
    error: str | None
```

约定：

- 列表字段按 key 合并（DOI / arXiv ID / paper_id），避免并行节点覆盖写结果。
- 每个节点只读所需字段，输出新产物；不要在工作记忆中塞整篇文献全文。
- 工具必须声明 JSON Schema、超时、重试、幂等键；同一 `task_id + step + args_hash` 可命中缓存。
- 每条 `PaperNote`、每个综述段落保留 `paper_id` 与证据片段，供引用核验与前端跳转。

### 5.3 Checkpoint 与恢复

- **v0.7 已落地**：线程 ID 使用 `run_id`；默认每个 run 使用独立 `AsyncSqliteSaver` 文件（`agent/.data/checkpoints/{run_id}.sqlite3`），运行元数据 / 事件在每次 emit 后原子写入 `agent/.data/runs/{run_id}.json`。大纲确认暂停、Agent 重启恢复、取消都依赖这套状态。
- **v0.9 共享模式**：设置 `AGENT_CHECKPOINT_BACKEND=postgres` 后 Checkpoint 写入 Postgres，`AGENT_RUN_STORE_BACKEND=redis` 时运行快照写入 Redis；执行权由 Postgres advisory lock 分配，每 15 秒的恢复扫描支持跨实例接管（见 2.7）。`AGENT_DATA_DIR` 仍用于本地文件和 SQLite 模式；共享模式不依赖两实例共享本地文件。
- **v0.8 恢复语义**：Agent 启动自动恢复 RUNNING / PENDING run；Java 流断线自动重连并触发恢复；`TaskRecoveryService` 定期扫描并重新挂接长时间无进展的非终态任务；节点异常按 `AGENT_AUTO_RETRIES` 从 Checkpoint 重试。自动重试耗尽或预算耗尽的任务为 FAILED，但在存在 Checkpoint 时可由用户通过 `POST /api/tasks/{id}/retry` 手动从失败处续跑（见 2.6）；没有 Checkpoint 或 Agent 侧已终结的运行仍需重新发起。
- **同一任务重复下发**：Java `run_id` 幂等；Agent `create_run` 会复用已有 run。确认接口对 `RUNNING` 的重复请求幂等返回。
- **生产选型**：默认单机仍可用 SQLite；多实例共享 Checkpoint 已提供 Postgres Checkpointer + Redis 运行快照 + advisory lock。Java 可通过 `AGENT_BASE_URLS` 直接配置多个 Agent，并在启动/恢复/重试/取消/事件流连接失败时切换实例；活跃 run 的非 owner cancel/retry 返回 409，由 Java 继续寻找 owner。所有 Agent 不可用时仍无法保证立即停止底层执行。
- **注意**：LangGraph 官方主要提供 Memory / SQLite / Postgres saver，MySQL 需要社区包或自实现；Redis 生态有现成实现，选型时确认维护状态。

### 5.4 单 Agent → 多 Agent 演进路径

| 阶段 | 形态 | 改动范围 |
|---|---|---|
| 1 | 单个 `StateGraph`，节点顺序执行 | 本期开始 |
| 2 | 关键节点 Agent 化（Reader 可回查补检索，Writer 可查证重写） | 节点内子图 / 工具循环 |
| 3 | Supervisor 路由；结构化 handoff `{next_agent, reason}` | 编排层增加路由与子图 |
| 4 | 每篇论文一个 Reader 并行 fan-out，再 Critic 评审循环 | 需要并行安全的 state reducer 与聚合节点 |

迁移成本取决于当前设计：只要保持「状态图 + 类型化状态 + 统一工具 + checkpoint + 每节点模型配置 + 事件带 node/agent 字段」，从单 Agent 到多 Agent 主要是编排层工作。反之，如果阶段 1 是一个大 prompt + while 循环，阶段 3 需要重写上下文管理。

## 6. 关键流程

```mermaid
sequenceDiagram
    actor U as 用户
    participant V as Vue
    participant J as Spring Boot
    participant P as Python Agent
    participant G as LangGraph
    participant X as 数据源 / 模型

    U->>V: 输入研究问题与关键词
    V->>J: POST /api/tasks
    J->>J: 校验权限 / 配额，创建 task
    J->>P: POST /internal/runs
    P->>G: 启动或恢复线程
    loop 执行节点
        G->>X: 检索 / 抓取 / LLM 调用
        G-->>P: 节点结果与产物
        P-->>J: SSE：node / status / delta / artifact
        J-->>V: SSE 转发
    end
    G-->>P: interrupt：等待确认大纲
    P-->>J: 状态 AWAITING_CONFIRM
    J-->>V: 展示大纲
    U->>V: 确认或修改大纲
    V->>J: POST /api/tasks/{id}/confirm
    J->>P: POST /internal/runs/{runId}/resume
    P->>G: resume
    G->>X: 分节写作 / 引用校验
    G-->>P: 完成，产出 artifacts
    P-->>J: 完成回调 / SSE completed
    J-->>V: 展示综述与引用
    V->>J: 请求导出
```

### 任务状态

```text
PENDING → PLANNING → SEARCHING → READING → OUTLINING
        → AWAITING_CONFIRM → WRITING → VERIFYING → COMPLETED
任意阶段 → FAILED / CANCELLED
```

- 失败重试从最近成功节点继续；重试次数、退避策略可配置。
- SSE 事件字段从一开始就带 `node`、`agent` 字段，UI 可展示阶段进度；以后多 Agent 不需要改协议。
- 当前事件类型：`run.started`、`run.awaiting_confirmation`、`run.cancelled`、`node.started`、`node.completed`、`outline.ready`、`outline.confirmed`、`artifact.created`、`run.completed`、`run.failed`。`node.delta` 为后续 token 级流式输出预留。

## 7. 接口边界

### 7.1 Spring Boot ↔ Python Agent（内部）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/internal/runs` | 创建 run；body 含 `task_id`、`question`、`keywords`、`options`；`task_id` 作为幂等键 |
| GET | `/internal/runs/{run_id}` | 查询 run 状态与产物引用 |
| POST | `/internal/runs/{run_id}/resume` | 人工确认 / 修改大纲后恢复 |
| POST | `/internal/runs/{run_id}/retry` | 失败 run 从 Checkpoint 续跑，或重新挂接仍在运行的 run；追加 `run.retried` |
| POST | `/internal/runs/{run_id}/cancel` | 取消仍在执行或挂起的 run |
| GET | `/internal/runs/{run_id}/events` | SSE 事件流；支持 `Last-Event-ID` 断线续传 |

- 认证：`X-Internal-Token`（或服务间 mTLS）；仅内网访问。
- Python 不直接写业务库；产物通过 MinIO 对象 key + Spring 回调 / 查询获取。
- 长连接断开时，Spring 可用 `Last-Event-ID` 重连，或按 run 状态轮询兜底。

### 7.2 前端 ↔ Spring Boot（对外）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET / POST | `/api/tasks` | 创建 / 列出当前用户任务 |
| GET | `/api/tasks/{id}` | 查询任务与当前节点状态 |
| GET | `/api/tasks/{id}/events` | SSE 进度 / 输出流；支持 `Last-Event-ID` |
| POST | `/api/tasks/{id}/confirm` | 提交编辑后的 Markdown 大纲并恢复暂停的 Agent |
| POST | `/api/tasks/{id}/retry` | 失败任务从最近 Checkpoint 手动恢复；无 Checkpoint 等不可重试场景返回 409 |
| POST | `/api/tasks/{id}/rerun` | 为已取消任务创建新任务，复制问题/关键词/options，消耗 1 次额度 |
| POST | `/api/tasks/{id}/cancel` | 立即取消任务并尽力通知 Agent 停止 |
| GET | `/api/tasks/{id}/review` | 获取综述正文、引用与核验报告 |
| GET | `/api/tasks/{id}/exports/{format}` | 按需下载；format 为 `md` / `docx` / `pdf`，返回附件；DOCX/PDF 走缓存 |
| GET | `/api/tasks/{id}/usage` | 模型用量与 token 预算；旧任务可按需从结果回填 |
| POST | `/api/auth/verify-email` / `resend-verification` / `forgot-password` / `reset-password` | 账号邮箱验证与密码重置（公开端点，限流由部署层补充） |
| POST | `/api/admin/users/{id}/reset-password` | 管理员直接重置目标用户密码（不能重置自己） |
| POST | `/api/admin/users/{id}/reset-quota` | 管理员重置目标用户当天已用额度；历史日期不变 |
| GET | `/api/papers/{id}` | 论文详情、来源与证据片段（后续目标） |

### 7.3 SSE 事件示例

```json
{
  "schema_version": 1,
  "run_id": "run_01H...",
  "task_id": "task_01H...",
  "seq": 42,
  "node": "extract_notes",
  "agent": "Reader",
  "type": "node.completed",
  "status": "completed",
  "data": {
    "paper_id": "doi:10.xxxx/xxxxx",
    "note_id": "note_...",
    "tokens": 1800
  },
  "ts": "2026-12-17T13:20:00+08:00"
}
```

## 8. 数据设计

### 8.1 MySQL（v0.8 已落地表）

迁移文件为 [V1__init.sql](../backend/src/main/resources/db/migration/V1__init.sql)、[V2__model_usage.sql](../backend/src/main/resources/db/migration/V2__model_usage.sql)、[V3__account_email_security.sql](../backend/src/main/resources/db/migration/V3__account_email_security.sql)。实际已经落地的表：

| 表 | 状态 | 关键字段 |
|---|---|---|
| `app_user` | 已落地 | `id`, `username`, `password_hash`, `display_name`, `email`, `email_verified`, `user_role`, `enabled`, `token_version`, `last_login_at`, `created_at`, `updated_at`；v0.7 增加邮箱唯一键 |
| `account_token` | v0.7 | `id`, `user_id`, `purpose`, `token_hash`, `target_email`, `expires_at`, `used_at`, `created_at` |
| `model_usage` | v0.7 | `id`, `task_id`, `user_id`, `run_id`, `node`, `kind`, `model`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `usage_json`, `created_at` |
| `project` | 已落地 | `id`, `owner_id`, `title`, `description`, `created_at`, `updated_at` |
| `research_task` | 已落地 | `id`, `user_id`, `project_id`, `question`, `keywords_json`, `options_json`, `status`, `progress`, `current_node`, `current_agent`, `error_message`, `idempotency_key`, `last_event_seq`, 时间戳 |
| `task_run` | 已落地 | `id`, `task_id`, `user_id`, `run_id`, `status`, `error_message`, 时间戳 |
| `task_event` | 已落地 | `id`, `task_id`, `run_id`, `user_id`, `seq`, `node`, `agent`, `event_type`, `status`, `payload_json`, `created_at` |
| `task_artifact` | 已落地 | `id`, `task_id`, `user_id`, `run_id`, `kind`, `object_key`, `content_type`, `meta_json`, `created_at` |
| `daily_quota` | 已落地 | `user_id`, `quota_date`, `used_count` |

`task_step`、`paper`、`paper_source`、`citation` 仍为后续目标表；当前论文与引用结果保存在 Agent 的 `result.json` 中，任务事件以 `payload_json` 形式存在 `task_event`。模型用量已落入独立的 `model_usage` 表；账号令牌落入 `account_token` 表。

Milvus 只保存分块向量与少量过滤字段；MySQL 仍是任务、事件与产物元数据的真相源。

### 8.2 Milvus 集合设计

```text
collection: paper_chunks
fields:
  chunk_id     VARCHAR(64)       # primary key
  embedding    FLOAT_VECTOR      # dim = EMBEDDING_DIM（当前 1024）
  user_id      INT64             # partition key，必填
  task_id      VARCHAR(64)       # 任务级过滤
  paper_id     VARCHAR(128)
  paper_index  INT32
  title        VARCHAR(1024)
  section      VARCHAR(64)       # abstract / fulltext / fulltext:methods 等
  chunk_index  INT32
  year         INT32
  doi          VARCHAR(256)
  source       VARCHAR(32)       # openalex / arxiv / crossref
  text         VARCHAR(8192)
index:
  dense: AUTOINDEX, COSINE
consistency: Strong
filter: user_id == <uid> and task_id == "<task_id>"
```

- **Embedding 维度在建 collection 前确定**；换模型必须重建 collection 并重新灌数据。
- 当前检索链路是「关键词 / API 检索 → Rerank → 直接开放获取 PDF 抓取（可选）→ 摘要 / 全文切分 → 稠密向量召回 → 回退本地片段」；`sparse` / BM25 混合检索尚未实现。
- 过滤字段：当前强制 `user_id` + `task_id`；年份、来源、venue 的过滤为后续策略预留。

### 8.3 Redis、MinIO 与 Postgres

- **v0.9 实际使用**：Redis 还保存共享模式下的 Agent 运行快照 `ai4r:agent:run:{run_id}` 与运行索引 `ai4r:agent:runs`；前文已有的登录失败限流、任务队列、SSE pub/sub、恢复扫描 leader 锁保持不变。
- **Postgres（可选）**：`docker compose --profile cluster` 提供 `ai4research-postgres` 容器；LangGraph 创建 `checkpoints`、`checkpoint_blobs`、`checkpoint_writes` 表，按 `thread_id=run_id` 保存共享 Checkpoint。Agent 执行权通过 Postgres session advisory lock 分配，不依赖外部 `ai4r:lock:task`。
- **MinIO 导出桶**：`users/{user_id}/tasks/{task_id}/review.md`、`result.json`；导出缓存位于 `users/{user_id}/tasks/{task_id}/exports/review-{hash}.{docx|pdf}`，不登记到 `task_artifact`。
- **Checkpoint 实际位置**：默认 LangGraph 原生 SQLite Checkpoint 在 `agent/.data/checkpoints/{run_id}.sqlite3`，运行元数据 / 事件在 `agent/.data/runs/{run_id}.json`；共享模式下 Checkpoint 在 Postgres，运行快照在 Redis。它们是 Agent 执行态，不是 MySQL 业务数据的替代。
- **导出**：Java 按需转换并缓存；依赖 `PANDOC_PATH` / `PANDOC_PDF_ENGINE` 及可选模板路径配置。缓存键包含 Markdown、引擎、字体与模板配置的哈希，修改模板内容后需递增 `EXPORT_CACHE_VERSION`。
- **后续规划**：`ai4r:cache:paper:{doi}`、`ai4r:ratelimit:{provider}`、PDF / 解析对象的用户前缀方案，以及更细粒度的容器运行时治理。共享 Checkpoint 已通过可选 Postgres + Redis 模式提供，默认仍保留本地文件模式；per-user 解析容器池已提供可选实现。

## 9. 安全、合规与可靠性

- **密钥**：模型 Key、学术 API Key 只存服务端 `.env` / 密钥管理系统；不入库、不进前端、不进日志。开发 / 生产使用不同 Key。
- **中转站风险**：中转站可能记录请求内容、存在限流或模型替换；生产环境保留官方 API / 自部署回退路径，敏感数据先脱敏。
- **Prompt Injection**：检索到的 PDF / 网页内容按不可信数据处理；不得让其改写 system prompt、调用任意 URL 或执行代码。工具白名单、超时、响应大小限制。
- **引用核验**：LLM 输出引用后必须回查 DOI / 标题 / arXiv ID；对无法验证的引用给出明确标记；禁止把检索结果之外的文献写进参考文献。
- **成本控制（v0.7）**：Chat / Embedding / Rerank 用量写入 `model_usage` 表；`AGENT_TOKEN_BUDGET` 为每任务 token 上限（默认 200000，0 不限制），在继续调用 Chat 前检查；当前没有金额定价、按用户/项目成本预算或中途流式 token 硬截断。
- **全文安全**：PDF 来源限于检索结果中的直接开放获取 URL；限制大小、页数、超时与字符数，不执行脚本。配置 GROBID 时 PDF 发送到本机/内网的独立 GROBID 容器；启用 `AGENT_PARSER_SANDBOX_ENABLED` 时 pypdf 与可选 OCR 在无网络/只读容器中按用户/任务运行，容器不可用则回退摘要；未启用这些容器时仍在 Agent 本地进程内解析。启用 `AGENT_PARSER_POOL_ENABLED` 后同一用户的多个任务复用容器，不同用户不共享；运行时仍受内存/PID 限额、无网络、只读和非 root 约束。
- **账号令牌**：`account_token` 只存 SHA-256 哈希、目标邮箱、过期时间与使用时间；重置密码会轮换 `token_version`。SMTP 未配置时不发送邮件，管理员直接重置仍可用。登录、验证和重置端点仍需在部署层补充限流。
- **模型流式与重试**：Chat 调用统一超时 / 退避；大纲与写作使用流式 Chat，长输出不再被单次网关响应超时截断。
- **限流与重试**：外部 API 和模型调用统一退避、超时、缓存；对 arXiv / Crossref 等遵守速率与 User-Agent 要求。
- **数据合规**：Google Scholar 无官方 API，不得无授权大规模抓取；CNKI / 万方内容需版权授权；只存必要的论文元数据和开放获取全文。
- **审计与回放**：任务事件、证据链、引用核验报告可回放；错误时能定位到具体节点、模型调用和来源。
- **用户隔离（v0.5）**：所有任务读取均校验归属，SSE / 综述不能跨用户访问；管理员也不绕过该约束；MinIO 与 Milvus 的键 / 过滤条件强制用户维度。
- **配额（v0.5）**：每日配额在 MySQL 中原子扣减，时区 `Asia/Shanghai`；幂等重试不重复扣；429 在 HTTP 层明确反馈。

## 10. 部署与环境

### 10.1 本地开发（Windows + Docker Desktop / WSL2）

| 组件 | 建议 | 端口 / 说明 |
|---|---|---|
| Vue 3 + Vite | Node.js 22 LTS + pnpm | 5173 |
| Spring Boot | Java 21 LTS + Maven 3.9+ | 8080 |
| Python Agent | conda 环境 `AI4Research`（Python 3.12） | 8000 |
| MySQL | Docker `mysql:8.x` | 3306 |
| Redis | Docker `redis:7.x` | 6379；共享模式保存 Agent 运行快照 |
| Postgres（可选共享 Checkpoint） | Docker `postgres:16-alpine`，Compose `cluster` profile | 5432；LangGraph Checkpointer 与 advisory lock |
| MinIO | Docker `minio/minio` | 9000 / 9001 |
| Milvus Standalone | Docker（etcd + 内部 MinIO + Milvus） | 19530；建议给 Docker ≥8GB 内存 |
| Pandoc + TeX Live / XeLaTeX | 本机安装，由后端调用 | DOCX / PDF 导出；当前本机 Pandoc 2.12 + TeX Live 2026 |
| Tesseract + Poppler（可选 OCR） | 本机/conda 安装，由 Agent 调用 | 扫描 PDF 的 OCR 回退；本机 Tesseract 5.5.2 + TeX Live pdftoppm |
| SMTP（可选邮件） | 自备邮件服务 | 邮箱验证 / 找回密码；未配置时使用管理员直接重置 |
| GROBID（可选结构化解析） | `docker-compose.yml` 的 `grobid` 服务，`grobid/grobid:0.9.1-crf`，本机 8070 / 8071 | 与 Agent 进程隔离的 TEI 解析；默认不启用 |
| PDF 解析沙箱（可选） | 本机构建 `ai4research-pdf-parser:local`（`agent/parser`） | 默认每次 pypdf/OCR 解析一个临时容器；可切换 per-user 长期容器池；无网络、只读、用户/任务标签；镜像含 Poppler/Tesseract 英文数据；默认关闭 |
| 可选：MinerU / Attu / Langfuse | 按需 | 验证后再安装 |

> 早期若想减少资源占用，可用 Milvus Lite（仅 Linux / macOS），Windows 上通过 WSL2 运行；其 `pymilvus` API 与 Standalone 基本一致。

### 10.2 开发机建议

- 16GB+ 内存、4 核以上 CPU、30GB+ 空闲磁盘（Milvus 和大模型工具链比较吃资源）。
- 通过系统代理访问中转站和外网 API；Docker 也需配置代理 / 镜像源。
- 当前机器已准备 conda 环境 `AI4Research`（Python 3.12.12，路径 `D:\anaconda\envs\AI4Research`），用于 Agent 与探测脚本。
- 模型接入验证脚本：本机 `scripts/test_relay_api.py`（`scripts/` 已 gitignore，不随仓库分发）；配置模板：`.env.example`（本地复制为 `.env` 并填写）。

### 10.3 核心环境变量

```dotenv
LLM_BASE_URL=
LLM_API_KEY=
LLM_CHAT_MODEL=
LLM_REASONING_MODEL=

EMBEDDING_MODEL=
EMBEDDING_DIM=
EMBEDDING_BASE_URL=
EMBEDDING_API_KEY=

RERANK_MODEL=
RERANK_BASE_URL=
RERANK_API_KEY=
```

完整变量与注释见 [`.env.example`](../.env.example)。Chat 使用 `LLM_*`；Embedding 与 Rerank 使用独立配置：当前已接入硅基流动（`https://api.siliconflow.cn/v1`、`BAAI/bge-m3` / `BAAI/bge-reranker-v2-m3`），不要求与 Chat 同一家。

v0.5 新增的业务鉴权配置：`JWT_SECRET`、`APP_ADMIN_USERNAME`、`APP_ADMIN_PASSWORD`、`APP_ADMIN_DISPLAY_NAME`、`APP_QUOTA_DAILY_LIMIT`、`APP_TIMEZONE`、`APP_CORS_ALLOWED_ORIGINS`、`APP_REGISTRATION_ENABLED`；Java 与 Agent 之间的内部调用使用 `AGENT_BASE_URL`、可选的 `AGENT_BASE_URLS`（多实例逗号分隔，覆盖前者）与 `AGENT_INTERNAL_TOKEN`。v0.11 新增 `AGENT_PARSER_POOL_ENABLED`、`AGENT_PARSER_POOL_IDLE_SECONDS` 与 `AGENT_INSTANCE_ID`。

v0.6 新增配置：`AGENT_DATA_DIR`（Checkpoint / 运行快照目录，默认 `agent/.data`）、`AGENT_OUTLINE_MAX_CHARS`、`AGENT_MAX_PAPERS`（默认 6）、`AGENT_MAX_FULLTEXT_PAPERS`、`AGENT_FULLTEXT_CHUNKS_PER_PAPER`、`AGENT_FULLTEXT_TIMEOUT_SECONDS`、`AGENT_FULLTEXT_MAX_BYTES`、`AGENT_FULLTEXT_MAX_PAGES`、`AGENT_FULLTEXT_MAX_CHARS`；导出使用 `PANDOC_PATH`、`PANDOC_PDF_ENGINE`、`PANDOC_CJK_FONT`、`PANDOC_TIMEOUT_SECONDS`。

v0.7 新增配置：`AGENT_TOKEN_BUDGET`、`AGENT_AUTO_RETRIES`、`AGENT_OCR_ENABLED`、`AGENT_OCR_LANGUAGES`、`AGENT_OCR_MIN_TEXT_CHARS`、`AGENT_OCR_MAX_PAGES`、`AGENT_OCR_DPI`、`AGENT_OCR_TIMEOUT_SECONDS`、`AGENT_OCR_TESSERACT_PATH`、`AGENT_OCR_PDFTOPPM_PATH`、`AGENT_OCR_TESSDATA_DIR`、`AGENT_STREAM_MAX_RECONNECTS`、`TASK_RECOVERY_INTERVAL_MS`、`TASK_RECOVERY_INITIAL_DELAY_MS`、`TASK_RECOVERY_STALE_SECONDS`；账号安全使用 `APP_EMAIL_VERIFICATION_REQUIRED`、`APP_WEB_BASE_URL`、`MAIL_ENABLED`、`MAIL_HOST` / `MAIL_PORT` / `MAIL_USERNAME` / `MAIL_PASSWORD` / `MAIL_FROM` / `MAIL_SMTP_AUTH` / `MAIL_STARTTLS` / `MAIL_VERIFY_TTL_HOURS` / `MAIL_RESET_TTL_MINUTES`；导出缓存 / 模板使用 `PANDOC_DOCX_REFERENCE_DOC`、`PANDOC_PDF_HEADER_INCLUDE`、`PANDOC_PDF_TEMPLATE`、`EXPORT_CACHE_VERSION`。

v0.8 新增配置：`AGENT_GROBID_URL`（可选，`http://127.0.0.1:8070`）、`AGENT_GROBID_TIMEOUT_SECONDS`（默认 120），以及 Compose 的 `GROBID_PORT` / `GROBID_ADMIN_PORT`。失败任务重试复用同一 run 的 Checkpoint，无新增环境变量；重试不改变每日配额。

v0.9 新增配置：`AGENT_CHECKPOINT_BACKEND`（`sqlite` / `postgres`）、`AGENT_RUN_STORE_BACKEND`（`file` / `redis`）、`AGENT_RECOVERY_SCAN_SECONDS`（postgres 模式默认 15）、`AGENT_POSTGRES_URL`，以及 Compose `cluster` profile 的 `AGENT_POSTGRES_DB` / `AGENT_POSTGRES_USER` / `AGENT_POSTGRES_PASSWORD` / `AGENT_POSTGRES_PORT`。共享模式在 Windows 上必须通过 `agent/run_agent.py` 启动（SelectorEventLoop）。PDF 解析沙箱使用 `AGENT_PARSER_SANDBOX_ENABLED`、`AGENT_PARSER_IMAGE`、`AGENT_PARSER_DOCKER_PATH`、`AGENT_PARSER_TIMEOUT_SECONDS`、`AGENT_PARSER_MEMORY_MB`、`AGENT_PARSER_PIDS_LIMIT`。

## 11. 测试与验收

- **模型接入探测**：如本地保留了 `scripts/test_relay_api.py`，可运行它确认 Embedding、Rerank 是否可用，记录模型名、端点与向量维度；探测 Chat / tools 可选。该脚本不随仓库分发。
- **2026-12-17 实测**：中转站 Chat / function calling 通过；Embedding / Rerank 已由硅基流动 BGE API 验证（`BAAI/bge-m3` 1024 维、`BAAI/bge-reranker-v2-m3`），探测脚本退出码 0。
- **2026-12-18 v0.5 实测**：管理端登录 / 用户列表 / 角色调整 / 停用、普通用户跨用户任务访问 404、配额 429、任务 SSE 回放与 `Last-Event-ID` 过滤、综述读取、账号资料与改密（旧 Token 失效）、登录失败限流（第 6 次 429）均通过；前端 `pnpm typecheck` / `pnpm build` 通过，并用 Edge 无头模式走通登录 → 新建任务 → 实时进度 → 综述 → 刷新后阅读，以及账号设置（资料、改密、Token 轮换、刷新后保持登录）。测试用户与产物验证后清理。
- **2026-12-18 v0.6 实测**：浏览器确认编辑后的大纲；Agent 重启后从 SQLite Checkpoint 恢复并完成写作；2 篇开放获取 PDF 被解析为全文证据，`evidence_level` / 页面徽标一致；暂停任务通过浏览器取消；Markdown / DOCX / PDF 下载成功（DOCX 可解压且含编辑内容，PDF 为有效 PDF）；跨用户导出 404、非法格式 400。模型用量记录在 `result.json`，测试结果与痕迹在验证后清理。
- **2026-12-18 参考文献导出回归**：旧 `review.md` 的参考文献条目仅以单换行分隔，GFM / Pandoc 会把它们合并成一段；Agent 新产物改为空行分隔，Java 读取旧产物时兼容归一化。Java 单元测试 5 项、Agent unittest 2 项、合成任务 review API / Markdown / DOCX / PDF 回归均得到 6 条独立参考文献。
- **2026-12-18 v0.7 实测**：Redis Stream 任务队列消费确认；两个后端实例（8080 / 8081）共享 Redis，8080 上取消的任务事件被 8081 的 SSE 收到；真实任务在 WRITING 阶段终止 Agent 后，重启自动从 Checkpoint 恢复并完成，Java 重新连接；合成任务验证 Java 恢复扫描；LangGraph `ainvoke(None)` 与节点自动重试单测通过。`model_usage` 自动写入 6 条（Chat / Embedding / Rerank），用量 API 与页面显示 31,125 / 200,000 tokens；导出缓存 MISS → HIT；扫描 PDF 的 Tesseract OCR 抽取通过；SMTP 测试完成注册验证、忘记密码、重置密码与管理员直接重置；前端浏览器 smoke 覆盖账号安全页面与用量面板；Agent unittest 11 项通过。
- **2026-12-19 v0.8 实测**：真实任务在 WRITING 阶段停止 Agent，Java 将任务判为 `FAILED` 后重启 Agent 并调用 `POST /api/tasks/{id}/retry`，Agent 重新挂接 RUNNING run，任务经 `RETRYING` 最终完成；浏览器失败页“从失败处重试”按钮、确认弹窗、SSE 重连与最终综述展示通过，浏览器无控制台错误。合成 `run.retried` 事件验证 `TaskSseService` 从 Last-Event-ID 0 重放时过滤旧 `run.failed`；FAILED run 的 Checkpoint 重试与缺失 Checkpoint 拒绝逻辑有 Agent 单测。GROBID 0.9.1-crf 容器实测：arXiv PDF 抽取 28,304 字符，识别 Abstract / Introduction / Background / Results / Conclusion 章节，完整 `fetch_text` 路径确认优先使用 GROBID；Agent unittest 16 项、Java unittest 7 项通过。
- **2026-12-19 v0.9 实测**：两个使用不同本地数据目录的 Agent 实例共享 Postgres Checkpointer 与 Redis 运行快照；A 创建 run 到 AWAITING_CONFIRM 后 B 能读取同一状态，A 确认并进入 WRITING 后终止，B 在心跳扫描中等待 advisory lock 释放后自动从同一 `thread_id` 续跑至 COMPLETED，Postgres 中该 run 有 13 条 Checkpoint 记录。验证了 Windows SelectorEventLoop 启动器、无本地文件共享的运行快照、跨实例事件/状态读取与唯一执行者约束。共享测试 run 随后从 Redis / Postgres / MinIO / Milvus 清理。
- **2026-12-19 v0.9 解析沙箱实测**：`ai4research-pdf-parser:local` 镜像构建成功；3 页样例 PDF 经无网络、只读、cap drop、内存/PID 限额、非 root UID 的容器解析出 8,930 字符；命令带 `ai4r.user_id` / `ai4r.task_id` 标签。单元测试覆盖容器参数与失败处理。当前 Windows Docker Desktop 下单次容器启动耗时有明显波动（数十秒），默认关闭；GROBID 仍是默认推荐的结构化解析路径。最终 Agent unittest 43 项、Java unittest 19 项通过。
- **2026-12-19 v0.10 OCR 沙箱实测**：镜像加入 Poppler 与 Tesseract 英文数据（184 MB）；图像型扫描 PDF 在无网络/只读/非 root 容器中通过 OCR 提取 642 字符，完整 `PdfTextService.fetch_text` 路径返回 642 字符；单元测试覆盖 OCR 参数传递。当前 Windows Docker Desktop 下单次容器启动耗时有波动，默认关闭。
- **2026-12-19 v0.11 per-user 容器池实测**：同一用户的连续两次解析使用同一容器，耗时 2.19s 与 0.13s，结果一致；同一容器随后完成图像型 PDF OCR（1.73s，642 字符），测试结束容器被回收。帧协议单元测试覆盖错误响应后继续处理下一请求。
- **2026-12-19 v0.11 Java cancel/retry 实测**：双 Agent 测试后端在 WRITING 阶段取消任务，Java 成功路由到持有 run 的 Agent，任务变为 CANCELLED；另建任务后停止两个有效 Agent，以不可用 LLM 地址启动故障 Agent，任务真实进入 FAILED（模型服务暂时不可用），重启两个有效 Agent 后调用 retry，从共享 Checkpoint 恢复并 COMPLETED（综述 41,508 字符）。MinerU 因本机无安装、无镜像且无 GPU，仅完成可行性评估，未接入未验证路径。
- **2026-12-19 v0.12 单任务参考文献数量实测**：`reference_count=1` 被 API 以 400 `INVALID_REFERENCE_COUNT` 拒绝且不消耗额度；`reference_count=4` 的任务在 Checkpoint 中选出 4 篇 `ranked_papers`（index 1–4）；该任务写作阶段曾遇到上游 LLM 503，重试后完成，最终综述 26,557 字符且包含 4 条参考文献；未设置时回退 `AGENT_MAX_PAPERS=6`。
- **2026-12-19 v0.13 管理员额度重置实测**：测试用户今日额度置为已用 2/3，普通用户调用重置接口返回 403；管理员调用 `POST /api/admin/users/{id}/reset-quota` 后返回 `used=0, remaining=3`，用户侧 `/quota` 同步归零；不存在用户返回 404。测试用户与额度记录已清理。
- **2026-12-19 v0.14 已取消任务重新运行实测**：任务在 AWAITING_CONFIRM 取消后调用 rerun，返回 201 和新 task_id；新任务复制问题、关键词和 `reference_count=4`，额度剩余 2 → 1；同一幂等键重复提交返回同一新任务；新任务取消后原任务仍保持 CANCELLED。测试用户、任务与运行产物已清理。
- **2026-12-19 v0.15 RAG 质量优化实测**：`reference_count=4` 的完整任务生成 23 篇候选、2 篇全文、8 条证据和 4 条参考文献；按章节写作后 critic 报告 11 个问题并完成一轮修订；claim-level 核验 30 条 claim 中 21 条有支撑、9 条标记无支撑（warning）；`quality_metrics` 与 Reviewer/claim/critic/revision 用量写入 `result.json`。离线检索基准 4 个问题期望标题平均召回 0.875。测试用户、任务、Run/Checkpoint、Milvus 与 MinIO 产物已清理。
- **2026-12-19 v0.10 多 Agent Java 实测**：测试后端以 `AGENT_BASE_URLS` 指向 8001 / 8002 两个集群 Agent。任务启动落在 A、事件流连接 B；终止 B 后 Java 事件流自动切到 A；重启 B 后再终止持有 run 的 A，Java 事件流切回 B，B 通过周期恢复扫描从 Postgres Checkpoint 恢复，任务最终 COMPLETED（综述 40,464 字符）。Java 单测覆盖启动/重试/取消/事件流故障转移，Agent 单测覆盖非 owner 取消被拒绝。测试后端与临时 Agent 已停止并清理，生产 8080 恢复单 Agent 默认。 
- **单元测试**：节点输入输出、工具 schema、去重、引用匹配、状态 reducer。
- **端到端**：一个主题从创建任务到导出，全链路可在 UI 看到节点进度与证据链。
- **质量指标（建议）**：
  - 引用可解析率（DOI / 标题能回查）
  - 引用支持率（claim 是否被所引片段支持）
  - 关键文献覆盖率（对比人工金标）
  - 检索 Recall@K、无证据断言率
  - 单任务 token / 成本 / 耗时
- **评测工具（后续）**：RAGAS / DeepEval / TruLens；用 20–50 个人工标注主题做回归集。

## 12. 演进路线

| 阶段 | 目标 | 验证点 |
|---|---|---|
| 0 | 环境与模型接入验证 | Chat / tools 通过；Embedding / Rerank（硅基流动）探测通过、维度 1024 已确认 |
| 1 | 骨架 + 单 Agent 状态图 | 三源检索、大纲确认、生成带引用 Markdown |
| 2 | 全文获取与结构化抽取 | 摘要 / OA PDF 可用；笔记与证据片段沉淀 |
| 3 | 引用核验 + 混合检索 + Rerank | 引用回查报告；检索质量提升 |
| 4 | 并行 Reader、Critic、多 Agent Supervisor | 同一任务耗时与质量对比；成本可控 |
| 5 | 观测、评测、配额与生产发布 | 回归集、审计、限流、备份、监控 |

> v0.21 已落地阶段 1 的完整单任务链路、阶段 2 的 GROBID / 章节 / 可选 OCR 能力、可选 per-task 与 per-user PDF/OCR 解析沙箱、人工确认 / 持久化、多实例任务队列与 SSE、崩溃恢复与节点重试、失败任务手动重试、已取消任务重新运行、单任务参考文献数量、管理员每日额度重置、Agent 多查询混合召回 / MMR / 分章节写作 / critic / claim-level 引用核验 / 独立 Reviewer、多引用 claim 来源补齐 / 全文候选重试 / 更严格章节证据约束、6 查询规划 / Semantic Scholar 引用图扩展 / 章节级证据检索、搜索源限流 / 按来源查询预算 / 429 退避重试、报告长度控制 / critic 修订保护 / Claim 定向改写与删除兜底、OpenAlex API Key、Fast Reviewer 两级模型与规则 claim 预筛、离线质量基准与 A/B 验证、可选共享 Checkpoint / 多实例 Agent 恢复、Java 多 Agent 地址与事件流/取消/重试故障转移、模型用量表 / 预算 / 页面、导出缓存 / 模板、邮箱验证 / 密码重置与管理端重置。仍未实现：MinerU 等更深解析、完整的通用团队权限与按用户成本预算。

## 13. 待确认事项

1. **已确认（2026-12-17）**：Chat 中转站只提供 Chat，Chat 与 tool calling 可用；Embedding / Rerank 已接入硅基流动 BGE API 并通过探测：`BAAI/bge-m3`（1024 维）、`BAAI/bge-reranker-v2-m3`。
2. 后续可选评估：本地 BGE 权重或 Jina / OpenAI 等作为 Embedding / Rerank 的备份；当前不作为阻塞项。
3. LangGraph Checkpoint 持久化：本地默认仍使用原生 `AsyncSqliteSaver`；已提供可选 `AsyncPostgresSaver` + Redis 运行快照 + advisory lock 的共享模式并完成跨实例恢复验证。生产默认是否切换到共享模式仍需结合实际 Agent 实例部署方式评估。
4. 全文解析：已接入可选 GROBID（TEI 章节 / 摘要 / 图表标题）与可选的 per-task / per-user pypdf/OCR 解析沙箱，仍未接入 MinerU 或更深的表格 / 公式结构化；MinerU 仅完成可行性评估，GROBID 仍是当前可运行的深层解析方案。
5. Google Scholar / 网页搜索是否接入 SerpAPI 或 Serper，及合规边界。
6. 生产阶段模型使用中转站还是官方 API；数据隐私与成本如何平衡。
7. 团队 / 项目级权限：v0.5 已实现 USER / ADMIN 角色与用户级隔离；是否进一步支持团队、项目共享与项目级角色仍待评估。
8. Milvus 部署形态：本地 Docker、独立服务器或托管服务（Zilliz Cloud）。
9. 仍需持续关注解析容器启动开销、容器运行时与镜像供应链安全，以及 per-user 池的容量治理和异常清理；Java 多 Agent 地址、事件流故障转移、跨实例活跃 run 的 cancel / retry owner 尝试，以及 per-task / per-user PDF/OCR 解析沙箱与共享 Checkpoint 均已落地。

## 14. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v0.1 | 2026-12-17 | 初版：Java + Python/LangGraph + Milvus 架构、数据与接口边界、演进路径 |
| v0.2 | 2026-12-17 | 模型接入实测：当前中转站仅 Chat，Embedding / Rerank 需独立服务；架构图模型层改为模型网关 |
| v0.3 | 2026-12-17 | 接入硅基流动 BGE API 并实测通过：`BAAI/bge-m3`（1024 维）+ `BAAI/bge-reranker-v2-m3` |
| v0.4 | 2026-12-17 | 新增 2.2 工程边界与契约（职责 / 数据归属 / 接口 / 信任 / 失败 / 版本），SSE 事件增加 `schema_version`；更新架构图边界面板 |
| v0.5 | 2026-12-18 | MVP 落地：新增 2.3 用户 / 隔离 / 配额；确认实际数据表与 Milvus schema；记录 Redis / MinIO 实际键；补充账号与改密、SSE 回放、端到端验证和未完成边界 |
| v0.6 | 2026-12-18 | 新增人工大纲确认与持久化 Checkpoint、任务取消、开放获取 PDF 全文证据、按需 Markdown / DOCX / PDF 导出、流式 Chat 与模型用量记录；更新配置、验证记录与未完成边界 |
| v0.7 | 2026-12-18 | 新增 Redis 任务队列 / pub-sub 多实例 SSE、事件级 Checkpoint 持久化与自动恢复、模型用量表 / API / 页面 / token 预算、章节识别与可选 OCR、导出缓存 / 模板、邮箱验证 / 找回密码 / 管理员直接重置；更新配置、验证记录与未完成边界 |
| v0.8 | 2026-12-19 | 新增失败任务手动重试（Agent 同 run Checkpoint 恢复 / 重新挂接、RETRYING 状态、SSE 旧终态过滤、前端按钮）与可选 GROBID TEI 结构化解析；更新配置、验证记录与未完成边界 |
| v0.9 | 2026-12-19 | 新增可选 Postgres Checkpointer + Redis 运行快照 + Postgres advisory lock 的共享 Checkpoint / 多实例 Agent 恢复模式；新增 Windows `run_agent.py` SelectorEventLoop 启动器；新增可选 per-task pypdf 解析沙箱镜像与容器隔离；完成跨实例 WRITING 故障转移与解析沙箱验证 |
| v0.10 | 2026-12-19 | Java 支持多个 Agent 地址的轮询与启动/恢复/重试/取消/事件流故障转移；Agent 非 owner 取消返回 409 并持有租约校验；完成 Java + 双 Agent 的流故障转移与 owner 故障恢复联调；解析沙箱加入 Poppler/Tesseract OCR 与参数传递 |
| v0.11 | 2026-12-19 | 新增可选 per-user 长期解析容器池与二进制帧协议、空闲回收和失败回退；容器复用/OCR 实测通过；完成 Java 多 Agent cancel/retry 真实任务联调；完成 MinerU 可行性评估 |
| v0.12 | 2026-12-19 | 新增单任务参考文献数量输入（`options.reference_count`，2–200），未设置时回退 `AGENT_MAX_PAPERS`；后端校验、Agent 截断与前端新任务表单联动；目标较大时扩大检索候选预算 |
| v0.13 | 2026-12-19 | 新增管理员重置任意用户当天额度的 API 与用户管理页面操作；列表按“今日剩余额度”展示 `remaining / limit`，仅重置当天 `used_count`，历史日期不变 |
| v0.14 | 2026-12-19 | 新增已取消任务重新运行：复制问题/关键词/options 创建新任务并消耗额度，保留原取消任务；支持幂等键与前端确认/跳转 |
| v0.15 | 2026-12-19 | Agent RAG 质量优化：多查询混合检索、chunk rerank、MMR、分章节写作与 critic、独立 Reviewer、claim-level 引用支撑、仅引用参考文献、质量指标与离线基准 |
| v0.16 | 2026-12-19 | 基于 A/B 继续优化：多引用 claim 来源补齐、claim 上下文保留、全文候选重试、更严格章节证据约束、`claim_support_rate` 指标与 Reviewer reasoning 兼容配置 |
| v0.17 | 2026-12-20 | Token 优化实验：Fast Reviewer 两级模型（默认关闭）、规则 claim 预筛、critic 修订级别测试、claim 阶段 token 约 -39% 的量化记录 |
| v0.18 | 2026-12-20 | RAG 优化：6 条查询规划、Semantic Scholar 引用图一跳扩展、大纲后章节级证据检索、扩展检索基准与真实任务验证 |
| v0.19 | 2026-12-21 | 搜索源限流修复：按来源查询预算、请求间隔、429 指数退避；补充 RAG A/B 根因、行业实践与快速并发搜索验证 |
| v0.20 | 2026-12-21 | 报告长度控制、critic 修订长度保护与无支撑 Claim 清理节点；外部 Claim 77.80%，但 Critic/全文指标回退 |
| v0.21 | 2026-12-21 | Claim 定向改写替代大规模删除、删除上限 2；新增 OpenAlex API Key 支持；3 题 smoke Claim 93–100%，但 OpenAlex 无 Key 导致全文覆盖 0 |
