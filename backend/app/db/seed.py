from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.core.config import settings
from app.core.security import hash_password
from app.db.models import (Company, CompanyAnalysis, CompanySource, FollowUpTask,
                           LeadDiscoveryCampaign, Offer, SalesDraft, SuppressionEntry, User, Workspace)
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

DISCOVERY_TEMPLATES = [
    {
        "name": "机械自动化设备企业",
        "target_market": "识别适合购买设备制造企业AI知识库的中国设备制造企业",
        "target_industries": ["包装机械", "自动化设备", "食品机械", "灌装设备", "贴标设备",
                              "工业机器人", "非标自动化", "装配自动化", "检测设备", "CNC", "激光设备"],
        "keywords": ["产品中心", "非标定制", "技术参数", "应用案例", "FAQ"],
    },
    {
        "name": "外贸制造企业",
        "target_market": "寻找具有出口、OEM、ODM、海外市场或询盘业务的中国制造企业",
        "target_industries": ["制造业"],
        "keywords": ["出口", "OEM", "ODM", "海外市场", "询盘"],
    },
]


def ensure_discovery_templates(db, workspace_id):
    existing = set(db.scalars(select(LeadDiscoveryCampaign.name).where(
        LeadDiscoveryCampaign.workspace_id == workspace_id)).all())
    for template in DISCOVERY_TEMPLATES:
        if template["name"] not in existing:
            db.add(LeadDiscoveryCampaign(workspace_id=workspace_id, status="draft", target_regions=[],
                                         excluded_keywords=[], min_score=65, daily_limit=20,
                                         source_mode="mock", **template))


def ensure_discovery_offers(db, workspace_id):
    exists = db.scalar(select(Offer).where(Offer.workspace_id == workspace_id,
                                           Offer.name == "AI外贸销售自动化系统"))
    if not exists:
        db.add(Offer(workspace_id=workspace_id, name="AI外贸销售自动化系统", target_industry="外贸制造",
                     description="将公开询盘、AI客户分析、报价辅助、邮件草稿、客户跟进、CRM流程与企业知识库结构化；不自动发送。",
                     pain_points_json=["询盘信息分散", "报价与跟进依赖人工"],
                     selling_points_json=["证据化客户分析", "人工审批草稿", "CRM流程审计"], status="active"))

def seed():
    with SessionLocal() as db:
        existing_user = db.scalar(select(User).where(User.email == settings.admin_email.lower()))
        if existing_user:
            ensure_discovery_templates(db, existing_user.workspace_id)
            ensure_discovery_offers(db, existing_user.workspace_id); db.commit(); return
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
        ensure_discovery_templates(db, workspace.id)
        ensure_discovery_offers(db, workspace.id)
        db.commit()

if __name__ == "__main__": seed()
