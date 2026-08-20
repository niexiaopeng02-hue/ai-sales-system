from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.models import (Company, CompanyAnalysis, ContactPoint, EmailAccount, FollowUpSequence,
                           OutreachCampaign, OutreachMessage, SalesDraft, SuppressionEntry)
from app.db.session import SessionLocal
from app.schemas import ReplyIntentOutput
from app.services.outreach.email.base import InboundEmail
from app.services.outreach.intents import classify_reply
from app.services.outreach.service import prepare_due_followups, receive_reply, sync_account


def seed(client, auth, suffix="one", daily_limit=10):
    company = client.post("/companies", headers=auth, json={"name": f"外联测试企业-{suffix}", "industry": "包装机械",
        "website": f"https://{suffix}.example", "description": "公开资料显示设备型号多、参数复杂"}).json()
    offer = client.post("/offers", headers=auth, json={"name": f"设备制造企业AI知识库-{suffix}",
        "description": "产品参数知识库", "pain_points_json": [], "selling_points_json": []}).json()
    with SessionLocal() as db:
        point = ContactPoint(company_id=company["id"], type="email", value=f"sales@{suffix}.example",
            is_public_business=True, source_url=f"https://{suffix}.example/contact", verification_status="verified")
        analysis = CompanyAnalysis(company_id=company["id"], model="mock", prompt_version="test", score=92,
            recommended_offer_id=offer["id"], recommended_offer=offer["name"], pain_points_json=["参数复杂"],
            sales_strategy_json=[], evidence_json=["官网产品页"], input_snapshot_json={}, status="succeeded")
        db.add_all([point, analysis]); db.commit()
    account_payload = {"name": f"测试账户-{suffix}", "email_address": f"sender@{suffix}.example", "display_name": "测试销售",
        "smtp_host": "smtp.example", "smtp_port": 587, "smtp_username": f"sender@{suffix}.example",
        "smtp_password_env_key": f"TEST_{suffix.upper()}_SMTP_SECRET", "smtp_use_tls": True,
        "imap_host": "imap.example", "imap_port": 993, "imap_username": f"sender@{suffix}.example",
        "imap_password_env_key": f"TEST_{suffix.upper()}_IMAP_SECRET", "imap_use_ssl": True, "is_active": True}
    account = client.post("/outreach/email-accounts", headers=auth, json=account_payload).json()
    campaign = client.post("/outreach/campaigns", headers=auth, json={"name": f"外联活动-{suffix}", "status": "active",
        "product_id": offer["id"], "min_lead_score": 80, "allowed_industries": ["包装机械"],
        "daily_send_limit": daily_limit, "followup_enabled": True, "followup_days": [0, 3, 7, 14],
        "auto_approve_followups": False, "sender_account_id": account["id"]}).json()
    enrolled = client.post(f"/outreach/campaigns/{campaign['id']}/enroll", headers=auth,
        json={"company_id": company["id"], "recipient_email": f"sales@{suffix}.example", "manual_override": False}).json()
    return company, account, campaign, enrolled["draft"], enrolled["sequence"]


def approve(client, auth, draft_id):
    return client.post(f"/sales-drafts/{draft_id}/decision", headers=auth, json={"decision": "approved"})


def send(client, auth, draft_id, key=None):
    return client.post(f"/outreach/drafts/{draft_id}/send", headers=auth,
        json={"idempotency_key": key or f"send-key-{draft_id}"})


def test_email_account_hides_secret_references_and_configuration(client, auth):
    _, account, _, _, _ = seed(client, auth)
    assert "smtp_password_env_key" not in account and "imap_password_env_key" not in account
    assert account["smtp_secret_configured"] is False
    config = client.get("/outreach/configuration", headers=auth).json()
    assert config["approval_required"] is True and config["daily_limit"] == 10


def test_approval_gate_and_send_idempotency(client, auth):
    _, _, _, draft, _ = seed(client, auth)
    assert send(client, auth, draft["id"]).status_code == 409
    assert approve(client, auth, draft["id"]).status_code == 200
    first = send(client, auth, draft["id"]); second = send(client, auth, draft["id"])
    assert first.status_code == 200 and first.json()["created"] is True
    assert second.status_code == 200 and second.json()["created"] is False
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(OutreachMessage)) == 1


def test_rejected_and_inactive_account_cannot_send(client, auth):
    _, account, _, draft, _ = seed(client, auth)
    assert client.post(f"/sales-drafts/{draft['id']}/decision", headers=auth, json={"decision": "rejected"}).status_code == 200
    assert send(client, auth, draft["id"]).status_code == 409
    assert approve(client, auth, draft["id"]).status_code == 200
    with SessionLocal() as db:
        db.get(EmailAccount, account["id"]).is_active = False; db.commit()
    assert send(client, auth, draft["id"]).status_code == 409


def test_missing_smtp_secret_is_safe(client, auth, monkeypatch):
    _, _, _, draft, _ = seed(client, auth)
    approve(client, auth, draft["id"]); monkeypatch.setattr(settings, "outreach_provider", "smtp")
    response = send(client, auth, draft["id"])
    assert response.status_code == 409 and "Secret" in response.json()["error"]["message"]


def test_unknown_email_provider_fails_closed(client, auth, monkeypatch):
    _, _, _, draft, _ = seed(client, auth, "unknownprovider")
    approve(client, auth, draft["id"]); monkeypatch.setattr(settings, "outreach_provider", "typo")
    response = send(client, auth, draft["id"])
    assert response.status_code == 502
    with SessionLocal() as db:
        message = db.scalar(select(OutreachMessage))
        assert message.status == "failed" and message.provider_message_id is None


def test_daily_and_hourly_limits(client, auth, monkeypatch):
    _, _, _, draft, _ = seed(client, auth, "limit1", daily_limit=1)
    approve(client, auth, draft["id"]); assert send(client, auth, draft["id"]).status_code == 200
    _, _, _, second, _ = seed(client, auth, "limit2", daily_limit=1)
    approve(client, auth, second["id"]); assert "当日" in send(client, auth, second["id"]).json()["error"]["message"]
    monkeypatch.setattr(settings, "outreach_daily_limit", 10); monkeypatch.setattr(settings, "outreach_hourly_limit", 1)
    with SessionLocal() as db:
        campaign = db.get(OutreachCampaign, second["outreach_campaign_id"]); campaign.daily_send_limit = 10; db.commit()
    assert "每小时" in send(client, auth, second["id"], "another-hour-key").json()["error"]["message"]


def test_company_24h_limit(client, auth):
    company, _, campaign, draft, sequence = seed(client, auth)
    approve(client, auth, draft["id"]); assert send(client, auth, draft["id"]).status_code == 200
    with SessionLocal() as db:
        followup = SalesDraft(company_id=company["id"], offer_id=db.get(OutreachCampaign, campaign["id"]).product_id,
            channel="email", subject="第二封", content="内容", prompt_version="test", model="mock", status="approved",
            outreach_campaign_id=campaign["id"], follow_up_sequence_id=sequence["id"], follow_up_step=1)
        db.add(followup); db.commit(); followup_id = followup.id
    assert "24 小时" in send(client, auth, followup_id).json()["error"]["message"]


def test_followup_day3_day7_day14_prepared_and_scheduled(client, auth, monkeypatch):
    monkeypatch.setattr(settings, "outreach_company_24h_limit", 10)
    monkeypatch.setattr(settings, "outreach_hourly_limit", 10)
    _, _, _, draft, sequence = seed(client, auth)
    approve(client, auth, draft["id"]); first = send(client, auth, draft["id"]).json()["message"]
    previous_sent_at = datetime.fromisoformat(first["sent_at"]).replace(tzinfo=None)
    for expected_step, delay in [(1, 3), (2, 4), (3, 7)]:
        with SessionLocal() as db:
            row = db.get(FollowUpSequence, sequence["id"])
            assert abs((row.next_follow_up_at - previous_sent_at).total_seconds() - delay * 86400) < 2
            row.next_follow_up_at = datetime.now(timezone.utc) - timedelta(seconds=1); db.commit()
            created = prepare_due_followups(db)
            followup = db.get(SalesDraft, created[0]); row = db.get(FollowUpSequence, sequence["id"])
            assert followup.status == "draft" and followup.follow_up_step == expected_step
            assert row.status == "awaiting_approval" and row.next_follow_up_at is None
            followup_id = followup.id
        approve(client, auth, followup_id)
        sent = send(client, auth, followup_id, f"followup-{expected_step}-key").json()["message"]
        previous_sent_at = datetime.fromisoformat(sent["sent_at"]).replace(tzinfo=None)
    with SessionLocal() as db:
        row = db.get(FollowUpSequence, sequence["id"])
        assert row.status == "completed" and row.next_follow_up_at is None


@pytest.mark.parametrize(("subject", "body", "expected"), [
    ("有兴趣", "可以安排 demo", "interested"), ("报价", "请提供价格", "pricing"),
    ("技术", "接口参数是什么", "technical_question"), ("资料", "请发更多资料", "need_more_info"),
    ("稍后", "下个月联系", "later"), ("不需要", "我们不感兴趣", "not_interested"),
    ("联系人", "你找错人了", "wrong_contact"), ("退订", "remove me", "unsubscribe"),
    ("Auto Reply", "out of office", "auto_reply"), ("普通回复", "收到", "unknown"),
    ("Delivery Status Notification", "Undelivered Mail Returned", "bounce"),
])
def test_all_reply_intents(subject, body, expected):
    result: ReplyIntentOutput = classify_reply(subject, body)
    assert result.intent == expected
    if expected in {"pricing", "technical_question"}: assert result.needs_human is True


@pytest.mark.parametrize(("body", "status", "suppressed"), [
    ("我们有兴趣，可以安排演示", "interested", False),
    ("unsubscribe please", "unsubscribed", True),
    ("Undelivered Mail Returned", "invalid", False),
])
def test_reply_stops_followup(client, auth, body, status, suppressed):
    company, _, _, draft, sequence = seed(client, auth, status)
    approve(client, auth, draft["id"]); outbound_id = send(client, auth, draft["id"]).json()["message"]["id"]
    with SessionLocal() as db:
        outbound = db.get(OutreachMessage, outbound_id)
        receive_reply(db, outbound, outbound.recipient_email, "回复", body, f"<reply-{status}@test>")
        assert db.get(Company, company["id"]).contact_status == status
        assert db.get(FollowUpSequence, sequence["id"]).status == "stopped"
        assert bool(db.scalar(select(SuppressionEntry.id))) is suppressed


def test_mock_imap_matches_reply_and_ignores_unmatched(client, auth, monkeypatch):
    _, account, _, draft, sequence = seed(client, auth, "imap")
    approve(client, auth, draft["id"]); outbound_id = send(client, auth, draft["id"]).json()["message"]["id"]
    with SessionLocal() as db:
        outbound = db.get(OutreachMessage, outbound_id)
        rows = [InboundEmail("<matched@test>", outbound.recipient_email, "Re", "有兴趣", datetime.now(timezone.utc), outbound.message_id),
                InboundEmail("<unmatched@test>", "other@example.com", "Hello", "unknown", datetime.now(timezone.utc))]
        monkeypatch.setattr("app.services.outreach.service.fetch_inbox", lambda account: rows)
        result = sync_account(db, db.get(EmailAccount, account["id"]))
        assert result == {"synced": 1, "unmatched": 1}
        assert db.get(FollowUpSequence, sequence["id"]).status == "stopped"
