# 扩展指南

第三方能力定义在 `app/integrations/contracts.py`：`CompanySearchProvider`、`CrawlerProvider`、`AIProvider`、`EmailSender`、`CRMProvider`。新增供应商时：

1. 在 integrations 下实现接口并用 Pydantic 校验输入输出。
2. 在组合根按环境变量选择实现，禁止业务模块直接导入供应商 SDK。
3. 将耗时或可重试动作放入 Worker，先落库任务再投递。
4. 为幂等、失败、超时、权限、合规策略和审计添加测试。
5. 邮件发送前重新读取 consent 与 suppression，人工批准不能绕过实时策略。

搜索和爬虫只允许采集有明确来源的企业公开商务信息；不得采集个人联系方式、绕过验证码或网站限制。

