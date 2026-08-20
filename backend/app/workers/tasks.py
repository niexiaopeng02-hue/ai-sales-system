import time
from datetime import datetime, timezone
from sqlalchemy import select, update
from app.db.models import AICall, AuditLog, Company, CompanyAnalysis, CompanySource, ContactPoint, Job, Offer, SalesDraft
from app.db.session import SessionLocal
from app.integrations.ai import get_ai_provider
from app.services.common import as_dict
from app.services.compliance import check_contact_policy
from app.workers.celery_app import celery_app

def run_job(job_id: str):
    db = SessionLocal()
    try:
        claimed = db.execute(update(Job).where(Job.id == job_id, Job.status == "queued").values(status="running", started_at=datetime.now(timezone.utc), attempt_count=Job.attempt_count + 1))
        db.commit()
        if claimed.rowcount != 1: return {"skipped": True}
        job = db.get(Job, job_id); started = time.perf_counter(); provider = None
        try:
            if job.job_type == "company_analysis":
                provider = get_ai_provider()
                company = db.get(Company, job.entity_id)
                if not company or company.workspace_id != job.workspace_id: raise RuntimeError("企业不存在或无权访问")
                sources = db.scalars(select(CompanySource).where(CompanySource.company_id == company.id)).all()
                offers = db.scalars(select(Offer).where(Offer.workspace_id == job.workspace_id, Offer.status == "active")).all()
                snapshot = {**as_dict(company), "sources": [{"type": x.source_type, "url": x.source_url, "content": x.raw_content} for x in sources], "offers": [{"id": x.id, "name": x.name, "description": x.description} for x in offers]}
                result = provider.analyze_company(snapshot)
                record = CompanyAnalysis(company_id=company.id, model=provider.model, prompt_version="analysis-v1", score=result.score, recommended_offer_id=result.recommended_offer_id, recommended_offer=result.recommended_offer, pain_points_json=result.pain_points, sales_strategy_json=result.sales_strategy, evidence_json=result.evidence, confidence=result.confidence, input_snapshot_json=snapshot, status="succeeded")
                db.add(record); db.flush(); output = {"analysis_id": record.id, **result.model_dump()}; action = "analysis.completed"
            elif job.job_type == "sales_draft":
                provider = get_ai_provider()
                company = db.get(Company, job.input_json["company_id"]); offer = db.get(Offer, job.input_json["offer_id"])
                if not company or company.workspace_id != job.workspace_id or not offer or offer.workspace_id != job.workspace_id: raise RuntimeError("企业或产品不存在")
                lead_id = job.input_json.get("campaign_lead_id")
                if lead_id:
                    from app.db.models import CampaignLead
                    lead = db.get(CampaignLead, lead_id)
                    if lead and lead.contact_point_id:
                        point = db.get(ContactPoint, lead.contact_point_id); allowed, reason = check_contact_policy(db, job.workspace_id, point)
                        if not allowed: raise RuntimeError(f"合规策略阻止生成：{reason}")
                latest = db.scalar(select(CompanyAnalysis).where(CompanyAnalysis.company_id == company.id, CompanyAnalysis.status == "succeeded").order_by(CompanyAnalysis.created_at.desc()))
                input_data = {"company": as_dict(company), "offer": as_dict(offer), "analysis": as_dict(latest) if latest else None, "channel": job.input_json["channel"]}
                result = provider.generate_sales_content(input_data)
                record = SalesDraft(campaign_lead_id=lead_id, company_id=company.id, contact_id=job.input_json.get("contact_id"), offer_id=offer.id, channel=job.input_json["channel"], subject=result.subject, content=result.content, prompt_version="sales-content-v1", model=provider.model, status="draft")
                db.add(record); db.flush(); output = {"draft_id": record.id, **result.model_dump()}; action = "sales_draft.generated"
            elif job.job_type == "lead_discovery":
                from app.services.lead_discovery.qualification import execute_campaign_run
                output = execute_campaign_run(db, job.input_json["campaign_id"], job.input_json.get("force_refresh", False))
                action = "lead_discovery.completed"
            else: raise RuntimeError(f"不支持的任务类型：{job.job_type}")
            duration = int((time.perf_counter() - started) * 1000)
            model = provider.model if provider else "lead-discovery-v2"
            prompt_version = ("analysis-v1" if job.job_type == "company_analysis" else
                              "sales-content-v1" if job.job_type == "sales_draft" else "lead-discovery-v2")
            db.add(AICall(workspace_id=job.workspace_id, model=model, prompt_version=prompt_version,
                          operation=job.job_type, input_summary={"entity_id": job.entity_id},
                          result_json=output, duration_ms=duration, status="succeeded"))
            db.add(AuditLog(workspace_id=job.workspace_id, user_id=None, action=action, entity_type=job.entity_type, entity_id=job.entity_id, details_json={"job_id": job.id}))
            job.status = "completed" if job.job_type == "lead_discovery" else "succeeded"
            job.output_json = output; job.finished_at = datetime.now(timezone.utc); db.commit(); return output
        except Exception as exc:
            db.rollback()
            job = db.get(Job, job_id)
            job.status = "failed"; job.error_message = str(exc)[:2000]; job.finished_at = datetime.now(timezone.utc)
            db.add(AICall(workspace_id=job.workspace_id, model=getattr(locals().get("provider"), "model", "unknown"), prompt_version="v1", operation=job.job_type, input_summary={"entity_id": job.entity_id}, result_json={}, duration_ms=int((time.perf_counter() - started) * 1000), status="failed", error_message=str(exc)[:2000]))
            db.commit(); raise
    finally:
        db.close()

@celery_app.task(bind=True, max_retries=2, default_retry_delay=5, name="execute_job")
def execute_job(self, job_id: str):
    try: return run_job(job_id)
    except Exception as exc:
        if self.request.retries < self.max_retries:
            with SessionLocal() as db:
                job = db.get(Job, job_id)
                if job and job.status == "failed": job.status = "queued"; db.commit()
            raise self.retry(exc=exc)
        raise


@celery_app.task(name="dispatch_due_lead_campaigns")
def dispatch_due_lead_campaigns():
    from app.services.lead_discovery.scheduler import queue_due_campaigns
    with SessionLocal() as db:
        job_ids = queue_due_campaigns(db); db.commit()
    for job_id in job_ids:
        execute_job.delay(job_id)
    return {"queued": len(job_ids)}


@celery_app.task(name="prepare_outreach_followups")
def prepare_outreach_followups():
    from app.services.outreach.service import prepare_due_followups
    with SessionLocal() as db:
        return {"draft_ids": prepare_due_followups(db)}


@celery_app.task(name="sync_outreach_inboxes")
def sync_outreach_inboxes():
    from app.db.models import EmailAccount
    from app.services.outreach.service import sync_account
    results = []
    with SessionLocal() as db:
        accounts = db.scalars(select(EmailAccount).where(EmailAccount.is_active.is_(True))).all()
        for account in accounts:
            try:
                results.append({"account_id": account.id, **sync_account(db, account)})
            except Exception as exc:
                db.rollback()
                results.append({"account_id": account.id, "error_type": exc.__class__.__name__})
    return results
