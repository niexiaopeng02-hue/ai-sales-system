import os
from datetime import datetime, timedelta, timezone
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.models import (AuditLog, Company, CompanyAnalysis, CompanySource, ContactPoint, EmailAccount,
                           FollowUpSequence, Offer, OutreachCampaign, OutreachMessage, ReplyIntent,
                           SalesDraft, SuppressionEntry)
from app.integrations.ai import get_ai_provider
from app.services.common import as_dict
from app.services.outreach.email import get_email_sender
from app.services.outreach.email.imap_provider import fetch_inbox
from app.services.outreach.intents import classify_reply

BLOCKED_CONTACT_STATUSES = {"unsubscribed", "invalid", "not_interested"}


def _audit(db, workspace_id, action, entity_type, entity_id, details=None, user_id=None):
    db.add(AuditLog(workspace_id=workspace_id, user_id=user_id, action=action,
                    entity_type=entity_type, entity_id=entity_id, details_json=details or {}))


def _email(value):
    return str(TypeAdapter(EmailStr).validate_python(value)).lower()


def account_view(account):
    data = as_dict(account)
    data.pop("smtp_password_env_key", None); data.pop("imap_password_env_key", None)
    data["smtp_secret_configured"] = bool(os.getenv(account.smtp_password_env_key))
    data["imap_secret_configured"] = bool(os.getenv(account.imap_password_env_key))
    return data


def _suppressed(db, workspace_id, recipient, domain):
    return db.scalar(select(SuppressionEntry.id).where(
        SuppressionEntry.workspace_id == workspace_id,
        or_(func.lower(SuppressionEntry.contact_value) == recipient, func.lower(SuppressionEntry.contact_value) == domain)))


def enroll_company(db, campaign, company, recipient_email, manual_override=False):
    recipient = _email(recipient_email); domain = recipient.rsplit("@", 1)[-1]
    if campaign.status != "active":
        raise ValueError("外联 Campaign 必须处于 active 状态")
    if company.contact_status in BLOCKED_CONTACT_STATUSES or company.crm_status == "do_not_contact":
        raise ValueError("企业当前联系状态禁止外联")
    if _suppressed(db, campaign.workspace_id, recipient, domain):
        raise ValueError("收件人或域名在禁止联系名单中")
    duplicate = db.scalar(select(FollowUpSequence).where(
        FollowUpSequence.workspace_id == campaign.workspace_id,
        FollowUpSequence.status.in_(["awaiting_approval", "active"]),
        or_(FollowUpSequence.recipient_email == recipient, FollowUpSequence.domain == domain)))
    if duplicate:
        raise ValueError("同一收件人或 domain 已存在活跃外联序列")
    point = db.scalar(select(ContactPoint).where(ContactPoint.company_id == company.id,
        ContactPoint.type == "email", func.lower(ContactPoint.value) == recipient,
        ContactPoint.is_public_business.is_(True)))
    latest = db.scalar(select(CompanyAnalysis).where(CompanyAnalysis.company_id == company.id,
        CompanyAnalysis.status == "succeeded").order_by(CompanyAnalysis.created_at.desc()))
    if not manual_override:
        if not point:
            raise ValueError("默认队列只允许官网公开商务邮箱")
        if not latest or (latest.score or 0) < campaign.min_lead_score:
            raise ValueError(f"默认队列要求 Lead Score >= {campaign.min_lead_score}")
        if campaign.allowed_industries and company.industry not in campaign.allowed_industries:
            raise ValueError("企业行业不在 Campaign 允许范围")
        if not latest.recommended_offer_id:
            raise ValueError("企业尚无产品匹配")
    offer = db.get(Offer, campaign.product_id)
    sources = db.scalars(select(CompanySource).where(CompanySource.company_id == company.id)).all()
    provider = get_ai_provider()
    result = provider.generate_sales_content({
        "company": as_dict(company), "offer": as_dict(offer), "analysis": as_dict(latest) if latest else None,
        "sources": [{"type": item.source_type, "url": item.source_url, "content": item.raw_content} for item in sources],
        "previous_contacts": [], "channel": "email", "outreach": True,
    })
    unsubscribe = settings.outreach_unsubscribe_cn
    parts = [result.opening, result.pain_point, result.solution, result.cta]
    content = "\n\n".join(x.strip() for x in parts if x) or result.content.strip()
    content = f"{content}\n\n{unsubscribe}"
    sequence = FollowUpSequence(workspace_id=campaign.workspace_id, campaign_id=campaign.id,
        company_id=company.id, recipient_email=recipient, domain=domain, status="awaiting_approval")
    db.add(sequence); db.flush()
    draft = SalesDraft(company_id=company.id, offer_id=campaign.product_id, channel="email",
        subject=result.subject or f"关于{company.name}的一个具体建议", content=content,
        prompt_version="outreach-initial-v1", model=provider.model, status="draft",
        outreach_campaign_id=campaign.id, follow_up_sequence_id=sequence.id, follow_up_step=0)
    db.add(draft); db.flush()
    _audit(db, campaign.workspace_id, "outreach.sequence_created", "follow_up_sequence", sequence.id,
           {"campaign_id": campaign.id, "company_id": company.id})
    return sequence, draft


def _check_send_limits(db, campaign, company_id):
    now = datetime.now(timezone.utc); day = now - timedelta(days=1); hour = now - timedelta(hours=1)
    base = [OutreachMessage.workspace_id == campaign.workspace_id,
            OutreachMessage.direction == "outbound", OutreachMessage.status == "sent"]
    daily = db.scalar(select(func.count()).select_from(OutreachMessage).where(*base, OutreachMessage.sent_at >= day)) or 0
    hourly = db.scalar(select(func.count()).select_from(OutreachMessage).where(*base, OutreachMessage.sent_at >= hour)) or 0
    company = db.scalar(select(func.count()).select_from(OutreachMessage).where(
        *base, OutreachMessage.company_id == company_id, OutreachMessage.sent_at >= day)) or 0
    if daily >= min(campaign.daily_send_limit, settings.outreach_daily_limit):
        raise ValueError("已达到当日发送上限")
    if hourly >= settings.outreach_hourly_limit:
        raise ValueError("已达到每小时发送上限")
    if company >= settings.outreach_company_24h_limit:
        raise ValueError("同一企业 24 小时发送上限为 1 封")


def send_approved_draft(db, draft_id, idempotency_key, user_id=None):
    draft = db.scalar(select(SalesDraft).where(SalesDraft.id == draft_id).with_for_update())
    if not draft or not draft.outreach_campaign_id or not draft.follow_up_sequence_id:
        raise ValueError("外联草稿不存在")
    existing = db.scalar(select(OutreachMessage).where(OutreachMessage.workspace_id == db.get(Company, draft.company_id).workspace_id,
        or_(OutreachMessage.idempotency_key == idempotency_key,
            (OutreachMessage.draft_id == draft.id) & (OutreachMessage.direction == "outbound"))))
    if existing:
        return existing, False
    if draft.status != "approved":
        raise ValueError("只有 approved 草稿可以发送")
    company = db.get(Company, draft.company_id); campaign = db.get(OutreachCampaign, draft.outreach_campaign_id)
    sequence = db.get(FollowUpSequence, draft.follow_up_sequence_id); account = db.get(EmailAccount, campaign.sender_account_id)
    if not campaign or campaign.status != "active" or not account or not account.is_active:
        raise ValueError("外联 Campaign 或邮件账户未启用")
    recipient = _email(sequence.recipient_email); domain = recipient.rsplit("@", 1)[-1]
    if company.contact_status in BLOCKED_CONTACT_STATUSES or company.crm_status == "do_not_contact" or _suppressed(db, campaign.workspace_id, recipient, domain):
        raise ValueError("发送前合规检查未通过")
    if settings.outreach_provider.lower() == "smtp" and not os.getenv(account.smtp_password_env_key):
        raise ValueError("SMTP Secret 未配置")
    _check_send_limits(db, campaign, company.id)
    message = OutreachMessage(workspace_id=campaign.workspace_id, campaign_id=campaign.id,
        company_id=company.id, draft_id=draft.id, email_account_id=account.id, sequence_id=sequence.id,
        direction="outbound", subject=draft.subject or "", body=draft.content,
        recipient_email=recipient, sender_email=account.email_address, status="sending",
        idempotency_key=idempotency_key)
    db.add(message)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return db.scalar(select(OutreachMessage).where(OutreachMessage.draft_id == draft.id,
            OutreachMessage.direction == "outbound")), False
    try:
        result = get_email_sender().send(account, recipient, message.subject, message.body)
        message = db.get(OutreachMessage, message.id)
        message.provider_message_id = result.provider_message_id; message.message_id = result.message_id
        message.sent_at = result.sent_at; message.status = "sent"
        company = db.get(Company, company.id); company.contact_status = "contacted"
        sequence = db.get(FollowUpSequence, sequence.id); sequence.status = "active"; sequence.current_step = draft.follow_up_step
        days = campaign.followup_days or [0]
        if campaign.followup_enabled and sequence.current_step + 1 < len(days):
            sequence.next_follow_up_at = result.sent_at + timedelta(days=days[sequence.current_step + 1] - days[sequence.current_step])
        else:
            sequence.status = "completed"; sequence.next_follow_up_at = None
        _audit(db, campaign.workspace_id, "outreach.message_sent", "outreach_message", message.id,
               {"campaign_id": campaign.id, "company_id": company.id}, user_id)
        db.commit(); return message, True
    except Exception as exc:
        db.rollback(); message = db.get(OutreachMessage, message.id); message.status = "failed"; message.error = str(exc)[:1000]
        _audit(db, campaign.workspace_id, "outreach.send_failed", "outreach_message", message.id,
               {"error_type": exc.__class__.__name__}, user_id)
        db.commit(); raise


def receive_reply(db, outbound, sender, subject, body, message_id, received_at=None, user_id=None):
    existing = db.scalar(select(OutreachMessage).where(OutreachMessage.message_id == message_id))
    if existing:
        return existing, False
    result = classify_reply(subject, body); received = received_at or datetime.now(timezone.utc)
    inbound = OutreachMessage(workspace_id=outbound.workspace_id, campaign_id=outbound.campaign_id,
        company_id=outbound.company_id, email_account_id=outbound.email_account_id, sequence_id=outbound.sequence_id,
        direction="inbound", subject=subject, body=body, recipient_email=outbound.sender_email or "",
        sender_email=_email(sender), message_id=message_id, in_reply_to=outbound.message_id,
        references=outbound.message_id, status="received", idempotency_key=f"inbound:{message_id}", received_at=received)
    db.add(inbound); db.flush()
    db.add(ReplyIntent(message_id=inbound.id, **result.model_dump()))
    company = db.get(Company, outbound.company_id); sequence = db.get(FollowUpSequence, outbound.sequence_id)
    sequence.status = "stopped"; sequence.next_follow_up_at = None; sequence.stop_reason = result.intent
    status_map = {"interested": "interested", "later": "later", "not_interested": "not_interested",
                  "unsubscribe": "unsubscribed", "bounce": "invalid"}
    company.contact_status = status_map.get(result.intent, "replied")
    if result.intent == "unsubscribe" and not _suppressed(db, outbound.workspace_id, outbound.recipient_email, outbound.recipient_email.rsplit("@", 1)[-1]):
        db.add(SuppressionEntry(workspace_id=outbound.workspace_id, contact_type="email",
                                contact_value=outbound.recipient_email, reason="收件人邮件回复退订"))
    if result.intent not in {"unsubscribe", "bounce", "auto_reply"}:
        campaign = db.get(OutreachCampaign, outbound.campaign_id)
        db.add(SalesDraft(company_id=outbound.company_id, offer_id=campaign.product_id, channel="email",
            subject=f"Re: {subject}", content="感谢您的回复。以下回复内容需由销售人员结合您的问题补充并人工批准后发送。",
            prompt_version="outreach-reply-v1", model="reply-draft", status="draft",
            outreach_campaign_id=campaign.id, follow_up_sequence_id=sequence.id,
            follow_up_step=sequence.current_step))
    _audit(db, outbound.workspace_id, "outreach.reply_classified", "outreach_message", inbound.id,
           {"intent": result.intent, "needs_human": result.needs_human}, user_id)
    _audit(db, outbound.workspace_id, "outreach.reply_synced", "outreach_message", inbound.id,
           {"outbound_message_id": outbound.id}, user_id)
    _audit(db, outbound.workspace_id, "outreach.followup_stopped", "follow_up_sequence", sequence.id,
           {"reason": result.intent}, user_id)
    if result.intent in {"unsubscribe", "bounce"}:
        _audit(db, outbound.workspace_id, f"outreach.{result.intent}", "company", company.id,
               {"sequence_id": sequence.id}, user_id)
    db.commit(); return inbound, True


def prepare_due_followups(db, now=None):
    now = now or datetime.now(timezone.utc); created = []
    sequences = db.scalars(select(FollowUpSequence).where(FollowUpSequence.status == "active",
        FollowUpSequence.next_follow_up_at <= now)).all()
    for sequence in sequences:
        campaign = db.get(OutreachCampaign, sequence.campaign_id); company = db.get(Company, sequence.company_id)
        if (not campaign or campaign.status != "active" or not campaign.followup_enabled
                or company.contact_status in BLOCKED_CONTACT_STATUSES | {"replied", "interested", "later"}
                or _suppressed(db, sequence.workspace_id, sequence.recipient_email, sequence.domain)):
            sequence.status = "stopped"; sequence.stop_reason = "contact_or_campaign_stopped"; sequence.next_follow_up_at = None
            continue
        step = sequence.current_step + 1
        previous = db.scalar(select(OutreachMessage).where(OutreachMessage.sequence_id == sequence.id,
            OutreachMessage.direction == "outbound", OutreachMessage.status == "sent").order_by(OutreachMessage.sent_at.desc()))
        angles = {1: "补充一个与贵司场景相关的简短应用建议", 2: "补充一个可小范围验证的收益点或演示建议", 3: "简短收尾，若当前不合适将不再打扰"}
        content = f"您好，基于上一封关于“{previous.subject if previous else company.name}”的邮件，想再{angles.get(step, '补充一个信息')}。如有价值，我可以整理一页针对贵司场景的说明。\n\n{settings.outreach_unsubscribe_cn}"
        draft = SalesDraft(company_id=company.id, offer_id=campaign.product_id, channel="email",
            subject=f"Re: {previous.subject if previous else company.name}", content=content,
            prompt_version=f"outreach-followup-{step}-v1", model="followup-draft", status="draft",
            outreach_campaign_id=campaign.id, follow_up_sequence_id=sequence.id, follow_up_step=step)
        db.add(draft); db.flush(); sequence.status = "awaiting_approval"; sequence.next_follow_up_at = None
        _audit(db, campaign.workspace_id, "outreach.followup_prepared", "sales_draft", draft.id,
               {"sequence_id": sequence.id, "step": step}); created.append(draft.id)
    db.commit(); return created


def sync_account(db, account):
    synced = unmatched = 0
    for item in fetch_inbox(account):
        outbound = None
        if item.in_reply_to:
            outbound = db.scalar(select(OutreachMessage).where(OutreachMessage.workspace_id == account.workspace_id,
                OutreachMessage.direction == "outbound", OutreachMessage.message_id == item.in_reply_to))
        if not outbound and item.references:
            candidates = db.scalars(select(OutreachMessage).where(OutreachMessage.workspace_id == account.workspace_id,
                OutreachMessage.direction == "outbound", OutreachMessage.status == "sent")).all()
            outbound = next((row for row in candidates if row.message_id and row.message_id in item.references), None)
        if not outbound:
            unmatched += 1; continue
        _, created = receive_reply(db, outbound, item.sender, item.subject, item.body,
                                   item.message_id, item.received_at)
        synced += int(created)
    account.last_synced_at = datetime.now(timezone.utc); db.commit()
    return {"synced": synced, "unmatched": unmatched}
