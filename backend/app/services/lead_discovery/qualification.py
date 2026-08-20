import asyncio
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.config import settings
from app.db.models import LeadCandidate, LeadDiscoveryCampaign, Offer
from app.services.common import as_dict, normalize_company_name
from app.services.lead_discovery.deduplication import detect_duplicate, normalize_domain
from app.services.lead_discovery.discovery import build_search_queries, get_discovery_provider
from app.services.lead_discovery.product_matching import match_product
from app.services.lead_discovery.research import research_candidate, research_real_candidate
from app.services.lead_discovery.scoring import score_candidate


async def qualify_candidate_async(db, candidate, campaign, profile: str | None = None, force_refresh=False):
    if candidate.researched_at and not force_refresh:
        age = datetime.now(timezone.utc) - candidate.researched_at
        if age.days < 30 and candidate.research_status == "completed":
            return candidate
    candidate.status = "researching"; candidate.research_status = "running"
    offers = [{"id": item.id, "name": item.name, "description": item.description}
              for item in db.scalars(select(Offer).where(Offer.workspace_id == campaign.workspace_id,
                                                         Offer.status == "active")).all()]
    research = (research_candidate(candidate, profile) if candidate.source_type == "mock"
                else await research_real_candidate(candidate, campaign, offers))
    for key, value in research.items():
        setattr(candidate, key, value)
    if (candidate.identity_confidence or 0) < 0.6:
        candidate.research_status = "review_required"; candidate.qualification_status = "review_required"
        candidate.status = "new"; candidate.risk_reason = "官网主体身份置信度不足，需人工复核"
        return candidate
    candidate.research_status = "completed"
    scored = score_candidate(candidate, campaign.target_industries)
    candidate.overall_score = scored["overall_score"]; candidate.score_details = scored["details"]
    for key in ("industry_score", "company_fit_score", "digital_need_score", "ai_value_score", "contactability_score"):
        setattr(candidate, key, scored["details"][key]["score"])
    match = match_product(db, campaign.workspace_id, candidate)
    candidate.recommended_product_id = match["product_id"]; candidate.recommended_product_name = match["product_name"]
    candidate.product_fit_score = match["score"]; candidate.product_fit_reason = match["reason"]
    candidate.fit_reason = f"{scored['grade']}：总分 {scored['overall_score']}；{match['reason']}"
    candidate.qualification_status = "qualified" if candidate.overall_score >= campaign.min_score else "rejected"
    candidate.status = candidate.qualification_status
    return candidate


def qualify_candidate(db, candidate, campaign, profile: str | None = None, force_refresh=False):
    return asyncio.run(qualify_candidate_async(db, candidate, campaign, profile, force_refresh))


async def _execute_campaign_run(db, campaign, force_refresh=False) -> dict:
    provider = get_discovery_provider(campaign.source_mode)
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    created_today = db.scalar(select(func.count()).select_from(LeadCandidate).where(
        LeadCandidate.campaign_id == campaign.id, LeadCandidate.created_at >= today)) or 0
    run_limit = max(0, min(campaign.daily_limit - created_today, campaign.max_candidates,
                           settings.lead_discovery_daily_limit, settings.lead_discovery_max_candidates))
    queries = build_search_queries(as_dict(campaign)) if campaign.source_mode != "mock" else ["mock campaign"]
    counts = {"found_count": 0, "search_result_count": 0, "valid_website_count": 0,
              "official_site_count": 0, "identity_confirmed_count": 0,
              "research_success_count": 0, "high_score_count": 0,
              "new_candidate_count": 0, "researched_count": 0, "qualified_count": 0,
              "duplicate_count": 0, "error_count": 0, "search_queries": queries,
              "official_site_rate": 0, "research_success_rate": 0,
              "qualification_rate": 0, "high_score_rate": 0,
              "limit_reached": run_limit == 0}
    if run_limit == 0:
        return counts
    discovered = await provider.discover(as_dict(campaign), run_limit)
    counts["search_result_count"] = getattr(provider, "last_search_result_count", len(discovered))
    counts["valid_website_count"] = len(discovered); counts["official_site_count"] = len(discovered)
    research_attempted = 0
    for row in discovered:
        if counts["new_candidate_count"] >= run_limit:
            counts["limit_reached"] = True; break
        domain = normalize_domain(row.get("website")); normalized = normalize_company_name(row["company_name"])
        existing = db.scalar(select(LeadCandidate).where(LeadCandidate.workspace_id == campaign.workspace_id,
            ((LeadCandidate.domain == domain) if domain else (LeadCandidate.normalized_name == normalized))))
        if existing:
            counts["duplicate_count"] += 1; continue
        candidate = LeadCandidate(
            workspace_id=campaign.workspace_id, campaign_id=campaign.id,
            company_name=row["company_name"], normalized_name=normalized,
            website=row.get("website"), domain=domain, region=row.get("region"), industry=row.get("industry"),
            source_url=row.get("source_url"), source_type=row.get("source_type", campaign.source_mode),
            discovery_evidence=row.get("discovery_evidence", []), status="new",
            source_metadata={key: row.get(key) for key in
                             ("source_title", "source_snippet", "source_provider", "search_query")},
        )
        db.add(candidate); db.flush(); counts["found_count"] += 1; counts["new_candidate_count"] += 1
        duplicate_id, reason = detect_duplicate(db, campaign.workspace_id, candidate.company_name,
                                                candidate.website, candidate.id)
        if reason:
            candidate.status = "duplicate"; candidate.qualification_status = "duplicate"
            candidate.duplicate_company_id = duplicate_id; candidate.duplicate_reason = reason
            counts["duplicate_count"] += 1; continue
        if research_attempted >= campaign.max_research_candidates:
            continue
        try:
            research_attempted += 1
            await qualify_candidate_async(db, candidate, campaign, row.get("profile"), force_refresh)
            if candidate.research_status == "completed":
                counts["researched_count"] += 1; counts["research_success_count"] += 1
            if (candidate.identity_confidence or 0) >= 0.6:
                counts["identity_confirmed_count"] += 1
            if candidate.status == "qualified":
                counts["qualified_count"] += 1
            if (candidate.overall_score or 0) >= 80:
                counts["high_score_count"] += 1
        except Exception as exc:
            candidate.status = "error"; candidate.research_status = "error"; candidate.qualification_status = "error"
            candidate.error_type = getattr(exc, "error_type", exc.__class__.__name__)
            candidate.error_message = str(exc)[:2000]; candidate.risk_reason = candidate.error_message
            counts["error_count"] += 1
    counts["official_site_rate"] = round(counts["official_site_count"] / counts["search_result_count"], 4) if counts["search_result_count"] else 0
    counts["research_success_rate"] = round(counts["research_success_count"] / research_attempted, 4) if research_attempted else 0
    counts["qualification_rate"] = round(counts["qualified_count"] / counts["research_success_count"], 4) if counts["research_success_count"] else 0
    counts["high_score_rate"] = round(counts["high_score_count"] / counts["research_success_count"], 4) if counts["research_success_count"] else 0
    campaign.status = "active"; campaign.last_run_at = datetime.now(timezone.utc)
    db.flush()
    return counts


def execute_campaign_run(db, campaign_id: str, force_refresh=False) -> dict:
    campaign = db.get(LeadDiscoveryCampaign, campaign_id)
    if not campaign:
        raise RuntimeError("获客任务不存在")
    return asyncio.run(_execute_campaign_run(db, campaign, force_refresh))
