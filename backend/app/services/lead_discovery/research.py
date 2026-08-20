from datetime import datetime, timezone

from app.services.lead_discovery.crawler import crawl_website
from app.services.lead_discovery.research_ai import (SIGNAL_KEYWORDS,
                                                     get_website_research_provider,
                                                     identity_result)

SIGNAL_NAMES = list(SIGNAL_KEYWORDS)


def research_candidate(candidate, profile: str | None = None) -> dict:
    """Deterministic V1-compatible research for Mock discovery only."""
    profile = profile or "medium"
    if profile == "error":
        raise RuntimeError("Mock 官网研究失败场景")
    high, medium = profile == "high", profile == "medium"
    enabled = {
        "has_english_site": high, "has_export_signal": high, "has_oem_signal": high,
        "has_odm_signal": high, "has_quote_request": high or medium,
        "has_inquiry_form": high or medium, "has_product_catalog": high or medium,
        "has_download_center": high, "has_cases": high or medium, "has_faq": high,
        "has_complex_products": high or medium, "has_customization": high,
        "has_technical_sales_need": high or medium, "has_large_knowledge_base_value": high,
    }
    signals = []
    for name in SIGNAL_NAMES:
        evidence = ([{"evidence_text": f"Mock 研究证据：{name}", "text": f"Mock 研究证据：{name}",
                      "source_url": candidate.source_url or candidate.website}] if enabled[name] else [])
        signals.append({"signal": name, "value": enabled[name], "evidence": evidence})
    return {
        "website_summary": "Mock 有限页面研究：产品、方案、案例、FAQ、联系页；最多 8 个页面。",
        "business_summary": "设备或制造业务候选；结果仅用于本地 Mock 流程验证。",
        "pain_points": (["型号和参数较多", "售前技术咨询重复", "资料分散"] if high else
                        ["需要进一步确认资料量"] if medium else ["公开证据不足"]),
        "export_signals": ["英文站", "海外市场", "OEM/ODM"] if high else [],
        "automation_signals": ["非标定制", "复杂参数"] if high else (["复杂产品"] if medium else []),
        "knowledge_base_signals": ["产品目录", "下载中心", "案例", "FAQ"] if high else
                                  (["产品目录", "案例"] if medium else []),
        "signals_json": signals, "identity_confidence": 1.0,
        "identity_evidence": candidate.discovery_evidence,
        "research_data": {"provider": "mock", "main_products": [], "applications": []},
        "pages_json": [], "contacts_json": [], "robots_allowed": None,
        "robots_checked_at": None, "researched_at": datetime.now(timezone.utc),
    }


async def research_real_candidate(candidate, campaign, offers: list[dict]) -> dict:
    crawl = await crawl_website(candidate.website, campaign.max_research_pages)
    provider = get_website_research_provider()
    input_data = {
        "candidate": {"company_name": candidate.company_name, "industry": candidate.industry,
                      "website": candidate.website},
        "campaign": {"target_market": campaign.target_market, "target_industries": campaign.target_industries,
                     "keywords": campaign.keywords},
        "offers": offers,
        "pages": crawl["pages"],
    }
    result = provider.analyze(input_data)
    identity_confidence, identity_evidence = identity_result(input_data["candidate"], crawl["pages"])
    signals = []
    for signal in result.signals:
        row = signal.model_dump()
        for evidence in row["evidence"]:
            evidence["text"] = evidence["evidence_text"]
        signals.append(row)
    signal_map = {row["signal"]: row["value"] for row in signals}
    return {
        "website": crawl["website"], "website_summary": result.company_summary,
        "business_summary": result.company_summary, "industry": result.industry or candidate.industry,
        "pain_points": result.pain_points, "export_signals": result.export_markets,
        "automation_signals": [name for name in ("has_customization", "has_complex_products") if signal_map.get(name)],
        "knowledge_base_signals": [name for name in ("has_product_catalog", "has_download_center", "has_cases", "has_faq") if signal_map.get(name)],
        "signals_json": signals, "identity_confidence": identity_confidence,
        "identity_evidence": identity_evidence, "research_data": {**result.model_dump(exclude={"signals"}),
            "provider": provider.model, "total_chars": crawl["total_chars"], "limit_reached": crawl["limit_reached"]},
        "pages_json": crawl["pages"], "contacts_json": crawl["contacts"],
        "robots_allowed": crawl["robots_allowed"], "robots_checked_at": crawl["robots_checked_at"],
        "researched_at": datetime.now(timezone.utc),
    }
