# AI Sales System

面向个人销售与小型团队的合规优先 AI 获客管理 MVP。系统管理企业、联系人、产品、营销活动、CRM 状态和跟进任务，并通过确定性后台任务调用 AI 生成企业分析和待人工审核的销售草稿。MVP **不会自动抓取个人联系方式，也不会发送营销邮件**。

## 架构与技术栈

- 前端：React 19、TypeScript、Vite、React Router、TanStack Query、React Hook Form/Zod 依赖预置
- 后端：FastAPI、Pydantic v2、SQLAlchemy 2、Alembic、PostgreSQL 16
- 异步：Celery + Redis 7，任务幂等键、有限重试和状态记录
- AI：统一 `AIProvider`；`MockAIProvider` 与使用 Responses API 结构化输出的 `OpenAIProvider`
- 部署：Docker Compose，含 Postgres、Redis、API、Worker 和 Nginx 前端

代码采用模块化单体：HTTP API、领域数据、服务、集成适配器和 Worker 进程分层，但共享同一数据库和部署单元。详情见 [架构文档](docs/architecture.md)。

## 最快启动（Docker Compose）

要求：Docker Desktop / Docker Engine（含 Compose）。项目已创建本地 `.env`（OpenAI 密钥，仅本机且已忽略）和 `.env.runtime`（开发配置，已忽略）。

```bash
docker compose up --build -d
docker compose ps
```

启动时 API 容器自动运行 `alembic upgrade head` 和 `python -m app.db.seed`。访问：

- 前端：http://localhost:5173
- API 健康检查：http://localhost:8000/health
- OpenAPI：http://localhost:8000/docs

开发管理员：`admin@example.com`；本地密码来自 `.env.runtime` 的 `ADMIN_PASSWORD`。首次登录后请仅将该账户用于演示。

可直接运行端到端冒烟验证。脚本会读取已忽略提交的 `.env.runtime`，启动使用 tmpfs 的独立 PostgreSQL/Redis E2E 栈，并在成功、失败或中断时销毁临时栈；日常开发数据库不会参与：

```powershell
.\backend\.venv\Scripts\python scripts\e2e_smoke.py
```

如需使用不同的 E2E 管理员凭据，可用 `E2E_ADMIN_EMAIL` 和 `E2E_ADMIN_PASSWORD` 显式覆盖。

历史 E2E 数据维护脚本默认只统计、不删除。只有另行审阅 dry-run 结果并显式传入 `--confirm` 才会在单个事务中删除明确 E2E 前缀及其关联记录：

```powershell
.\backend\.venv\Scripts\python scripts\cleanup_e2e_data.py
```

停止：`docker compose down`。如需连同演示数据库一起清除，明确确认后再执行 `docker compose down -v`。

## 环境变量

复制 `.env.example` 的非敏感配置到本地忽略文件；不得提交 `.env`、真实 API 密钥或生产密码。

| 变量 | 说明 |
|---|---|
| `DATABASE_URL` | SQLAlchemy 数据库 URL |
| `REDIS_URL` | Celery broker/result backend |
| `JWT_SECRET` | JWT 签名密钥，生产必须随机生成 |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | 种子管理员，密码不得硬编码到代码 |
| `LLM_PROVIDER` | `mock`（默认）或 `openai` |
| `AI_PROVIDER` | 官网结构化研究的 AI Provider；默认沿用 `LLM_PROVIDER` |
| `OPENAI_API_KEY` | 仅真实 Provider 使用 |
| `OPENAI_MODEL` | 模型名统一配置，默认 `gpt-5.6-luna` |
| `MAX_UPLOAD_MB` | CSV/XLSX 上传上限 |
| `LEAD_DISCOVERY_PROVIDER` | 真实发现 Provider，当前为 `brave` |
| `SEARCH_API_KEY` / `SEARCH_API_ENDPOINT` | Brave Search API Key 与 Web Search endpoint |
| `WEBSITE_*` | 官网抓取超时、页面数、响应体、字符、重试和重定向上限 |
| `LEAD_DISCOVERY_DAILY_LIMIT` | 单 Campaign 每日新增候选保护上限 |

### Mock AI 与真实 OpenAI

开发和 CI 使用 `LLM_PROVIDER=mock`，无需网络即可完整演示。要进行真实 API 验证，将本地 `.env.runtime` 改为 `LLM_PROVIDER=openai`；密钥保存在 `.env`。真实 Provider 使用 OpenAI Responses API 的 Pydantic 结构化输出，结果再次校验后才写库。

### Real Lead Discovery

真实发现使用 [Brave Search API](https://api-dashboard.search.brave.com/app/documentation)，通过 `X-Subscription-Token` 调用 Web Search endpoint。将 `SEARCH_API_KEY` 仅写入已忽略的 `.env`，Campaign 的数据源选择 `search`；没有 Key 时任务会明确失败，不会退回 Mock 或伪造企业。查询由目标行业、地区、关键词、排除词和目标市场组合生成，并先过滤百科、工商查询、平台店铺、新闻、招聘、社交和聚合目录，只保留独立企业官网候选。

### Website Research 与安全限制

Crawler 只访问已确认官网的同一域名：首页后按优先级选择 About、Products、Solutions、Applications、Cases、FAQ、Download、Contact 和 Support。默认最多 10 页，单响应 2MB、单页 20,000 字符、整站 80,000 字符、请求 10 秒、重试 2 次、重定向 5 次。每次请求、DNS 解析和重定向都会拒绝 localhost、回环、内网、链路本地、保留地址及非 HTTP(S) URL；遵守 robots.txt，遇到 401/403/429、验证码或挑战只记录失败，不绕过。

HTML 会先移除脚本、样式、导航和页脚，再保存清理后的标题、摘要、正文、链接、页面类型和来源。只提取官网公开的通用商务邮箱、固定电话、Contact 页面和表单 URL；不收集私人邮箱、个人手机号、微信或 QQ，更不会使用这些信息执行外联。Mock/OpenAI Research 都输出严格结构化 Schema，true 信号必须绑定来源 URL 和证据文本，证据不足会降分或进入人工复核。

### Scheduling

Campaign 支持手动、每日和每周调度，时间按 `Asia/Shanghai` 解释并以 UTC 写库。Celery Beat 每分钟检查到期的 active Campaign，复用现有 Job/Worker 分派，阻止同一 Campaign 并发重复运行；暂停会清除下次运行时间，恢复后重新计算。Mock 数据不计入真实 Dashboard 漏斗。

## 本地非 Docker 开发

后端建议 Python 3.12：

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
alembic upgrade head
python -m app.db.seed
.venv/Scripts/uvicorn app.main:app --reload
```

Worker：

```bash
cd backend
.venv/Scripts/celery -A app.workers.celery_app worker --loglevel=INFO
```

前端：

```bash
cd frontend
npm install
npm run dev
```

## 测试与构建

```bash
cd backend
pytest
ruff check .

cd ../frontend
npm test
npm run typecheck
npm run build
```

后端测试强制 `LLM_PROVIDER=mock`，覆盖登录、工作空间隔离、企业去重、CSV 导入、结构化 AI 校验、分析/草稿任务、审批、禁止联系策略、CRM、审计和失败任务。

## 目录

```text
backend/app/api        REST 接口与认证依赖
backend/app/db         SQLAlchemy 模型、会话与种子数据
backend/app/services   领域服务、审计与合规策略
backend/app/integrations 第三方能力接口和禁用适配器
backend/app/workers    Celery 与确定性任务执行器
frontend/src           中文 React 管理端
docs                   架构、数据库、API、扩展和合规文档
```

## 当前限制与扩展

- “AI 获客”使用独立 Campaign/Candidate 候选池，Mock 模式与 Brave Search 模式均复用证据化五维评分、产品匹配、去重和人工导入 CRM。候选不会自动进入正式企业表。
- `directory`、`custom` Discovery Provider 仍仅保留扩展入口；未配置正式来源时会明确失败，不伪造外部搜索结果。
- 邮件发送、企业搜索、网站采集和外部 CRM 同步仅定义接口，适配器会明确报“尚未启用”。
- 不实现个人联系方式爬取、验证码绕过、LinkedIn/微信自动群发或购买邮箱名单。
- MVP 为单工作空间用户登录，已有工作空间字段隔离；完整邀请、RBAC、SaaS 计费留待后续。
- 生产需要更换 JWT 密钥、管理员密码，配置 HTTPS、备份、速率限制和可观测性告警。
- 当前 `npm audit --omit=dev` 为 0 个漏洞；本项目使用纯客户端 `BrowserRouter`，未启用 RSC/Server Action 模式。后续依赖更新仍应先复核公告适用范围，避免为未启用模式盲目降级。

接入新能力时实现 `CompanySearchProvider`、`CrawlerProvider`、`CRMProvider` 或 `EmailSender`，由组合根注入；业务代码不得直接依赖供应商 SDK。真实发送仍必须遵循“草稿 → 合规检查 → 人工审批 → 发送 → 审计”，且发送前再次检查禁止联系名单。详见 [扩展指南](docs/extension-guide.md) 和 [合规边界](docs/compliance.md)。
