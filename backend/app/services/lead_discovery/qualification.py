import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import LeadCandidate, LeadDiscoveryCampaign
from app.services.common import as_dict, normalize_company_name
from app.services.lead_discovery.deduplication import detect_duplicate, normalize_domain
from app.services.lead_discovery.discovery import get_discovery_provider
from app.services.lead_discovery.product_matching import match_product
from app.services.lead_discovery.research import research_candidate
from app.services.lead_discovery.scoring import score_candidate


def qualify_candidate(db, candidate, campaign, profile: str | None = None):
    candidate.status = "researching"
    candidate.research_status = "running"
    research = research_candidate(candidate, profile)
    for key, value in research.items():
        setattr(candidate, key, value)
    candidate.research_status = "completed"
    scored = score_candidate(candidate, campaign.target_industries)
    candidate.overall_score = scored["overall_score"]
    candidate.score_details = scored["details"]
    for key in ("industry_score", "company_fit_score", "digital_need_score", "ai_value_score", "contactability_score"):
        setattr(candidate, key, scored["details"][key]["score"])
    match = match_product(db, campaign.workspace_id, candidate)
    candidate.recommended_product_id = match["product_id"]
    candidate.recommended_product_name = match["product_name"]
    candidate.product_fit_score = match["score"]
    candidate.product_fit_reason = match["reason"]
    candidate.fit_reason = f"{scored['grade']}：总分 {scored['overall_score']}；{match['reason']}"
    candidate.qualification_status = "qualified" if candidate.overall_score >= campaign.min_score else "rejected"
    candidate.status = candidate.qualification_status
    return candidate


def execute_campaign_run(db, campaign_id: str) -> dict:
    campaign = db.get(LeadDiscoveryCampaign, campaign_id)
    if not campaign:
        raise RuntimeError("获客任务不存在")
    provider = get_discovery_provider(campaign.source_mode)
    discovered = asyncio.run(provider.discover(as_dict(campaign)))
    counts = {"found_count": 0, "qualified_count": 0, "duplicate_count": 0, "error_count": 0}
    for row in discovered:
        domain = normalize_domain(row.get("website"))
        normalized = normalize_company_name(row["company_name"])
        existing = db.scalar(select(LeadCandidate).where(
            LeadCandidate.campaign_id == campaign.id,
            LeadCandidate.normalized_name == normalized,
            LeadCandidate.domain == domain,
        ))
        if existing:
            continue
        candidate = LeadCandidate(
            workspace_id=campaign.workspace_id, campaign_id=campaign.id,
            company_name=row["company_name"], normalized_name=normalized,
            website=row.get("website"), domain=domain, region=row.get("region"), industry=row.get("industry"),
            source_url=row.get("source_url"), source_type=row.get("source_type", campaign.source_mode),
            discovery_evidence=row.get("discovery_evidence", []), status="new",
        )
        db.add(candidate); db.flush(); counts["found_count"] += 1
        duplicate_id, reason = detect_duplicate(db, campaign.workspace_id, candidate.company_name,
                                                candidate.website, candidate.id)
        if reason:
            candidate.status = "duplicate"; candidate.qualification_status = "duplicate"
            candidate.duplicate_company_id = duplicate_id; candidate.duplicate_reason = reason
            counts["duplicate_count"] += 1; continue
        try:
            qualify_candidate(db, candidate, campaign, row.get("profile"))
            if candidate.status == "qualified":
                counts["qualified_count"] += 1
        except Exception as exc:
            candidate.status = "error"; candidate.research_status = "failed"
            candidate.qualification_status = "error"; candidate.risk_reason = str(exc)[:1000]
            counts["error_count"] += 1
    campaign.status = "active"
    campaign.last_run_at = datetime.now(timezone.utc)
    db.flush()
    return counts
