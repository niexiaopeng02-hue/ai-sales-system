import io
from datetime import datetime, timezone
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from app.db.models import Company, Job
from app.db.session import SessionLocal
from app.schemas import AnalysisOutput
from app.workers.tasks import run_job

def create_company(client, auth, name="演示测试设备有限公司"):
    res=client.post("/companies",headers=auth,json={"name":name,"industry":"制造业","region":"华东","description":"测试导入资料","crm_status":"prospect"}); assert res.status_code==201; return res.json()

def create_offer(client, auth):
    res=client.post("/offers",headers=auth,json={"name":"企业 AI 知识库","target_industry":"制造业","description":"整合知识","pain_points_json":[],"selling_points_json":[],"status":"active"}); assert res.status_code==201; return res.json()

def test_login_and_current_user(client):
    bad=client.post("/auth/login",json={"email":"admin@example.com","password":"wrong-pass"}); assert bad.status_code==401; assert "error" in bad.json()
    ok=client.post("/auth/login",json={"email":"admin@example.com","password":"test-password-123"}); assert ok.status_code==200
    me=client.get("/auth/me",headers={"Authorization":f"Bearer {ok.json()['access_token']}"}); assert me.json()["email"]=="admin@example.com"

def test_workspace_isolation(client, auth):
    with SessionLocal() as db:
        from app.db.models import User
        user=db.scalar(select(User).where(User.email=="other@example.com")); item=Company(workspace_id=user.workspace_id,name="其他空间企业",normalized_name="其他空间企业");db.add(item);db.commit();other_id=item.id
    assert client.get(f"/companies/{other_id}",headers=auth).status_code==404
    assert client.get("/companies",headers=auth).json()["total"]==0

def test_company_duplicate_and_crm_audit(client, auth):
    company=create_company(client,auth)
    assert client.post("/companies",headers=auth,json={"name":"演示 测试设备有限公司","crm_status":"prospect"}).status_code==409
    changed=client.patch(f"/companies/{company['id']}",headers=auth,json={"crm_status":"qualified"}); assert changed.json()["crm_status"]=="qualified"
    logs=client.get("/audit-logs",headers=auth).json()["items"]; assert any(x["action"]=="company.updated" for x in logs)

def test_csv_preview_and_import(client, auth):
    content="name,industry,region\n演示甲设备,制造业,华东\n演示乙设备,机器人,华南\n".encode("utf-8")
    preview=client.post("/imports/preview",headers=auth,files={"file":("companies.csv",io.BytesIO(content),"text/csv")}); assert preview.json()["valid"] is True
    imported=client.post("/imports/companies",headers=auth,files={"file":("companies.csv",io.BytesIO(content),"text/csv")}); assert imported.json()=={"success":2,"duplicate":0,"failed":0,"errors":[]}

def test_ai_structured_validation():
    with pytest.raises(ValidationError): AnalysisOutput(score=101,recommended_offer="x",pain_points=["x"],sales_strategy=["x"],evidence=["x"],confidence=1.2)

def test_mock_analysis_and_draft_job(client, auth):
    company=create_company(client,auth); offer=create_offer(client,auth)
    queued=client.post("/analyses",headers=auth,json={"company_id":company["id"],"idempotency_key":"analysis-1"}); assert queued.status_code==202
    duplicate=client.post("/analyses",headers=auth,json={"company_id":company["id"],"idempotency_key":"analysis-1"}); assert duplicate.json()["created"] is False
    run_job(queued.json()["id"]); analyses=client.get(f"/analyses?company_id={company['id']}",headers=auth).json(); assert analyses[0]["score"]==78
    draft_job=client.post("/sales-drafts/generate",headers=auth,json={"company_id":company["id"],"offer_id":offer["id"],"channel":"email"}); run_job(draft_job.json()["id"])
    drafts=client.get("/sales-drafts",headers=auth).json(); assert "AI 草稿" in drafts[0]["content"]
    decision=client.post(f"/sales-drafts/{drafts[0]['id']}/decision",headers=auth,json={"decision":"approved"}); assert decision.json()["status"]=="approved"
    assert client.post(f"/sales-drafts/{drafts[0]['id']}/send",headers=auth,json={"idempotency_key":"not-outreach"}).status_code==409

def test_suppression_policy_and_explicit_removal(client, auth):
    company=create_company(client,auth)
    point=client.post("/contact-points",headers=auth,json={"company_id":company["id"],"type":"email","value":"blocked@example.com","is_public_business":True,"source_url":"https://example.invalid/contact","verification_status":"verified","consent_status":"unknown"}).json()
    blocked=client.post("/suppressions",headers=auth,json={"contact_type":"email","contact_value":"blocked@example.com","reason":"已退订"}); assert blocked.status_code==201
    from app.services.compliance import check_contact_policy
    from app.db.models import ContactPoint, User
    with SessionLocal() as db:
        user=db.scalar(select(User).where(User.email=="admin@example.com")); allowed,reason=check_contact_policy(db,user.workspace_id,db.get(ContactPoint,point["id"])); assert not allowed and "禁止联系" in reason
    assert client.delete(f"/suppressions/{blocked.json()['id']}",headers=auth).status_code==204
    logs=client.get("/audit-logs",headers=auth).json()["items"]; assert any(x["action"]=="suppression.removed" and x["details_json"]["explicit_removal"] for x in logs)

def test_follow_up_and_failed_job(client, auth):
    company=create_company(client,auth)
    task=client.post("/follow-up-tasks",headers=auth,json={"company_id":company["id"],"action_type":"call","title":"电话回访","scheduled_at":datetime.now(timezone.utc).isoformat(),"status":"pending"}); assert task.status_code==201
    done=client.patch(f"/follow-up-tasks/{task.json()['id']}",headers=auth,json={"status":"completed"}); assert done.json()["completed_at"]
    with SessionLocal() as db:
        job=Job(workspace_id=company["workspace_id"],job_type="unknown",entity_type="company",entity_id=company["id"],input_json={});db.add(job);db.commit();jid=job.id
    with pytest.raises(RuntimeError): run_job(jid)
    assert client.get(f"/jobs/{jid}",headers=auth).json()["status"]=="failed"
