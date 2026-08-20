"""Tiny read-only real discovery/crawl smoke. It never writes CRM or sends anything."""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import settings  # noqa: E402
from app.services.lead_discovery.crawler import crawl_website  # noqa: E402
from app.services.lead_discovery.providers.search import SearchDiscoveryProvider  # noqa: E402


async def run():
    if not settings.search_api_key:
        return {"skipped": True, "reason": "SEARCH_API_KEY not configured",
                "search_results": 0, "official_websites": 0, "researched": 0,
                "research_failed": 0, "candidate_count": 0}
    campaign = {"name": "包装机械真实 Smoke", "target_market": "中国包装机械制造商",
                "target_industries": ["包装机械"], "target_regions": ["中国"],
                "keywords": ["厂家 官网", "制造商 官网"], "excluded_keywords": ["招聘", "百科"],
                "max_search_queries": 2}
    rows = await SearchDiscoveryProvider().discover(campaign, 5)
    researched = failed = 0
    for row in rows[:3]:
        try:
            await crawl_website(row["website"], 3)
            researched += 1
        except Exception:
            failed += 1
    return {"skipped": False, "search_results": len(rows), "official_websites": len(rows),
            "researched": researched, "research_failed": failed, "candidate_count": len(rows)}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), ensure_ascii=False))
