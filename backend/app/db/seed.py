from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.core.config import settings
from app.core.security import hash_password
from app.db.models import Company, CompanyAnalysis, CompanySource, FollowUpTask, Offer, SalesDraft, SuppressionEntry, User, Workspace
from app.db.session import SessionLocal

COMPANIES = [
    ("演示·启明星精密设备有限公司", "精密制造", "华东", "50-99", "qualified"),
    ("演示·蓝海工业机器人有限公司", "工业机器人", "华南", "100-499", "opportunity"),
    ("演示·北辰检测仪器有限公司", "检测设备", "华北", "20-49", "prospect"),
    ("演示·云轴自动化有限公司", "自动化设备", "西南", "50-99", "won"),
    ("演示·恒川包装机械有限公司", "包装机械", "华中", "100-499", "lost"),
    ("演示·拓维新能源装备有限公司", "新能源装备", "华东", "500-999", "prospect"),
]
OFFERS = [
    ("企业 AI 知识库", "制造业", "整合内部资料并提供可追溯问答", ["知识分散", "新人培训慢"], ["引用可追溯", "权限隔离"]),
    ("AI 客服自动化", "设备制造", "辅助处理常见售后问题并转人工", ["重复咨询多", "响应慢"], ["人工审核", "知识库驱动"]),
    ("销售线索跟进自动化", "B2B", "结构化管理线索、草稿与跟进任务", ["跟进遗漏", "记录分散"], ["确定性工作流", "全程审计"]),
]

def seed():
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == settings.admin_email.lower())): return
        workspace = Workspace(name=settings.admin_workspace); db.add(workspace); db.flush()
        user = User(workspace_id=workspace.id, email=settings.admin_email.lower(), password_hash=hash_password(settings.admin_password), role="admin"); db.add(user); db.flush()
        offers = []
        for name, industry, desc, pains, selling in OFFERS:
            item = Offer(workspace_id=workspace.id, name=name, target_industry=industry, description=desc, pain_points_json=pains, selling_points_json=selling, status="active"); db.add(item); offers.append(item)
        db.flush(); companies = []
        for name, industry, region, size, status in COMPANIES:
            company = Company(workspace_id=workspace.id, name=name, normalized_name=name.lower(), industry=industry, region=region, employee_range=size, website="https://example.invalid", description="虚构演示数据，仅用于产品功能展示，不代表真实客户。", crm_status=status, owner_user_id=user.id)
            db.add(company); db.flush(); db.add(CompanySource(company_id=company.id, source_type="manual", source_url="https://example.invalid", raw_content="虚构演示资料")); companies.append(company)
        db.flush()
        for idx, company in enumerate(companies[:3]):
            db.add(CompanyAnalysis(company_id=company.id, model="mock-ai-v1", prompt_version="analysis-v1", score=82-idx*7, recommended_offer_id=offers[idx].id, recommended_offer=offers[idx].name, pain_points_json=["演示痛点：资料分散"], sales_strategy_json=["演示策略：先验证需求"], evidence_json=["依据：虚构演示资料"], confidence=0.72, input_snapshot_json={"demo": True}, status="succeeded"))
            db.add(SalesDraft(company_id=company.id, offer_id=offers[idx].id, channel="email", subject=f"与{company.name}交流数字化流程", content="AI 草稿：这是虚构演示内容，发送前请人工审核。", prompt_version="sales-content-v1", model="mock-ai-v1", status="draft" if idx < 2 else "approved", approved_by=user.id if idx == 2 else None))
            db.add(FollowUpTask(company_id=company.id, action_type="call", title="演示跟进任务", description="确认当前业务流程", scheduled_at=datetime.now(timezone.utc)+timedelta(days=idx), status="pending", assigned_to=user.id))
        db.add(SuppressionEntry(workspace_id=workspace.id, contact_type="email", contact_value="blocked@example.invalid", reason="演示：已明确要求停止联系"))
        db.commit()

if __name__ == "__main__": seed()
