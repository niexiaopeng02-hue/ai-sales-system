import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, delete, func, or_, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.models import (  # noqa: E402
    AICall,
    AuditLog,
    Campaign,
    CampaignLead,
    Company,
    CompanyAnalysis,
    CompanySource,
    ConsentRecord,
    Contact,
    ContactPoint,
    FollowUpTask,
    Interaction,
    Job,
    Offer,
    SalesDraft,
)

COMPANY_PREFIX = "E2E虚构设备企业"
OFFER_PREFIX = "E2E AI 产品"
DEFAULT_DATABASE_URL = "postgresql+psycopg://ai_sales:ai_sales@127.0.0.1:5433/ai_sales"


def ids(db: Session, model, *criteria) -> set[str]:
    return set(db.scalars(select(model.id).where(*criteria)).all())


def collect_scope(db: Session):
    company_ids = ids(db, Company, Company.name.startswith(COMPANY_PREFIX))
    offer_ids = ids(db, Offer, Offer.name.startswith(OFFER_PREFIX))
    company_sources = ids(db, CompanySource, CompanySource.company_id.in_(company_ids))
    contacts = ids(db, Contact, Contact.company_id.in_(company_ids))
    contact_points = ids(db, ContactPoint, ContactPoint.company_id.in_(company_ids))
    consent_records = ids(
        db, ConsentRecord, ConsentRecord.contact_point_id.in_(contact_points)
    )
    analyses = ids(db, CompanyAnalysis, CompanyAnalysis.company_id.in_(company_ids))
    drafts = ids(
        db,
        SalesDraft,
        or_(
            SalesDraft.company_id.in_(company_ids),
            SalesDraft.offer_id.in_(offer_ids),
        ),
    )
    follow_ups = ids(db, FollowUpTask, FollowUpTask.company_id.in_(company_ids))
    interactions = ids(db, Interaction, Interaction.company_id.in_(company_ids))
    campaign_leads = ids(db, CampaignLead, CampaignLead.company_id.in_(company_ids))
    jobs = ids(db, Job, Job.entity_id.in_(company_ids))

    all_ai_calls = db.scalars(select(AICall)).all()
    ai_calls = {
        item.id
        for item in all_ai_calls
        if (item.input_summary or {}).get("entity_id") in company_ids
    }
    entity_ids = (
        company_ids
        | offer_ids
        | drafts
        | follow_ups
        | jobs
        | analyses
        | campaign_leads
    )
    audit_logs = ids(db, AuditLog, AuditLog.entity_id.in_(entity_ids))

    shared_drafts = db.scalar(
        select(func.count())
        .select_from(SalesDraft)
        .where(
            SalesDraft.offer_id.in_(offer_ids),
            SalesDraft.company_id.not_in(company_ids),
        )
    ) or 0
    campaigns = ids(db, Campaign, Campaign.offer_id.in_(offer_ids))
    if shared_drafts or campaigns:
        raise RuntimeError(
            "检测到 E2E 前缀产品被范围外草稿或营销活动引用，删除范围不明确，已停止"
        )

    return {
        "audit_logs": (AuditLog, audit_logs),
        "ai_calls": (AICall, ai_calls),
        "jobs": (Job, jobs),
        "consent_records": (ConsentRecord, consent_records),
        "sales_drafts": (SalesDraft, drafts),
        "campaign_leads": (CampaignLead, campaign_leads),
        "interactions": (Interaction, interactions),
        "follow_up_tasks": (FollowUpTask, follow_ups),
        "contact_points": (ContactPoint, contact_points),
        "contacts": (Contact, contacts),
        "company_analyses": (CompanyAnalysis, analyses),
        "company_sources": (CompanySource, company_sources),
        "companies": (Company, company_ids),
        "offers": (Offer, offer_ids),
    }


def validate_database(database_url: str):
    url = make_url(database_url)
    if url.host not in {"127.0.0.1", "localhost"} or url.database != "ai_sales":
        raise RuntimeError(
            "维护脚本只允许连接本机 ai_sales 开发数据库；当前目标不符合安全限制"
        )


def main():
    parser = argparse.ArgumentParser(
        description="统计或清理明确 E2E 前缀的历史数据；默认仅 dry-run"
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("E2E_CLEANUP_DATABASE_URL", DEFAULT_DATABASE_URL),
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="显式确认后才执行事务删除",
    )
    args = parser.parse_args()
    validate_database(args.database_url)
    engine = create_engine(args.database_url, pool_pre_ping=True)

    with Session(engine) as db:
        scope = collect_scope(db)
        counts = {name: len(item_ids) for name, (_, item_ids) in scope.items()}
        print("模式：", "CONFIRM DELETE" if args.confirm else "DRY RUN（未删除）")
        print(f"企业前缀：{COMPANY_PREFIX}")
        print(f"产品前缀：{OFFER_PREFIX}")
        for name, count in counts.items():
            print(f"{name}: {count}")
        print(f"total: {sum(counts.values())}")

        if not args.confirm:
            db.rollback()
            return

        for model, item_ids in scope.values():
            if item_ids:
                db.execute(delete(model).where(model.id.in_(item_ids)))
        db.commit()
        print("事务删除已完成。")


if __name__ == "__main__":
    main()
