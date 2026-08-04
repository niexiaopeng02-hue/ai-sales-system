# 架构

## 模块化单体

```mermaid
flowchart LR
  UI["React 管理端"] --> API["FastAPI REST API"]
  API --> AUTH["认证与工作空间"]
  API --> DOMAIN["企业 / CRM / 活动 / 合规"]
  API --> JOBS["任务中心"]
  JOBS --> REDIS[(Redis)]
  REDIS --> WORKER["Celery Worker"]
  WORKER --> AI["AIProvider"]
  AI --> MOCK["Mock AI"]
  AI --> OAI["OpenAI Responses API"]
  AUTH --> PG[(PostgreSQL)]
  DOMAIN --> PG
  WORKER --> PG
```

API 创建确定性 `job` 记录后才投递 Celery。Worker 通过数据库条件更新领取任务，避免同一排队任务重复执行。AI 只分析和生成内容，不改变退订状态，也不执行外发。

外发边界固定为：生成草稿 → 合规检查 → 人工批准 → 发送适配器 → 审计。MVP 在发送适配器处明确禁用。

