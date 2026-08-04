# API

FastAPI 在 `/docs` 和 `/openapi.json` 自动生成文档。成功响应为资源或分页对象；错误统一为：

```json
{"error":{"code":"validation_error","message":"请求参数校验失败","details":[]}}
```

认证使用 `Authorization: Bearer <JWT>`。主要资源：`/auth`、`/workspaces`、`/companies`、`/imports`、`/contacts`、`/contact-points`、`/offers`、`/analyses`、`/sales-drafts`、`/campaigns`、`/campaign-leads`、`/interactions`、`/follow-up-tasks`、`/consents`、`/suppressions`、`/jobs`、`/audit-logs`、`/health`。

耗时操作返回 202 和任务对象；客户端轮询 `/jobs/{id}`。重复请求可携带 `idempotency_key`。

