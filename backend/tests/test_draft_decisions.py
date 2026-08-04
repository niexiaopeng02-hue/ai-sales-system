from sqlalchemy import func, select

from app.db.models import AuditLog, Company, Offer, SalesDraft, User
from app.db.session import SessionLocal


def create_draft(status: str = "draft") -> str:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "admin@example.com"))
        company = Company(
            workspace_id=user.workspace_id,
            name=f"审批测试企业-{status}",
            normalized_name=f"审批测试企业-{status}",
        )
        offer = Offer(
            workspace_id=user.workspace_id,
            name="审批测试产品",
            description="仅用于审批状态机测试",
        )
        db.add_all([company, offer])
        db.flush()
        draft = SalesDraft(
            company_id=company.id,
            offer_id=offer.id,
            channel="email",
            content="审批状态机测试草稿",
            prompt_version="test-v1",
            model="mock",
            status=status,
            approved_by=user.id if status == "approved" else None,
        )
        db.add(draft)
        db.commit()
        return draft.id


def decision_audit_count(draft_id: str) -> int:
    with SessionLocal() as db:
        return db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.entity_type == "sales_draft",
                AuditLog.entity_id == draft_id,
                AuditLog.action.in_({"sales_draft.approved", "sales_draft.rejected"}),
            )
        ) or 0


def decide(client, auth, draft_id: str, decision: str):
    return client.post(
        f"/sales-drafts/{draft_id}/decision",
        headers=auth,
        json={"decision": decision},
    )


def test_draft_can_be_approved_once(client, auth):
    draft_id = create_draft()
    response = decide(client, auth, draft_id, "approved")

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["approved_by"]
    assert response.json()["approved_at"]
    assert decision_audit_count(draft_id) == 1


def test_draft_can_be_rejected_once_and_clears_approval(client, auth):
    draft_id = create_draft()
    response = decide(client, auth, draft_id, "rejected")

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["approved_by"] is None
    assert response.json()["approved_at"] is None
    assert decision_audit_count(draft_id) == 1


def test_rejected_draft_can_be_approved(client, auth):
    draft_id = create_draft("rejected")
    response = decide(client, auth, draft_id, "approved")

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["approved_by"]
    assert response.json()["approved_at"]
    assert decision_audit_count(draft_id) == 1


def test_approved_draft_cannot_be_approved_again(client, auth):
    draft_id = create_draft("approved")
    response = decide(client, auth, draft_id, "approved")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "http_409"
    assert decision_audit_count(draft_id) == 0


def test_approved_draft_cannot_be_rejected(client, auth):
    draft_id = create_draft("approved")
    response = decide(client, auth, draft_id, "rejected")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "http_409"
    assert decision_audit_count(draft_id) == 0


def test_rejected_draft_cannot_be_rejected_again(client, auth):
    draft_id = create_draft("rejected")
    response = decide(client, auth, draft_id, "rejected")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "http_409"
    assert decision_audit_count(draft_id) == 0


def test_unknown_current_status_cannot_transition(client, auth):
    draft_id = create_draft("unexpected")
    response = decide(client, auth, draft_id, "approved")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "http_409"
    assert decision_audit_count(draft_id) == 0
