import json
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.api.router import page_result, queue_job
from app.db.models import (Company, CompanyAnalysis, CompanySource, ContactPoint, Job, LeadCandidate,
                           LeadDiscoveryCampaign, User)
from app.db.session import get_db
from app.schemas import (LeadCandidateBulkImport, LeadDiscoveryCampaignIn,
                         LeadCandidateQualityIn, LeadDiscoveryCampaignPatch)
from app.core.config import settings
from app.services.common import as_dict, audit, normalize_company_name
from app.services.lead_discovery.deduplication import detect_duplicate
from app.services.lead_discovery.product_matching import match_product
from app.services.lead_discovery.qualification import qualify_candidate
from app.services.lead_discovery.scoring import score_candidate
from app.services.lead_discovery.scheduler import next_run_for

router = APIRouter(prefix="/lead-discovery", tags=["lead-discovery"])
Db = Annotated[Session, Depends(get_db)]
AuthUser = Annotated[User, Depends(current_user)]


def campaign_or_404(db, user, campaign_id):
    item = db.scalar(select(LeadDiscoveryCampaign).where(
        LeadDiscoveryCampaign.id == campaign_id,
        LeadDiscoveryCampaign.workspace_id == user.workspace_id,
    ))
    if not item:
        raise HTTPException(404, "获客任务不存在")
    return item


def candidate_or_404(db, user, candidate_id, lock=False):
    stmt = select(LeadCandidate).where(
        LeadCandidate.id == candidate_id,
        LeadCandidate.workspace_id == user.workspace_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    item = db.scalar(stmt)
    if not item:
        raise HTTPException(404, "潜客候选不存在")
    return item


def campaign_view(db, item):
    data = as_dict(item)
    rows = db.execute(select(LeadCandidate.status, func.count()).where(
        LeadCandidate.campaign_id == item.id).group_by(LeadCandidate.status)).all()
    counts = dict(rows)
    data["candidate_count"] = sum(counts.values())
    data["qualified_count"] = counts.get("qualified", 0)
    data["status_counts"] = counts
    latest = db.scalar(select(Job).where(Job.entity_type == "lead_discovery_campaign",
        Job.entity_id == item.id).order_by(Job.created_at.desc()))
    data["latest_run"] = as_dict(latest) if latest else None
    data["search_configured"] = bool(settings.search_api_key)
    return data


@router.get("/campaigns")
def list_campaigns(user: AuthUser, db: Db):
    items = db.scalars(select(LeadDiscoveryCampaign).where(
        LeadDiscoveryCampaign.workspace_id == user.workspace_id
    ).order_by(LeadDiscoveryCampaign.created_at.desc())).all()
    return [campaign_view(db, item) for item in items]


@router.post("/campaigns", status_code=201)
def create_campaign(payload: LeadDiscoveryCampaignIn, user: AuthUser, db: Db):
    item = LeadDiscoveryCampaign(workspace_id=user.workspace_id, **payload.model_dump())
    db.add(item); db.flush(); item.next_run_at = next_run_for(item) if item.status == "active" else None
    audit(db, user, "lead_discovery.campaign_created", "lead_discovery_campaign", item.id)
    db.commit(); return campaign_view(db, item)


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: str, user: AuthUser, db: Db):
    return campaign_view(db, campaign_or_404(db, user, campaign_id))


@router.patch("/campaigns/{campaign_id}")
def update_campaign(campaign_id: str, payload: LeadDiscoveryCampaignPatch, user: AuthUser, db: Db):
    item = campaign_or_404(db, user, campaign_id)
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(item, key, value)
    try:
        if item.schedule_enabled and item.schedule_frequency == "manual":
            raise ValueError("启用调度时必须选择 daily 或 weekly")
        if item.schedule_enabled and not item.schedule_time:
            raise ValueError("启用调度时必须设置 schedule_time")
        if item.schedule_enabled and item.schedule_frequency == "weekly" and item.schedule_weekday is None:
            raise ValueError("每周调度必须设置 schedule_weekday")
        item.next_run_at = next_run_for(item) if item.status == "active" else None
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(db, user, "lead_discovery.campaign_updated", "lead_discovery_campaign", item.id, changes)
    db.commit(); return campaign_view(db, item)


@router.post("/campaigns/{campaign_id}/run", status_code=202)
def run_campaign(campaign_id: str, user: AuthUser, db: Db, force_refresh: bool = False):
    item = campaign_or_404(db, user, campaign_id)
    if item.status in {"paused", "completed"}:
        raise HTTPException(409, "暂停或已完成的任务不能运行，请先修改状态")
    running = db.scalar(select(Job.id).where(Job.entity_type == "lead_discovery_campaign",
        Job.entity_id == item.id, Job.status.in_(["queued", "running"])))
    if running:
        raise HTTPException(409, "该获客任务已有运行中的作业")
    job, created = queue_job(db, user, "lead_discovery", "lead_discovery_campaign", item.id,
                             {"campaign_id": item.id, "force_refresh": force_refresh, "scheduled": False}, None)
    return {**as_dict(job), "created": created}


@router.get("/candidates")
def list_candidates(user: AuthUser, db: Db, page: int = Query(1, ge=1),
                    page_size: int = Query(50, ge=1, le=100), campaign_id: str | None = None,
                    status: str | None = None, grade: str | None = None):
    stmt = select(LeadCandidate).where(LeadCandidate.workspace_id == user.workspace_id).order_by(
        LeadCandidate.created_at.desc())
    if campaign_id:
        stmt = stmt.where(LeadCandidate.campaign_id == campaign_id)
    if status:
        stmt = stmt.where(LeadCandidate.status == status)
    if grade == "High":
        stmt = stmt.where(LeadCandidate.overall_score >= 80)
    elif grade == "Medium":
        stmt = stmt.where(LeadCandidate.overall_score.between(65, 79))
    elif grade == "Low":
        stmt = stmt.where(LeadCandidate.overall_score < 65)
    return page_result(db, stmt, page, page_size)


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: str, user: AuthUser, db: Db):
    return as_dict(candidate_or_404(db, user, candidate_id))


@router.patch("/candidates/{candidate_id}/quality")
def update_candidate_quality(candidate_id: str, payload: LeadCandidateQualityIn, user: AuthUser, db: Db):
    item = candidate_or_404(db, user, candidate_id, lock=True)
    item.manual_quality = payload.manual_quality
    item.manual_quality_note = payload.manual_quality_note
    audit(db, user, "lead_discovery.candidate_quality_updated", "lead_candidate", item.id,
          {"manual_quality": item.manual_quality})
    db.commit(); return as_dict(item)


@router.post("/candidates/{candidate_id}/research")
def research(candidate_id: str, user: AuthUser, db: Db, force_refresh: bool = False):
    item = candidate_or_404(db, user, candidate_id, lock=True)
    campaign = campaign_or_404(db, user, item.campaign_id)
    try:
        qualify_candidate(db, item, campaign, force_refresh=force_refresh)
    except Exception as exc:
        item.status = "error"; item.research_status = "error"; item.risk_reason = str(exc)[:1000]
        item.error_type = getattr(exc, "error_type", exc.__class__.__name__); item.error_message = str(exc)[:2000]
        db.commit(); raise HTTPException(422, str(exc)) from exc
    audit(db, user, "lead_discovery.candidate_researched", "lead_candidate", item.id)
    db.commit(); return as_dict(item)


@router.post("/candidates/{candidate_id}/re-score")
def rescore(candidate_id: str, user: AuthUser, db: Db):
    item = candidate_or_404(db, user, candidate_id, lock=True)
    if item.research_status != "completed":
        raise HTTPException(409, "候选尚未完成研究")
    campaign = campaign_or_404(db, user, item.campaign_id)
    result = score_candidate(item, campaign.target_industries)
    item.overall_score = result["overall_score"]; item.score_details = result["details"]
    for key, detail in result["details"].items():
        setattr(item, key, detail["score"])
    match = match_product(db, user.workspace_id, item)
    item.recommended_product_id = match["product_id"]; item.recommended_product_name = match["product_name"]
    item.product_fit_score = match["score"]; item.product_fit_reason = match["reason"]
    item.qualification_status = "qualified" if item.overall_score >= campaign.min_score else "rejected"
    item.status = item.qualification_status
    audit(db, user, "lead_discovery.candidate_rescored", "lead_candidate", item.id,
          {"overall_score": item.overall_score})
    db.commit(); return as_dict(item)


def import_one(db, user, candidate_id):
    item = candidate_or_404(db, user, candidate_id, lock=True)
    if item.status == "imported":
        return item, False
    if item.status != "qualified":
        raise HTTPException(409, "只有合格且非重复的候选可以导入 CRM")
    duplicate_id, reason = detect_duplicate(db, user.workspace_id, item.company_name, item.website, item.id)
    if reason:
        item.status = "duplicate"; item.qualification_status = "duplicate"
        item.duplicate_company_id = duplicate_id; item.duplicate_reason = reason
        db.commit(); raise HTTPException(409, f"导入前去重命中：{reason}")
    company = Company(
        workspace_id=user.workspace_id, name=item.company_name,
        normalized_name=normalize_company_name(item.company_name), industry=item.industry,
        region=item.region, website=item.website, description=item.business_summary,
        crm_status="prospect", owner_user_id=user.id,
    )
    db.add(company)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, "正式企业表已存在重复记录") from exc
    campaign = campaign_or_404(db, user, item.campaign_id)
    snapshot = {"candidate_id": item.id, "campaign_id": campaign.id, "campaign_name": campaign.name,
                "score_details": item.score_details, "signals": item.signals_json,
                "source_metadata": item.source_metadata, "research": item.research_data,
                "pages": item.pages_json, "contacts": item.contacts_json}
    db.add(CompanySource(company_id=company.id, source_type="lead_discovery", source_url=item.source_url,
                         raw_content=json.dumps({**snapshot, "summary": item.website_summary}, ensure_ascii=False)))
    for contact in item.contacts_json or []:
        if contact.get("type") not in {"email", "phone"} or not contact.get("value"):
            continue
        db.add(ContactPoint(company_id=company.id, type=contact["type"], value=contact["value"],
            is_public_business=True, source_url=contact.get("source_url"),
            verification_status="verified" if contact.get("source_url") else "unverified",
            consent_status="unknown"))
    db.add(CompanyAnalysis(
        company_id=company.id, model="lead-discovery-v1", prompt_version="lead-score-v1",
        score=item.overall_score, recommended_offer_id=item.recommended_product_id,
        recommended_offer=item.recommended_product_name or "暂无匹配产品", pain_points_json=item.pain_points,
        sales_strategy_json=[item.product_fit_reason] if item.product_fit_reason else [],
        evidence_json=item.discovery_evidence, confidence=None, input_snapshot_json=snapshot, status="succeeded",
    ))
    item.status = "imported"; item.qualification_status = "imported"
    item.imported_company_id = company.id; item.imported_at = datetime.now(timezone.utc)
    audit(db, user, "lead_discovery.candidate_imported", "lead_candidate", item.id,
          {"company_id": company.id, "campaign_id": campaign.id})
    db.commit(); return item, True


@router.post("/candidates/{candidate_id}/import", status_code=201)
def import_candidate(candidate_id: str, user: AuthUser, db: Db):
    item, created = import_one(db, user, candidate_id)
    return {"candidate": as_dict(item), "created": created, "company_id": item.imported_company_id}


@router.post("/candidates/bulk-import")
def bulk_import(payload: LeadCandidateBulkImport, user: AuthUser, db: Db):
    imported = skipped = 0; errors = []
    for candidate_id in payload.candidate_ids:
        try:
            _, created = import_one(db, user, candidate_id)
            imported += int(created); skipped += int(not created)
        except HTTPException as exc:
            skipped += 1; errors.append({"candidate_id": candidate_id, "error": str(exc.detail)})
    return {"imported": imported, "skipped": skipped, "errors": errors}
