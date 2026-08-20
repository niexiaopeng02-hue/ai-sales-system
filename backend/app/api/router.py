import csv
import io
from datetime import datetime, timezone
from typing import Annotated
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.deps import current_user
from app.core.config import settings
from app.core.security import create_token, verify_password
from app.db.models import (AuditLog, Campaign, CampaignLead, Company, CompanyAnalysis, CompanySource,
    ConsentRecord, Contact, ContactPoint, FollowUpTask, Interaction, Job, LeadCandidate, Offer,
    OutreachMessage, ReplyIntent, SalesDraft, SuppressionEntry, User, Workspace)
from app.db.session import get_db
from app.schemas import (AnalysisRequest, CampaignIn, CampaignLeadIn, CompanyIn, CompanyPatch, ConsentIn,
    ContactIn, ContactPointIn, DecisionRequest, DraftEdit, DraftRequest, FollowUpIn, FollowUpPatch,
    InteractionIn, LoginRequest, OfferIn, OutreachSendIn, SuppressionIn, TokenResponse, UserOut)
from app.services.common import as_dict, audit, normalize_company_name, workspace_company
from app.services.outreach.service import send_approved_draft

router = APIRouter()
Db = Annotated[Session, Depends(get_db)]
AuthUser = Annotated[User, Depends(current_user)]

def page_result(db, stmt, page: int, page_size: int):
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    items = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [as_dict(x) for x in items], "total": total, "page": page, "page_size": page_size}

@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Db):
    user = db.scalar(select(User).where(func.lower(User.email) == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash) or not user.is_active:
        raise HTTPException(401, "邮箱或密码错误")
    audit(db, user, "user.login", "user", user.id, {"email": user.email})
    db.commit()
    return TokenResponse(access_token=create_token(user.id))

@router.get("/auth/me", response_model=UserOut)
def me(user: AuthUser):
    return user

@router.get("/workspaces/current")
def current_workspace(user: AuthUser, db: Db):
    return as_dict(db.get(Workspace, user.workspace_id))

@router.get("/dashboard")
def dashboard(user: AuthUser, db: Db):
    companies = select(Company).where(Company.workspace_id == user.workspace_id, Company.archived.is_(False)).subquery()
    total = db.scalar(select(func.count()).select_from(companies)) or 0
    analyzed_ids = select(CompanyAnalysis.company_id).where(CompanyAnalysis.status == "succeeded").distinct()
    pending_analysis = db.scalar(select(func.count()).select_from(companies).where(companies.c.id.not_in(analyzed_ids))) or 0
    high_score = db.scalar(select(func.count(func.distinct(CompanyAnalysis.company_id))).join(Company).where(Company.workspace_id == user.workspace_id, CompanyAnalysis.score >= 80)) or 0
    pending_drafts = db.scalar(select(func.count()).select_from(SalesDraft).join(Company).where(Company.workspace_id == user.workspace_id, SalesDraft.status == "draft")) or 0
    today = datetime.now(timezone.utc).date()
    tasks = db.scalars(select(FollowUpTask).join(Company).where(Company.workspace_id == user.workspace_id, FollowUpTask.status == "pending")).all()
    today_tasks = sum(1 for task in tasks if task.scheduled_at.date() == today)
    crm_rows = db.execute(select(Company.crm_status, func.count()).where(Company.workspace_id == user.workspace_id, Company.archived.is_(False)).group_by(Company.crm_status)).all()
    candidates = db.scalars(select(LeadCandidate).where(
        LeadCandidate.workspace_id == user.workspace_id, LeadCandidate.source_type != "mock")).all()
    funnel = {
        "discovered_today": sum(1 for x in candidates if x.created_at.date() == today),
        "pending_research": sum(1 for x in candidates if x.research_status in {"pending", "running"}),
        "qualified": sum(1 for x in candidates if x.status == "qualified" and x.researched_at and x.researched_at.date() == today),
        "high_value": sum(1 for x in candidates if (x.overall_score or 0) >= 80 and x.researched_at and x.researched_at.date() == today),
        "imported": sum(1 for x in candidates if x.status == "imported" and x.imported_at and x.imported_at.date() == today),
        "researched": sum(1 for x in candidates if x.research_status == "completed" and x.researched_at and x.researched_at.date() == today),
        "research_failed": sum(1 for x in candidates if x.status == "error" and x.updated_at.date() == today),
    }
    messages = db.scalars(select(OutreachMessage).where(OutreachMessage.workspace_id == user.workspace_id)).all()
    today_messages = [x for x in messages if ((x.sent_at or x.received_at or x.created_at).date() == today)]
    inbound_ids = [x.id for x in today_messages if x.direction == "inbound"]
    intents = db.scalars(select(ReplyIntent).where(ReplyIntent.message_id.in_(inbound_ids))).all() if inbound_ids else []
    outreach = {"sent": sum(1 for x in today_messages if x.direction == "outbound" and x.status == "sent"),
        "replies": len(inbound_ids), "positive_replies": sum(1 for x in intents if x.intent in {"interested", "pricing", "need_more_info"}),
        "pending_approval": db.scalar(select(func.count()).select_from(SalesDraft).join(Company).where(
            Company.workspace_id == user.workspace_id, SalesDraft.outreach_campaign_id.is_not(None), SalesDraft.status == "draft")) or 0}
    return {"company_total": total, "pending_analysis": pending_analysis, "high_score": high_score,
            "pending_drafts": pending_drafts, "today_follow_ups": today_tasks,
            "crm_counts": dict(crm_rows), "lead_discovery": funnel, "outreach": outreach}

@router.get("/companies")
def list_companies(user: AuthUser, db: Db, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), keyword: str | None = None, industry: str | None = None, region: str | None = None, crm_status: str | None = None, min_score: int | None = Query(None, ge=0, le=100)):
    stmt = select(Company).where(Company.workspace_id == user.workspace_id, Company.archived.is_(False)).order_by(Company.created_at.desc())
    if keyword: stmt = stmt.where(or_(Company.name.ilike(f"%{keyword}%"), Company.description.ilike(f"%{keyword}%")))
    if industry: stmt = stmt.where(Company.industry == industry)
    if region: stmt = stmt.where(Company.region == region)
    if crm_status: stmt = stmt.where(Company.crm_status == crm_status)
    if min_score is not None:
        stmt = stmt.where(Company.id.in_(select(CompanyAnalysis.company_id).where(CompanyAnalysis.score >= min_score)))
    result = page_result(db, stmt, page, page_size)
    latest = {}
    if result["items"]:
        ids = [x["id"] for x in result["items"]]
        analyses = db.scalars(select(CompanyAnalysis).where(CompanyAnalysis.company_id.in_(ids), CompanyAnalysis.status == "succeeded").order_by(CompanyAnalysis.created_at.desc())).all()
        for analysis in analyses: latest.setdefault(analysis.company_id, analysis.score)
    for item in result["items"]: item["latest_score"] = latest.get(item["id"])
    return result

@router.post("/companies", status_code=201)
def create_company(payload: CompanyIn, user: AuthUser, db: Db):
    company = Company(workspace_id=user.workspace_id, normalized_name=normalize_company_name(payload.name), **payload.model_dump())
    db.add(company)
    try: db.flush()
    except IntegrityError as exc:
        db.rollback(); raise HTTPException(409, "该工作空间已存在明显重复的企业") from exc
    db.add(CompanySource(company_id=company.id, source_type="manual"))
    audit(db, user, "company.created", "company", company.id, {"name": company.name})
    db.commit(); db.refresh(company)
    return as_dict(company)

@router.get("/companies/{company_id}")
def get_company(company_id: str, user: AuthUser, db: Db):
    company = workspace_company(db, user, company_id)
    data = as_dict(company)
    data["sources"] = [as_dict(x) for x in db.scalars(select(CompanySource).where(CompanySource.company_id == company.id)).all()]
    data["contacts"] = [as_dict(x) for x in db.scalars(select(Contact).where(Contact.company_id == company.id)).all()]
    data["contact_points"] = [as_dict(x) for x in db.scalars(select(ContactPoint).where(ContactPoint.company_id == company.id)).all()]
    return data

@router.patch("/companies/{company_id}")
def update_company(company_id: str, payload: CompanyPatch, user: AuthUser, db: Db):
    company = workspace_company(db, user, company_id)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes: changes["normalized_name"] = normalize_company_name(changes["name"])
    for key, value in changes.items(): setattr(company, key, value)
    audit(db, user, "company.updated", "company", company.id, changes)
    try: db.commit()
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "企业名称与现有记录重复") from exc
    return as_dict(company)

@router.delete("/companies/{company_id}", status_code=204)
def archive_company(company_id: str, user: AuthUser, db: Db):
    company = workspace_company(db, user, company_id); company.archived = True; company.crm_status = "archived"
    audit(db, user, "company.archived", "company", company.id); db.commit()

def parse_upload(file: UploadFile, content: bytes) -> list[dict]:
    if len(content) > settings.max_upload_mb * 1024 * 1024: raise HTTPException(413, "文件超过大小限制")
    name = (file.filename or "").lower()
    if name.endswith(".csv"):
        text = content.decode("utf-8-sig"); return list(csv.DictReader(io.StringIO(text)))
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
        rows = list(ws.iter_rows(values_only=True)); headers = [str(x or "") for x in rows[0]] if rows else []
        return [dict(zip(headers, row)) for row in rows[1:]]
    raise HTTPException(415, "仅支持 CSV 或 XLSX 文件")

@router.post("/imports/preview")
async def preview_import(user: AuthUser, file: UploadFile = File(...)):
    rows = parse_upload(file, await file.read())
    required = {"name"}
    errors = []
    for i, row in enumerate(rows[:100], 2):
        if not str(row.get("name") or "").strip(): errors.append({"row": i, "error": "缺少企业名称"})
    return {"rows": rows[:20], "total": len(rows), "errors": errors, "valid": not errors and bool(rows), "required_columns": list(required)}

@router.post("/imports/companies")
async def import_companies(user: AuthUser, db: Db, file: UploadFile = File(...)):
    rows = parse_upload(file, await file.read()); success = duplicate = failed = 0; errors = []
    existing = set(db.scalars(select(Company.normalized_name).where(Company.workspace_id == user.workspace_id)).all())
    for i, row in enumerate(rows, 2):
        name = str(row.get("name") or "").strip(); normalized = normalize_company_name(name)
        if not name: failed += 1; errors.append({"row": i, "error": "缺少企业名称"}); continue
        if normalized in existing: duplicate += 1; continue
        company = Company(workspace_id=user.workspace_id, name=name, normalized_name=normalized, industry=row.get("industry") or None, region=row.get("region") or None, employee_range=row.get("employee_range") or None, website=row.get("website") or None, description=row.get("description") or None, crm_status=row.get("crm_status") or "prospect", owner_user_id=user.id)
        db.add(company); db.flush(); db.add(CompanySource(company_id=company.id, source_type="import")); existing.add(normalized); success += 1
    audit(db, user, "company.imported", "import", None, {"success": success, "duplicate": duplicate, "failed": failed}); db.commit()
    return {"success": success, "duplicate": duplicate, "failed": failed, "errors": errors}

@router.get("/imports/template")
def import_template(user: AuthUser):
    content = "name,industry,region,employee_range,website,description,crm_status\n示例虚构企业,设备制造,华东,50-99,https://example.invalid,仅用于导入格式说明,prospect\n"
    return Response(content=content.encode("utf-8-sig"), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=company-import-template.csv"})

@router.get("/contacts")
def list_contacts(user: AuthUser, db: Db, company_id: str | None = None):
    stmt = select(Contact).join(Company).where(Company.workspace_id == user.workspace_id)
    if company_id: stmt = stmt.where(Contact.company_id == company_id)
    return [as_dict(x) for x in db.scalars(stmt.order_by(Contact.created_at.desc())).all()]

@router.post("/contacts", status_code=201)
def create_contact(payload: ContactIn, user: AuthUser, db: Db):
    workspace_company(db, user, payload.company_id); item = Contact(**payload.model_dump()); db.add(item); db.flush(); audit(db, user, "contact.created", "contact", item.id); db.commit(); return as_dict(item)

@router.get("/contact-points")
def list_contact_points(user: AuthUser, db: Db, company_id: str | None = None):
    stmt = select(ContactPoint).join(Company).where(Company.workspace_id == user.workspace_id)
    if company_id: stmt = stmt.where(ContactPoint.company_id == company_id)
    return [as_dict(x) for x in db.scalars(stmt.order_by(ContactPoint.created_at.desc())).all()]

@router.post("/contact-points", status_code=201)
def create_contact_point(payload: ContactPointIn, user: AuthUser, db: Db):
    workspace_company(db, user, payload.company_id); item = ContactPoint(**payload.model_dump()); db.add(item); db.flush(); audit(db, user, "contact_point.created", "contact_point", item.id, {"source_url": item.source_url, "verification_status": item.verification_status}); db.commit(); return as_dict(item)

@router.get("/offers")
def list_offers(user: AuthUser, db: Db):
    return [as_dict(x) for x in db.scalars(select(Offer).where(Offer.workspace_id == user.workspace_id).order_by(Offer.created_at.desc())).all()]

@router.post("/offers", status_code=201)
def create_offer(payload: OfferIn, user: AuthUser, db: Db):
    item = Offer(workspace_id=user.workspace_id, **payload.model_dump()); db.add(item); db.flush(); audit(db, user, "offer.created", "offer", item.id); db.commit(); return as_dict(item)

@router.patch("/offers/{offer_id}")
def update_offer(offer_id: str, payload: OfferIn, user: AuthUser, db: Db):
    item = db.scalar(select(Offer).where(Offer.id == offer_id, Offer.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "产品不存在")
    for k, v in payload.model_dump().items(): setattr(item, k, v)
    audit(db, user, "offer.updated", "offer", item.id); db.commit(); return as_dict(item)

@router.delete("/offers/{offer_id}", status_code=204)
def delete_offer(offer_id: str, user: AuthUser, db: Db):
    item = db.scalar(select(Offer).where(Offer.id == offer_id, Offer.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "产品不存在")
    db.delete(item); audit(db, user, "offer.deleted", "offer", offer_id); db.commit()

def queue_job(db, user, job_type: str, entity_type: str, entity_id: str, payload: dict, idempotency_key: str | None):
    key = f"{user.workspace_id}:{job_type}:{idempotency_key}" if idempotency_key else None
    if key:
        existing = db.scalar(select(Job).where(Job.idempotency_key == key))
        if existing: return existing, False
    job = Job(workspace_id=user.workspace_id, job_type=job_type, entity_type=entity_type, entity_id=entity_id, input_json=payload, idempotency_key=key)
    db.add(job); db.flush(); audit(db, user, f"{job_type}.requested", entity_type, entity_id, {"job_id": job.id}); db.commit()
    try:
        from app.workers.tasks import execute_job
        execute_job.delay(job.id)
    except Exception:
        pass
    return job, True

@router.post("/analyses", status_code=202)
def request_analysis(payload: AnalysisRequest, user: AuthUser, db: Db):
    workspace_company(db, user, payload.company_id)
    job, created = queue_job(db, user, "company_analysis", "company", payload.company_id, payload.model_dump(exclude={"idempotency_key"}), payload.idempotency_key)
    return {**as_dict(job), "created": created}

@router.get("/analyses")
def list_analyses(user: AuthUser, db: Db, company_id: str | None = None):
    stmt = select(CompanyAnalysis).join(Company).where(Company.workspace_id == user.workspace_id)
    if company_id: stmt = stmt.where(CompanyAnalysis.company_id == company_id)
    return [as_dict(x) for x in db.scalars(stmt.order_by(CompanyAnalysis.created_at.desc())).all()]

@router.post("/sales-drafts/generate", status_code=202)
def request_draft(payload: DraftRequest, user: AuthUser, db: Db):
    workspace_company(db, user, payload.company_id)
    offer = db.scalar(select(Offer).where(Offer.id == payload.offer_id, Offer.workspace_id == user.workspace_id))
    if not offer: raise HTTPException(404, "产品不存在")
    job, created = queue_job(db, user, "sales_draft", "company", payload.company_id, payload.model_dump(exclude={"idempotency_key"}), payload.idempotency_key)
    return {**as_dict(job), "created": created}

@router.get("/sales-drafts")
def list_drafts(user: AuthUser, db: Db, status: str | None = None):
    stmt = select(SalesDraft).join(Company).where(Company.workspace_id == user.workspace_id)
    if status: stmt = stmt.where(SalesDraft.status == status)
    return [as_dict(x) for x in db.scalars(stmt.order_by(SalesDraft.created_at.desc())).all()]

@router.patch("/sales-drafts/{draft_id}")
def edit_draft(draft_id: str, payload: DraftEdit, user: AuthUser, db: Db):
    item = db.scalar(select(SalesDraft).join(Company).where(SalesDraft.id == draft_id, Company.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "草稿不存在")
    if item.status not in {"draft", "rejected"}: raise HTTPException(409, "仅草稿或已拒绝内容可修改")
    item.subject = payload.subject; item.content = payload.content; item.status = "draft"
    audit(db, user, "sales_draft.edited", "sales_draft", item.id); db.commit(); return as_dict(item)

@router.post("/sales-drafts/{draft_id}/decision")
def decide_draft(draft_id: str, payload: DecisionRequest, user: AuthUser, db: Db):
    item = db.scalar(
        select(SalesDraft)
        .join(Company)
        .where(SalesDraft.id == draft_id, Company.workspace_id == user.workspace_id)
        .with_for_update()
    )
    if not item: raise HTTPException(404, "草稿不存在")
    allowed_transitions = {
        "draft": {"approved", "rejected"},
        "rejected": {"approved"},
    }
    if payload.decision not in allowed_transitions.get(item.status, set()):
        raise HTTPException(409, f"非法草稿状态转换：{item.status} → {payload.decision}")
    item.status = payload.decision
    if payload.decision == "approved":
        item.approved_by = user.id
        item.approved_at = datetime.now(timezone.utc)
    else:
        item.approved_by = None
        item.approved_at = None
    audit(db, user, f"sales_draft.{payload.decision}", "sales_draft", item.id); db.commit(); return as_dict(item)

@router.post("/sales-drafts/{draft_id}/send")
def send_sales_draft(draft_id: str, payload: OutreachSendIn, user: AuthUser, db: Db):
    item = db.scalar(select(SalesDraft).join(Company).where(SalesDraft.id == draft_id, Company.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "草稿不存在")
    try:
        message, created = send_approved_draft(db, item.id, payload.idempotency_key, user.id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, "邮件 Provider 发送失败") from exc
    return {"message": as_dict(message), "created": created}

@router.get("/campaigns")
def list_campaigns(user: AuthUser, db: Db):
    return [as_dict(x) for x in db.scalars(select(Campaign).where(Campaign.workspace_id == user.workspace_id).order_by(Campaign.created_at.desc())).all()]

@router.post("/campaigns", status_code=201)
def create_campaign(payload: CampaignIn, user: AuthUser, db: Db):
    offer = db.scalar(select(Offer).where(Offer.id == payload.offer_id, Offer.workspace_id == user.workspace_id))
    if not offer: raise HTTPException(404, "产品不存在")
    item = Campaign(workspace_id=user.workspace_id, **payload.model_dump()); db.add(item); db.flush(); audit(db, user, "campaign.created", "campaign", item.id); db.commit(); return as_dict(item)

@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: str, user: AuthUser, db: Db):
    item = db.scalar(select(Campaign).where(Campaign.id == campaign_id, Campaign.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "营销活动不存在")
    data = as_dict(item); data["leads"] = [as_dict(x) for x in db.scalars(select(CampaignLead).where(CampaignLead.campaign_id == item.id)).all()]; return data

@router.post("/campaigns/{campaign_id}/leads", status_code=201)
def add_campaign_lead(campaign_id: str, payload: CampaignLeadIn, user: AuthUser, db: Db):
    campaign = db.scalar(select(Campaign).where(Campaign.id == campaign_id, Campaign.workspace_id == user.workspace_id))
    if not campaign: raise HTTPException(404, "营销活动不存在")
    workspace_company(db, user, payload.company_id)
    item = CampaignLead(campaign_id=campaign_id, **payload.model_dump())
    db.add(item)
    try: db.flush()
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "企业已在该活动中") from exc
    audit(db, user, "campaign_lead.created", "campaign_lead", item.id); db.commit(); return as_dict(item)

@router.get("/campaign-leads")
def list_campaign_leads(user: AuthUser, db: Db, campaign_id: str | None = None):
    stmt = select(CampaignLead).join(Campaign).where(Campaign.workspace_id == user.workspace_id)
    if campaign_id: stmt = stmt.where(CampaignLead.campaign_id == campaign_id)
    return [as_dict(x) for x in db.scalars(stmt.order_by(CampaignLead.created_at.desc())).all()]

@router.patch("/campaign-leads/{lead_id}")
def update_campaign_lead(lead_id: str, user: AuthUser, db: Db, lead_status: str, priority: int | None = None):
    allowed = {"discovered", "enriched", "analyzed", "qualified", "draft_created", "review_required", "approved", "contacted", "replied", "meeting", "won", "lost", "do_not_contact"}
    if lead_status not in allowed: raise HTTPException(422, "无效的线索状态")
    item = db.scalar(select(CampaignLead).join(Campaign).where(CampaignLead.id == lead_id, Campaign.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "活动线索不存在")
    item.lead_status = lead_status
    if priority is not None: item.priority = max(0, min(priority, 100))
    audit(db, user, "campaign_lead.updated", "campaign_lead", item.id, {"lead_status": lead_status}); db.commit(); return as_dict(item)

@router.post("/interactions", status_code=201)
def create_interaction(payload: InteractionIn, user: AuthUser, db: Db):
    workspace_company(db, user, payload.company_id); data = payload.model_dump(); data["occurred_at"] = data["occurred_at"] or datetime.now(timezone.utc)
    item = Interaction(created_by=user.id, **data); db.add(item); db.flush(); audit(db, user, "interaction.created", "interaction", item.id); db.commit(); return as_dict(item)

@router.get("/interactions")
def list_interactions(user: AuthUser, db: Db, company_id: str | None = None):
    stmt = select(Interaction).join(Company).where(Company.workspace_id == user.workspace_id)
    if company_id: stmt = stmt.where(Interaction.company_id == company_id)
    return [as_dict(x) for x in db.scalars(stmt.order_by(Interaction.occurred_at.desc())).all()]

@router.post("/follow-up-tasks", status_code=201)
def create_follow_up(payload: FollowUpIn, user: AuthUser, db: Db):
    workspace_company(db, user, payload.company_id); item = FollowUpTask(**payload.model_dump()); db.add(item); db.flush(); audit(db, user, "follow_up.created", "follow_up_task", item.id); db.commit(); return as_dict(item)

@router.get("/follow-up-tasks")
def list_follow_ups(user: AuthUser, db: Db, status: str | None = None):
    stmt = select(FollowUpTask).join(Company).where(Company.workspace_id == user.workspace_id)
    if status: stmt = stmt.where(FollowUpTask.status == status)
    return [as_dict(x) for x in db.scalars(stmt.order_by(FollowUpTask.scheduled_at)).all()]

@router.patch("/follow-up-tasks/{task_id}")
def update_follow_up(task_id: str, payload: FollowUpPatch, user: AuthUser, db: Db):
    item = db.scalar(select(FollowUpTask).join(Company).where(FollowUpTask.id == task_id, Company.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "跟进任务不存在")
    changes = payload.model_dump(exclude_unset=True)
    for k, v in changes.items(): setattr(item, k, v)
    if changes.get("status") == "completed": item.completed_at = datetime.now(timezone.utc)
    audit(db, user, "follow_up.updated", "follow_up_task", item.id, changes); db.commit(); return as_dict(item)

@router.post("/consents", status_code=201)
def create_consent(payload: ConsentIn, user: AuthUser, db: Db):
    point = db.scalar(select(ContactPoint).join(Company).where(ContactPoint.id == payload.contact_point_id, Company.workspace_id == user.workspace_id))
    if not point: raise HTTPException(404, "联系方式不存在")
    data = payload.model_dump(); data["occurred_at"] = data["occurred_at"] or datetime.now(timezone.utc)
    item = ConsentRecord(**data); point.consent_status = payload.status; point.consent_at = data["occurred_at"]
    db.add(item); db.flush(); audit(db, user, "consent.updated", "contact_point", point.id, {"status": payload.status, "source": payload.source}); db.commit(); return as_dict(item)

@router.get("/consents")
def list_consents(user: AuthUser, db: Db):
    stmt = select(ConsentRecord).join(ContactPoint).join(Company).where(Company.workspace_id == user.workspace_id)
    return [as_dict(x) for x in db.scalars(stmt.order_by(ConsentRecord.created_at.desc())).all()]

@router.get("/suppressions")
def list_suppressions(user: AuthUser, db: Db):
    return [as_dict(x) for x in db.scalars(select(SuppressionEntry).where(SuppressionEntry.workspace_id == user.workspace_id).order_by(SuppressionEntry.created_at.desc())).all()]

@router.post("/suppressions", status_code=201)
def create_suppression(payload: SuppressionIn, user: AuthUser, db: Db):
    item = SuppressionEntry(workspace_id=user.workspace_id, contact_type=payload.contact_type, contact_value=payload.contact_value.strip().lower(), reason=payload.reason); db.add(item)
    try: db.flush()
    except IntegrityError as exc: db.rollback(); raise HTTPException(409, "该联系方式已在禁止联系名单中") from exc
    audit(db, user, "suppression.created", "suppression", item.id, {"contact_type": item.contact_type, "contact_value": item.contact_value}); db.commit(); return as_dict(item)

@router.delete("/suppressions/{entry_id}", status_code=204)
def delete_suppression(entry_id: str, user: AuthUser, db: Db):
    item = db.scalar(select(SuppressionEntry).where(SuppressionEntry.id == entry_id, SuppressionEntry.workspace_id == user.workspace_id))
    if not item: raise HTTPException(404, "禁止联系记录不存在")
    details = {"contact_type": item.contact_type, "contact_value": item.contact_value, "explicit_removal": True}
    db.delete(item); audit(db, user, "suppression.removed", "suppression", entry_id, details); db.commit()

@router.get("/jobs")
def list_jobs(user: AuthUser, db: Db, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), status: str | None = None):
    stmt = select(Job).where(Job.workspace_id == user.workspace_id).order_by(Job.created_at.desc())
    if status: stmt = stmt.where(Job.status == status)
    return page_result(db, stmt, page, page_size)

@router.get("/jobs/{job_id}")
def get_job(job_id: str, user: AuthUser, db: Db):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.workspace_id == user.workspace_id))
    if not job: raise HTTPException(404, "任务不存在")
    return as_dict(job)

@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, user: AuthUser, db: Db):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.workspace_id == user.workspace_id))
    if not job: raise HTTPException(404, "任务不存在")
    if job.status not in {"queued"}: raise HTTPException(409, "仅排队中的任务可取消")
    job.status = "cancelled"; audit(db, user, "job.cancelled", "job", job.id); db.commit(); return as_dict(job)

@router.get("/audit-logs")
def list_audit_logs(user: AuthUser, db: Db, page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=100), action: str | None = None):
    stmt = select(AuditLog).where(AuditLog.workspace_id == user.workspace_id).order_by(AuditLog.created_at.desc())
    if action: stmt = stmt.where(AuditLog.action == action)
    return page_result(db, stmt, page, page_size)
