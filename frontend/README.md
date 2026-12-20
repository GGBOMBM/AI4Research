# AI4Research 前端

面向科研文献的 AI 研究助手前端，界面语言为简体中文。用户登录后可提交研究问题，实时查看智能体的检索、去重排序、解析摘要或可用的开放获取全文并抽取笔记、证据召回、大纲确认、撰写与引用核验进度，并在任务完成后阅读、导出带引用核验的文献综述。

## 技术栈

- Vue 3（`<script setup lang="ts">`）+ Vite 8 + TypeScript
- Pinia + Vue Router
- Element Plus + `@element-plus/icons-vue`
- axios（REST）、fetch + ReadableStream（SSE）
- marked + DOMPurify（综述 Markdown 渲染）
- pnpm

## 快速开始

环境要求：Node.js `^20.19.0` 或 `>=22.12.0`（Vite 8 要求），pnpm 已安装。后端 API 运行在 `http://localhost:8080`。

```bash
cd frontend
pnpm install
pnpm dev       # http://127.0.0.1:5173
pnpm build     # vue-tsc --noEmit && vite build
pnpm typecheck
pnpm preview   # 预览 dist，http://127.0.0.1:4173
```

Vite 开发服务器将 `/api` 代理到 `http://localhost:8080`（`changeOrigin: true`），前端不直接连接 Python Agent（8000 端口）。

## 目录结构

```text
src/
├─ api/          http 实例与拦截器、auth / tasks / admin 接口、SSE 消费
├─ components/   BrandLogo、QuotaCard、TaskStatusBadge、TaskTimeline、PaperCard、MarkdownReport、HowItWorks、AuthUtilityLayout 等
├─ layouts/      AppLayout（侧边栏 + 移动端抽屉 + 顶栏）
├─ pages/        AuthPage、ForgotPasswordPage、ResetPasswordPage、VerifyEmailPage、DashboardPage、NewTaskPage、TaskDetailPage、AccountPage、AdminUsersPage、403 / 404
├─ router/       路由与登录 / 管理员守卫
├─ stores/       auth（token、user、quota、启动恢复）
├─ styles/       设计变量、基础样式、Element Plus 覆写、Markdown 排版
├─ utils/        SSE 解析器、阶段映射、错误文案、时间/校验/幂等/剪贴板等
├─ types.ts      与后端契约对应的 TypeScript 类型
├─ main.ts       应用启动：恢复会话、注册 401 处理、挂载应用
└─ env.d.ts
```

## 主要页面

| 路径 | 说明 |
|---|---|
| `/login` | 登录 / 注册分屏页，客户端校验；忘记密码入口、未验证邮箱重发入口；注册成功或待验证时相应跳转 |
| `/forgot-password` | 找回密码：提交邮箱、通用成功状态、`MAIL_UNAVAILABLE` 提示 |
| `/reset-password` | 重置密码：从查询参数读取 token，新密码 + 确认，成功后前往登录；失效令牌提示 |
| `/verify-email` | 邮箱验证：挂载时自动验证一次性 token，展示成功 / 失败，重复挂载或刷新不重复消费 |
| `/` | 工作台：问候语、额度卡片（3 个每日名额）、开始新研究、最近任务、研究流程说明 |
| `/tasks/new` | 新建研究：研究问题、关键词、可选参考文献数量、额度提示、幂等键提交、429 处理 |
| `/tasks/:id` | 任务详情：进度、SSE 时间线、实时动态、人工确认 / 编辑大纲、取消任务、已取消任务重新运行、综述正文与 Markdown / DOCX / PDF 导出、来源与核验卡片、模型用量 |
| `/account` | 账号设置：只读账号信息、更新显示名称 / 邮箱、邮箱验证状态与重发邮件、修改密码并自动维持当前登录会话 |
| `/admin/users` | 管理员用户管理：搜索、分页、启用状态、角色调整、邮箱验证状态、今日剩余额度展示与重置、重置用户密码、确认与错误处理 |
| `/403`、未匹配路径 | 无权限 / 页面不存在 |

## 关键行为

- **登录态**：JWT 存储于 `localStorage` 的 `ai4research_token`；启动时调用 `/auth/me` 恢复 user 与 quota。
- **401 处理**：axios 响应拦截器与 SSE 消费层共用同一个处理函数；清理登录态并跳转 `/login`（保留 `redirect`，附带 `reason=expired`）。登录 / 注册接口自身的 401 视为凭证错误，不触发全局登出。
- **注册与邮箱验证**：`AuthResponse.token` 视为可空。注册响应含 token 时保持自动登录；若 token 为空（要求邮箱验证的注册模式），不写入登录状态，切回登录模式并提示验证邮件已发送，登录用户名会预填。验证页在挂载时调用 `POST /auth/verify-email`，以内存 + `sessionStorage` 缓存 token 结果并对进行中的请求去重，避免开发环境重复挂载或刷新时重复消费一次性令牌；错误结果也缓存，但用户可手动“重新验证”。登录遇到 `EMAIL_NOT_VERIFIED` 时提供“重发验证邮件”：若用户名本身是邮箱则直接使用，否则通过 Prompt 输入邮箱。
- **忘记 / 重置密码**：登录表单提供“忘记密码？”链接。`/forgot-password` 提交邮箱后展示不区分账号是否存在的通用成功状态；`MAIL_UNAVAILABLE` 通过统一错误码映射提示。`/reset-password` 从查询参数读取 token，客户端校验新密码 8–72 位与两次一致；成功后展示前往登录链接，`INVALID_ACCOUNT_TOKEN` / `PASSWORD_UNCHANGED` 有中文提示，缺少 token 时直接显示链接不完整。重置成功链接携带 `reset=success` 供登录页展示提示。
- **SSE**：使用 `fetch` + `ReadableStream` 读取（因为 `EventSource` 无法携带 `Authorization`）；解析器支持分块缓冲、多行 `data:`、注释心跳、`CRLF` 边界、`id:` 更新 `Last-Event-ID`；按 `seq` 去重。事件流异常中断时在任务未终态的情况下按 1s / 2s / 4s / 8s 做指数退避，最多自动重连 4 次；连接稳定存活 10 秒后再次断线会重新获得重连次数。手动重试会立即重连。
- **终态任务**：直接加载任务后不再打开 SSE；`COMPLETED` 时请求 `/review`；`FAILED` / `CANCELLED` 展示状态与错误信息。`FAILED` 另有“从失败处重试”入口，调用 `POST /tasks/{id}/retry`，成功后重新初始化任务并消费新的 SSE 流。`CANCELLED` 另有“重新运行”入口，确认后调用 `POST /tasks/{id}/rerun` 创建新任务并跳转到新任务详情页，原取消任务保留。
- **失败重试**：重试前显示确认对话框，提示会从 Checkpoint 继续并可能继续消耗 token；后端无 Checkpoint / 不允许重试时展示统一错误文案。成功后任务进入 `RETRYING`；后端 `TaskSseService` 会过滤重试标记之前的旧终态事件，页面不会因旧 `run.failed` 立即关闭 SSE。重试不重新扣每日配额。`run.retried` 事件还会清除本地失败文案与 finished_at。
- **人工确认大纲**：`AWAITING_CONFIRM` 时任务详情展示可编辑大纲面板。大纲从 `outline.ready` / `run.awaiting_confirmation` 事件的 `data.outline` 恢复，按事件 `seq` 取最新值；刷新页面后依赖 SSE 回放重新获取，6 秒未收到则转为空状态并提供“重新获取大纲”（重新初始化并回放事件流，不并发打开 SSE）。确认时调用 `POST /tasks/{id}/confirm`；若后端返回的 TaskView 仍为 `AWAITING_CONFIRM`，前端保持面板并显示“已提交确认”，等待 SSE 的 `outline.confirmed` / 撰写事件推进，避免重复提交。空大纲提交表示接受原始大纲，最大 8000 字符。
- **取消任务**：任何非终态任务在详情页页头都提供“取消任务”，大纲面板中也可取消；操作前有确认对话框，成功后应用返回的 TaskView，若为终态则立即收尾并中止 SSE。`run.cancelled` 事件同样按终态处理；终态任务不显示取消入口。
- **研究阶段**：共七个阶段（检索、去重排序、抽取笔记、证据召回、大纲确认、撰写、引用核验），不因新增的全文解析节点增加阶段。`fetch_fulltext` 与 `extract_notes` 都归入抽取笔记阶段；抓取开放获取全文时该阶段保持活跃，说明为“解析摘要或可用的开放获取全文，抽取可追溯的证据片段与笔记”，不表示每篇文献都能获得全文。`outline` / `confirm_outline` 节点归入大纲确认阶段；`AWAITING_CONFIRM` 时大纲阶段保持当前活跃阶段的视觉，并以“等待确认”标识提示。
- **综述与来源**：`marked`（GFM 表格、代码块、标题）→ `DOMPurify` 清洗 → 表格包裹可横向滚动容器；链接统一加 `target="_blank"` 与 `rel="noreferrer noopener"`。来源链接只允许 `http(s)`，优先论文 `url`，其次 `https://doi.org/...`。
- **综述导出**：仅在任务为 `COMPLETED` 且已加载到非空综述正文时显示 Markdown / DOCX / PDF 导出按钮组。下载通过带 `Authorization` 的 axios 请求 `GET /tasks/{id}/exports/{format}`（`responseType: 'blob'`）；从 `Content-Disposition` 解析文件名（优先 `filename*`，其次 `filename`，并做非法字符与路径清理，无法解析时回退为 `ai4research-review-<taskId>.<ext>`），再用临时 object URL 触发浏览器下载，全程不离开任务详情页。导出请求期间三个按钮全部禁用并显示加载态，避免重复点击；失败时解析 Blob 中的 JSON 错误体并复用错误码映射，成功时显示 toast。
- **模型用量**：任务为 `COMPLETED`（含任务状态经由刷新 / SSE 推进到完成）时并行请求 `GET /tasks/{id}/usage`，不阻塞综述、来源或导出；非完成状态不请求。面板放在综述与来源之后，默认展开且可通过 `<details>` 折叠；失败只影响该面板并显示可重试的错误状态。加载成功但没有 `items` 时隐藏面板。内容显示总 token、prompt / completion、按节点统计（`query_expand` → 检索策略、`outline` → 大纲生成、`write` → 综述撰写等，未知节点回退原字符串；并展示可选的 kind 与 model），`token_limit > 0` 时显示预算进度条与剩余 token；`budget_exceeded` 为真或总用量超过上限时显示警告。`token_limit = 0`（`remaining_tokens = -1`）视为未设置预算上限，不显示进度条。任务切换或离开页面会重置用量状态，旧请求使用 generation / 请求序号隔离。
- **新建任务**：提交期间禁用按钮并携带 `Idempotency-Key`（UUID）。输入变化会生成新键；网络结果未知（断网 / 超时）或服务端 5xx 时保留旧键用于安全重试，明确的 4xx 响应（参数错误 / 额度不足等）后才重置。
- **额度**：登录响应、`/quota`、创建任务 201 响应与 429 都会刷新额度显示；429 时展示中文额度说明并禁用提交，支持手动刷新额度。
- **用户管理**：管理员路由由前端守卫与后端 `@PreAuthorize` 双重保护；当前登录账号的启用开关与角色选择均被禁用，后端也拒绝 `CANNOT_DISABLE_SELF` / `CANNOT_CHANGE_OWN_ROLE`。列表 / 卡片展示邮箱状态（已验证 / 待验证 / 未绑定）。新增“重置密码”对话框，包含新密码与确认密码，客户端校验 8–72 位与两次一致；当前管理员自己的操作按钮禁用（引导到账号设置），成功后合并后端返回的 AdminUser、关闭对话框并提示，`CANNOT_RESET_SELF` / `PASSWORD_UNCHANGED` 均有中文提示。列表的“今日剩余额度”列与卡片提供“重置额度”操作，展示 `remaining / limit`，进度条按剩余比例计算；确认后调用 `POST /admin/users/{id}/reset-quota`，合并返回的 AdminUser 并刷新额度；允许重置包括当前管理员在内的任意用户，历史记录和其他日期不受影响。所有修改先确认、成功后合并后端返回的 AdminUser，失败则回滚角色选择并提示错误。
- **账号设置**：所有登录用户可从侧边栏「账户 → 账号设置」或底部用户信息区进入 `/account`。资料表单调用 `PATCH /auth/profile`，成功后用响应的 `{user, quota}` 更新 auth store，并用服务端规范化结果回填表单（显示名称留空回退用户名、邮箱留空清除）。资料区展示当前邮箱的验证状态（未绑定 / 待验证 / 已验证）；邮箱存在且未验证时提供“重发验证邮件”，调用 `POST /auth/resend-verification` 并处理 `MAIL_UNAVAILABLE`。密码表单调用 `POST /auth/change-password`，成功后通过 store 原子写入新 `token / user / quota`，当前浏览器保持登录，旧 token 由后端吊销；`INVALID_CURRENT_PASSWORD` 与 `PASSWORD_UNCHANGED` 均有中文提示。页面不读取或展示 token。
- **无障碍**：语义化标签、表单标签与错误提示、`:focus-visible` 焦点样式、跳转到主内容链接、`aria-current` / `aria-live` / `role="log"` / `progressbar`、移动端抽屉支持 Esc 与遮罩关闭、`prefers-reduced-motion` 降级。
- **无外部资源**：全部使用系统字体栈与内联 SVG，不加载 Google Fonts 或 CDN。

## 与后端的契约对齐说明

- 所有 JSON 字段按契约使用 `snake_case`，对应后端 Jackson `SNAKE_CASE` 配置。
- 注册：用户名 3–32 位、以字母/数字开头且只含字母数字 `. _ -`；密码 8–72 位；显示名称选填；邮箱在默认模式选填，要求邮箱验证模式下必填。这些限制与当前后端 `RegisterRequest` 校验一致，前端先做校验以提供即时中文提示。默认模式注册返回 token；要求邮箱验证的模式可能返回 `token: null`、`email_verification_pending: true`，缺少邮箱时返回 `EMAIL_REQUIRED`，邮箱占用返回 `EMAIL_TAKEN`。
- 登录与用户视图：`AuthResponse` 的 `email_verification_pending` 表示邮箱尚未验证；`UserView` / `AdminUserView` 新增 `email_verified`（前端缺少该字段时按未验证展示）。要求验证的账号登录未验证时返回 `EMAIL_NOT_VERIFIED`；旧响应仍可正常展示。
- 邮箱与密码恢复：`POST /auth/verify-email`（`{token}`）、`POST /auth/resend-verification`（`{email}`）、`POST /auth/forgot-password`（`{email}`）、`POST /auth/reset-password`（`{token, new_password}`，密码 8–72 位）；管理员重置密码为 `POST /admin/users/{id}/reset-password`（`{new_password}`，密码 8–72 位，返回 AdminUserView），管理员重置今日额度为 `POST /admin/users/{id}/reset-quota`（无请求体，返回 AdminUserView）。这些接口都是公开的（管理员重置除外）；`MAIL_UNAVAILABLE`、`INVALID_ACCOUNT_TOKEN`、`EMAIL_NOT_VERIFIED`、`EMAIL_REQUIRED`、`EMAIL_TAKEN`、`EMAIL_MISSING`、`CANNOT_RESET_SELF`、`PASSWORD_UNCHANGED` 均有中文错误映射。
- 新建任务：研究问题 3–2000 字符；关键词最多 20 个、单个不超过 100 字符；参考文献数量使用输入框，可填 2–200 的整数，不填时不传 `options.reference_count`，由 Agent 使用全局默认值。值与后端校验一致。
- 账号资料：显示名称与邮箱都可选填；清空后保存时提交空字符串而不是省略字段，由后端执行“显示名称回退为用户名 / 清空邮箱”的语义。密码修改会返回新的 `token / user / quota`，并立即使旧 token 失效。
- 人工确认与取消：`POST /tasks/{id}/confirm` 接收 `{outline}`，`outline` 可为空字符串，最大 8000 字符；`POST /tasks/{id}/cancel` 不需要请求体。两者都返回当前 TaskView。前端处理 `TASK_NOT_AWAITING_CONFIRM`、`TASK_BUSY`、`AGENT_UNAVAILABLE`、`TASK_NOT_FOUND` 等错误码，并在确认 / 取消成功但 SSE 尚未更新时保持状态一致。
- 综述导出：`GET /tasks/{id}/exports/{format}`，`format` 为 `md` / `docx` / `pdf`，返回二进制与 `Content-Disposition: attachment`。下载请求覆盖 `Accept` 为 `*/*` 并延长客户端超时至 150 秒（服务端默认 Pandoc 超时 120 秒），不使用裸 `<a href>` 绕过 JWT。`UNSUPPORTED_EXPORT_FORMAT`、`EXPORT_ENGINE_UNAVAILABLE`、`EXPORT_FAILED`、`EXPORT_TIMEOUT` 均有中文提示。
- 全文解析：结果论文可能包含可选的 `evidence_level`（`fulltext` / `abstract`）与 `fulltext_chars`；来源卡片会显示“全文证据”或“摘要证据”，旧结果缺少这些字段时不显示，不影响原有展示。
- 模型用量：`GET /tasks/{id}/usage` 返回 `task_id`、`items`、`prompt_tokens`、`completion_tokens`、`total_tokens`、`token_limit`、`remaining_tokens`、`budget_exceeded`；前端将字段视为可选并做缺失兜底，`token_limit = 0` 时 `remaining_tokens = -1` 表示不限预算。用量接口只对当前用户的任务开放，非本人 / 不存在的任务返回 404。
- 不带时区的后端 `LocalDateTime`（如 `created_at`、`resets_at`）按 `Asia/Shanghai` 解释后再做北京时间展示，避免非中国时区浏览器误读；带 `Z` 或偏移量的时间（如 SSE `ts`）按其原始时区解析。
- 后端错误 JSON `{code, message, details?}` 会映射为中文提示：优先使用内置中文错误码文案，未命中错误码时使用后端中文 `message`；额度耗尽（429）与登录凭证错误（401）有专门处理，避免误报为“登录失效”。

## 工具链说明

- 使用 Vite 8（Rolldown + Oxc），不再依赖 esbuild 子进程；这使构建在当前受限环境中也能完成。
- `pnpm-workspace.yaml` 设置 `autoInstallPeers: false` 与 `verifyDepsBeforeRun: false`：所有 peer 依赖（`vue`、`vite`、`typescript` 等）均为直接依赖，同时避免运行脚本前自动触发安装。
- `vite.config.ts` 同时配置了 `preview` 端口 4173，便于本地验证构建产物。
