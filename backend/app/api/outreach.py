from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.config import settings
from app.db.models import (Company, CompanyAnalysis, EmailAccount, FollowUpSequence, Offer,
                           OutreachCampaign, OutreachMessage, ReplyIntent, SalesDraft, User)
from app.db.session import get_db
from app.schemas import (EmailAccountIn, MockInboundIn, OutreachCampaignIn, OutreachCampaignPatch,
                         OutreachEnrollIn, OutreachSendIn)
from app.services.common import as_dict, audit
from app.services.outreach.service import (account_view, enroll_company, receive_reply,
                                           send_approved_draft, sync_account)

router = APIRouter(prefix="/outreach", tags=["outreach"])
Db = Annotated[Session, Depends(get_db)]
AuthUser = Annotated[User, Depends(current_user)]


def _campaign(db, user, campaign_id):
    item = db.scalar(select(OutreachCampaign).where(OutreachCampaign.id == campaign_id,
        OutreachCampaign.workspace_id == user.workspace_id))
    if not item:
        raise HTTPException(404, "外联 Campaign 不存在")
    return item


def _campaign_view(db, item):
    data = as_dict(item)
    outbound = [OutreachMessage.campaign_id == item.id, OutreachMessage.direction == "outbound"]
    sent = db.scalar(select(func.count()).select_from(OutreachMessage).where(*outbound, OutreachMessage.status == "sent")) or 0
    replies = db.scalar(select(func.count()).select_from(OutreachMessage).where(OutreachMessage.campaign_id == item.id,
        OutreachMessage.direction == "inbound")) or 0
    positive = db.scalar(select(func.count()).select_from(ReplyIntent).join(OutreachMessage).where(
        OutreachMessage.campaign_id == item.id, ReplyIntent.intent.in_(["interested", "pricing", "need_more_info"]))) or 0
    unsubscribed = db.scalar(select(func.count()).select_from(ReplyIntent).join(OutreachMessage).where(
        OutreachMessage.campaign_id == item.id, ReplyIntent.intent == "unsubscribe")) or 0
    bounced = db.scalar(select(func.count()).select_from(ReplyIntent).join(OutreachMessage).where(
        OutreachMessage.campaign_id == item.id, ReplyIntent.intent == "bounce")) or 0
    failed = db.scalar(select(func.count()).select_from(OutreachMessage).where(*outbound, OutreachMessage.status == "failed")) or 0
    pending = db.scalar(select(func.count()).select_from(SalesDraft).where(SalesDraft.outreach_campaign_id == item.id,
        SalesDraft.status == "draft")) or 0
    data["metrics"] = {"pending": pending, "send_count": sent, "reply_count": replies,
        "positive_reply_count": positive, "unsubscribe_count": unsubscribed, "bounce_count": bounced,
        "failed_count": failed, "reply_rate": round(replies / sent, 4) if sent else 0,
        "positive_reply_rate": round(positive / sent, 4) if sent else 0,
        "bounce_rate": round(bounced / sent, 4) if sent else 0}
    return data


@router.get("/configuration")
def configuration(user: AuthUser):
    return {"provider": settings.outreach_provider, "daily_limit": settings.outreach_daily_limit,
            "hourly_limit": settings.outreach_hourly_limit, "approval_required": True,
            "search_configured": bool(settings.search_api_key)}


@router.get("/email-accounts")
def list_accounts(user: AuthUser, db: Db):
    return [account_view(item) for item in db.scalars(select(EmailAccount).where(
        EmailAccount.workspace_id == user.workspace_id).order_by(EmailAccount.created_at.desc())).all()]


@router.post("/email-accounts", status_code=201)
def create_account(payload: EmailAccountIn, user: AuthUser, db: Db):
    item = EmailAccount(workspace_id=user.workspace_id, **payload.model_dump())
    db.add(item); db.flush(); audit(db, user, "outreach.email_account_created", "email_account", item.id,
        {"email_address": item.email_address, "is_active": item.is_active}); db.commit()
    return account_view(item)


@router.post("/email-accounts/{account_id}/sync")
def sync_mailbox(account_id: str, user: AuthUser, db: Db):
    item = db.scalar(select(EmailAccount).where(EmailAccount.id == account_id,
        EmailAccount.workspace_id == user.workspace_id))
    if not item or not item.is_active:
        raise HTTPException(404, "启用的邮件账户不存在")
    try:
        result = sync_account(db, item)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, user, "outreach.imap_synced", "email_account", item.id, result); db.commit(); return result


@router.get("/campaigns")
def list_campaigns(user: AuthUser, db: Db):
    return [_campaign_view(db, item) for item in db.scalars(select(OutreachCampaign).where(
        OutreachCampaign.workspace_id == user.workspace_id).order_by(OutreachCampaign.created_at.desc())).all()]


@router.post("/campaigns", status_code=201)
def create_campaign(payload: OutreachCampaignIn, user: AuthUser, db: Db):
    if not db.scalar(select(Offer.id).where(Offer.id == payload.product_id, Offer.workspace_id == user.workspace_id)):
        raise HTTPException(404, "产品不存在")
    if not db.scalar(select(EmailAccount.id).where(EmailAccount.id == payload.sender_account_id,
                                                   EmailAccount.workspace_id == user.workspace_id)):
        raise HTTPException(404, "邮件账户不存在")
    item = OutreachCampaign(workspace_id=user.workspace_id, **payload.model_dump())
    if item.status == "active": item.started_at = datetime.now(timezone.utc)
    db.add(item); db.flush(); audit(db, user, "outreach.campaign_created", "outreach_campaign", item.id)
    db.commit(); return _campaign_view(db, item)


@router.patch("/campaigns/{campaign_id}")
def update_campaign(campaign_id: str, payload: OutreachCampaignPatch, user: AuthUser, db: Db):
    item = _campaign(db, user, campaign_id); changes = payload.model_dump(exclude_unset=True)
    if "followup_days" in changes:
        days = changes["followup_days"]
        if not days or days[0] != 0 or days != sorted(set(days)) or len(days) > 4 or any(x > 60 for x in days):
            raise HTTPException(422, "followup_days 必须从 0 开始、严格递增、最多 4 个且不超过 60 天")
    for key, value in changes.items(): setattr(item, key, value)
    if changes.get("status") == "active" and not item.started_at: item.started_at = datetime.now(timezone.utc)
    if changes.get("status") == "paused": item.paused_at = datetime.now(timezone.utc)
    audit(db, user, "outreach.campaign_updated", "outreach_campaign", item.id, changes)
    db.commit(); return _campaign_view(db, item)


@router.post("/campaigns/{campaign_id}/enroll", status_code=201)
def enroll(campaign_id: str, payload: OutreachEnrollIn, user: AuthUser, db: Db):
    campaign = _campaign(db, user, campaign_id)
    company = db.scalar(select(Company).where(Company.id == payload.company_id,
        Company.workspace_id == user.workspace_id))
    if not company: raise HTTPException(404, "企业不存在")
    try:
        sequence, draft = enroll_company(db, campaign, company, str(payload.recipient_email), payload.manual_override)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, user, "outreach.company_enrolled", "follow_up_sequence", sequence.id,
          {"company_id": company.id, "manual_override": payload.manual_override})
    db.commit(); return {"sequence": as_dict(sequence), "draft": as_dict(draft)}


@router.get("/approval-queue")
def approval_queue(user: AuthUser, db: Db):
    drafts = db.scalars(select(SalesDraft).join(Company).where(Company.workspace_id == user.workspace_id,
        SalesDraft.outreach_campaign_id.is_not(None), SalesDraft.status.in_(["draft", "rejected", "approved"]))
        .order_by(SalesDraft.created_at.desc())).all()
    rows = []
    for draft in drafts:
        company = db.get(Company, draft.company_id)
        analysis = db.scalar(select(CompanyAnalysis).where(CompanyAnalysis.company_id == company.id,
            CompanyAnalysis.status == "succeeded").order_by(CompanyAnalysis.created_at.desc()))
        rows.append({**as_dict(draft), "company_name": company.name, "lead_score": analysis.score if analysis else None,
                     "recommended_product": analysis.recommended_offer if analysis else None,
                     "evidence": analysis.evidence_json if analysis else []})
    return rows


@router.post("/drafts/{draft_id}/send")
def send_draft(draft_id: str, payload: OutreachSendIn, user: AuthUser, db: Db):
    draft = db.scalar(select(SalesDraft).join(Company).where(SalesDraft.id == draft_id,
        Company.workspace_id == user.workspace_id))
    if not draft: raise HTTPException(404, "草稿不存在")
    try:
        message, created = send_approved_draft(db, draft.id, payload.idempotency_key, user.id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, "邮件 Provider 发送失败") from exc
    return {"message": as_dict(message), "created": created}


@router.get("/messages")
def list_messages(user: AuthUser, db: Db, direction: str | None = Query(default=None, pattern="^(inbound|outbound)$")):
    stmt = select(OutreachMessage).where(OutreachMessage.workspace_id == user.workspace_id)
    if direction: stmt = stmt.where(OutreachMessage.direction == direction)
    rows = []
    for message in db.scalars(stmt.order_by(OutreachMessage.created_at.desc())).all():
        intent = db.scalar(select(ReplyIntent).where(ReplyIntent.message_id == message.id))
        rows.append({**as_dict(message), "intent": as_dict(intent) if intent else None})
    return rows


@router.post("/mock-inbound", status_code=201)
def mock_inbound(payload: MockInboundIn, user: AuthUser, db: Db):
    if settings.outreach_provider != "mock" or settings.app_env == "production":
        raise HTTPException(404, "接口不存在")
    outbound = db.scalar(select(OutreachMessage).where(OutreachMessage.id == payload.outbound_message_id,
        OutreachMessage.workspace_id == user.workspace_id, OutreachMessage.direction == "outbound"))
    if not outbound: raise HTTPException(404, "Outbound 消息不存在")
    message, created = receive_reply(db, outbound, str(payload.sender_email), payload.subject, payload.body,
        f"<mock-inbound-{payload.outbound_message_id}@local>", user_id=user.id)
    return {"message": as_dict(message), "created": created}


@router.get("/companies/{company_id}/timeline")
def company_timeline(company_id: str, user: AuthUser, db: Db):
    company = db.scalar(select(Company).where(Company.id == company_id, Company.workspace_id == user.workspace_id))
    if not company: raise HTTPException(404, "企业不存在")
    messages = db.scalars(select(OutreachMessage).where(OutreachMessage.company_id == company.id)
        .order_by(OutreachMessage.created_at.desc())).all()
    sequences = db.scalars(select(FollowUpSequence).where(FollowUpSequence.company_id == company.id)
        .order_by(FollowUpSequence.created_at.desc())).all()
    return {"contact_status": company.contact_status, "messages": [as_dict(x) for x in messages],
            "sequences": [as_dict(x) for x in sequences]}
