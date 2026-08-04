# 数据库

```mermaid
erDiagram
  WORKSPACE ||--o{ USER : contains
  WORKSPACE ||--o{ COMPANY : owns
  COMPANY ||--o{ COMPANY_SOURCE : has
  COMPANY ||--o{ CONTACT : has
  COMPANY ||--o{ CONTACT_POINT : has
  WORKSPACE ||--o{ OFFER : owns
  COMPANY ||--o{ COMPANY_ANALYSIS : versions
  OFFER ||--o{ COMPANY_ANALYSIS : recommends
  WORKSPACE ||--o{ CAMPAIGN : owns
  CAMPAIGN ||--o{ CAMPAIGN_LEAD : includes
  COMPANY ||--o{ SALES_DRAFT : receives
  COMPANY ||--o{ INTERACTION : timeline
  COMPANY ||--o{ FOLLOW_UP_TASK : schedules
  CONTACT_POINT ||--o{ CONSENT_RECORD : records
  WORKSPACE ||--o{ SUPPRESSION_ENTRY : blocks
  WORKSPACE ||--o{ JOB : queues
  WORKSPACE ||--o{ AUDIT_LOG : audits
```

所有租户根实体带 `workspace_id`；子实体通过企业或活动关联验证所属空间。企业使用 `(workspace_id, normalized_name)` 唯一约束去重。分析记录只新增不覆盖。`job.idempotency_key` 防止客户端重复提交。

迁移：`cd backend && alembic upgrade head`。Compose 会在 API 启动前自动执行。

