import asyncio
import re
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.config import settings
from app.services.lead_discovery.providers.base import LeadDiscoveryProvider
from app.services.lead_discovery.url_utils import assert_public_url, normalize_url, normalized_domain

BLOCKED_DOMAINS = {
    "baike.baidu.com", "aiqicha.baidu.com", "qcc.com", "tianyancha.com", "1688.com",
    "alibaba.com", "made-in-china.com", "zhihu.com", "sohu.com", "sina.com.cn",
    "weixin.qq.com", "linkedin.com", "facebook.com", "x.com", "twitter.com",
    "douyin.com", "bilibili.com", "indeed.com", "liepin.com", "zhaopin.com",
    "yellowpages", "yelp.com", "baidu.com", "bing.com", "google.com",
}
BLOCKED_TITLE_WORDS = ("百科", "黄页", "招聘", "新闻", "企业查询", "工商信息", "阿里巴巴", "知乎")


def build_search_queries(campaign: dict) -> list[str]:
    industries = campaign.get("target_industries") or [campaign.get("target_market") or "制造企业"]
    regions = campaign.get("target_regions") or [""]
    keywords = campaign.get("keywords") or []
    excluded = " ".join(f'-"{word}"' for word in campaign.get("excluded_keywords") or [])
    rows = []
    for index, industry in enumerate(industries):
        region = regions[index % len(regions)]
        suffix = keywords[index % len(keywords)] if keywords else ("manufacturer official website" if "外贸" in (campaign.get("name") or "") else "厂家 官网")
        rows.append(" ".join(x for x in (region, industry, suffix, excluded) if x).strip())
    if "外贸" in (campaign.get("name") or "") or "出口" in (campaign.get("target_market") or ""):
        rows.extend(["manufacturer exporter China official website", "OEM ODM manufacturer China official website"])
    return list(dict.fromkeys(rows))[: campaign.get("max_search_queries", settings.lead_discovery_max_queries)]


def is_official_site_result(url: str, title: str = "") -> bool:
    domain = normalized_domain(url)
    if not domain or any(domain == blocked or domain.endswith(f".{blocked}") or blocked in domain
                         for blocked in BLOCKED_DOMAINS):
        return False
    return not any(word.lower() in title.lower() for word in BLOCKED_TITLE_WORDS)


def company_name_from_result(title: str, domain: str) -> str:
    name = re.split(r"\s*[|｜—_-]\s*", title or "", maxsplit=1)[0].strip()
    name = re.sub(r"\s*(官网|官方网站|首页)$", "", name).strip()
    return name if len(name) >= 2 else domain.split(".")[0]


class SearchDiscoveryProvider(LeadDiscoveryProvider):
    def __init__(self, client: httpx.AsyncClient | None = None):
        if not settings.search_api_key:
            raise RuntimeError("未配置 SEARCH_API_KEY；真实搜索已跳过，不生成伪造结果")
        self.client = client

    async def discover(self, campaign: dict, limit: int) -> list[dict]:
        rows, seen = [], set()
        self.last_search_result_count = 0
        client = self.client or httpx.AsyncClient(timeout=settings.website_fetch_timeout)
        try:
            await asyncio.to_thread(assert_public_url, settings.search_api_endpoint)
            for query in build_search_queries(campaign):
                response = await client.get(settings.search_api_endpoint,
                    headers={"Accept": "application/json", "X-Subscription-Token": settings.search_api_key},
                    params={"q": query, "count": min(20, limit), "country": "CN"})
                response.raise_for_status()
                results = response.json().get("web", {}).get("results", [])
                self.last_search_result_count += len(results)
                for result in results:
                    raw_url, title = result.get("url") or "", result.get("title") or ""
                    if not is_official_site_result(raw_url, title):
                        continue
                    try:
                        normalized = normalize_url(raw_url)
                        parsed = urlsplit(normalized)
                        website = urlunsplit((parsed.scheme, parsed.netloc, "/", "", ""))
                    except (ValueError, UnicodeError):
                        continue
                    domain = normalized_domain(website)
                    if not domain or domain in seen:
                        continue
                    seen.add(domain)
                    snippet = result.get("description") or ""
                    rows.append({"company_name": company_name_from_result(title, domain), "website": website,
                        "source_url": raw_url, "source_type": "search", "source_title": title,
                        "source_snippet": snippet, "source_provider": "brave", "search_query": query,
                        "discovery_evidence": [{"evidence_text": snippet or title, "text": snippet or title,
                                                "source_url": raw_url}]})
                    if len(rows) >= limit:
                        return rows
            return rows
        finally:
            if self.client is None:
                await client.aclose()
