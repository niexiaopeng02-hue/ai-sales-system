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
| `OPENAI_API_KEY` | 仅真实 Provider 使用 |
| `OPENAI_MODEL` | 模型名统一配置，默认 `gpt-5.6-luna` |
| `MAX_UPLOAD_MB` | CSV/XLSX 上传上限 |

### Mock AI 与真实 OpenAI

开发和 CI 使用 `LLM_PROVIDER=mock`，无需网络即可完整演示。要进行真实 API 验证，将本地 `.env.runtime` 改为 `LLM_PROVIDER=openai`；密钥保存在 `.env`。真实 Provider 使用 OpenAI Responses API 的 Pydantic 结构化输出，结果再次校验后才写库。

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

- “AI 获客”使用独立 Campaign/Candidate 候选池，Mock 模式可完整演示发现、有限官网研究、证据化五维评分、产品匹配、去重和人工导入 CRM。候选不会自动进入正式企业表。
- `search`、`directory`、`custom` Discovery Provider 仅保留扩展入口；未配置正式来源时会明确失败，不伪造外部搜索结果。
- 邮件发送、企业搜索、网站采集和外部 CRM 同步仅定义接口，适配器会明确报“尚未启用”。
- 不实现个人联系方式爬取、验证码绕过、LinkedIn/微信自动群发或购买邮箱名单。
- MVP 为单工作空间用户登录，已有工作空间字段隔离；完整邀请、RBAC、SaaS 计费留待后续。
- 生产需要更换 JWT 密钥、管理员密码，配置 HTTPS、备份、速率限制和可观测性告警。
- `npm audit` 对 React Router 7.12–8.2 的 RSC/Server Action 模式报告高危 CSRF 公告；本项目使用纯客户端 `BrowserRouter`，未启用受影响模式，并固定到当前稳定版 7.18.2。升级到公告修复版后应及时更新锁文件。

接入新能力时实现 `CompanySearchProvider`、`CrawlerProvider`、`CRMProvider` 或 `EmailSender`，由组合根注入；业务代码不得直接依赖供应商 SDK。真实发送仍必须遵循“草稿 → 合规检查 → 人工审批 → 发送 → 审计”，且发送前再次检查禁止联系名单。详见 [扩展指南](docs/extension-guide.md) 和 [合规边界](docs/compliance.md)。
