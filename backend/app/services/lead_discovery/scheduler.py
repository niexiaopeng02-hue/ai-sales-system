from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.db.models import Job, LeadDiscoveryCampaign

LOCAL_TZ = ZoneInfo("Asia/Shanghai")


def next_run_for(campaign, now: datetime | None = None):
    if not campaign.schedule_enabled or campaign.schedule_frequency == "manual" or not campaign.schedule_time:
        return None
    now = now or datetime.now(timezone.utc)
    local_now = now.astimezone(LOCAL_TZ)
    hour, minute = map(int, campaign.schedule_time.split(":"))
    target = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if campaign.schedule_frequency == "daily":
        if target <= local_now:
            target += timedelta(days=1)
    else:
        target += timedelta(days=((campaign.schedule_weekday - target.weekday()) % 7))
        if target <= local_now:
            target += timedelta(days=7)
    return target.astimezone(timezone.utc)


def queue_due_campaigns(db, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    due = db.scalars(select(LeadDiscoveryCampaign).where(
        LeadDiscoveryCampaign.status == "active", LeadDiscoveryCampaign.schedule_enabled.is_(True),
        LeadDiscoveryCampaign.next_run_at.is_not(None), LeadDiscoveryCampaign.next_run_at <= now
    ).with_for_update(skip_locked=True)).all()
    job_ids = []
    for campaign in due:
        running = db.scalar(select(Job.id).where(Job.entity_type == "lead_discovery_campaign",
            Job.entity_id == campaign.id, Job.status.in_(["queued", "running"])))
        scheduled_for = campaign.next_run_at
        campaign.next_run_at = next_run_for(campaign, now + timedelta(seconds=1))
        if running:
            continue
        job = Job(workspace_id=campaign.workspace_id, job_type="lead_discovery",
                  entity_type="lead_discovery_campaign", entity_id=campaign.id, status="queued",
                  input_json={"campaign_id": campaign.id, "force_refresh": False, "scheduled": True},
                  scheduled_at=scheduled_for,
                  idempotency_key=f"lead-discovery-schedule:{campaign.id}:{scheduled_for.isoformat()}")
        db.add(job); db.flush(); job_ids.append(job.id)
    return job_ids
