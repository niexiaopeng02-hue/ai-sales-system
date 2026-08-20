import asyncio
import socket
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.services.lead_discovery.crawler.fetcher import CrawlError, WebsiteFetcher
from app.services.lead_discovery.crawler.parser import parse_html
from app.services.lead_discovery.crawler.site import crawl_website
from app.services.lead_discovery.providers.search import (SearchDiscoveryProvider,
                                                          build_search_queries,
                                                          is_official_site_result)
from app.services.lead_discovery.research_ai import (MockWebsiteResearchProvider,
                                                     OpenAIWebsiteResearchProvider)
from app.services.lead_discovery.scheduler import next_run_for
from app.services.lead_discovery.scheduler import queue_due_campaigns
from app.services.lead_discovery.url_utils import (UnsafeURLError, assert_public_url,
                                                   normalize_url, normalized_domain)


def resolver_for(address):
    return lambda *_args, **_kwargs: [(socket.AF_INET6 if ":" in address else socket.AF_INET,
                                      socket.SOCK_STREAM, 6, "", (address, 0))]


@pytest.mark.parametrize("address", ["127.0.0.1", "0.0.0.0", "10.0.0.2", "172.16.0.2", "192.168.1.2",
                                      "169.254.2.3", "::1"])
def test_ssrf_rejects_private_and_loopback(address):
    with pytest.raises(UnsafeURLError):
        assert_public_url("https://unsafe.example", resolver_for(address))


def test_url_normalization_and_public_dns():
    assert normalize_url("HTTPS://WWW.Exämple.com/a/?x=1#top") == "https://www.xn--exmple-cua.com/a/"
    assert normalized_domain("http://WWW.Example.com/path/?a=1") == "example.com"
    assert assert_public_url("https://safe.example", resolver_for("93.184.216.34")) == "https://safe.example/"
    for value in ("file:///tmp/a", "ftp://example.com/a", "data:text/plain,x"):
        with pytest.raises(UnsafeURLError):
            assert_public_url(value, resolver_for("93.184.216.34"))


def test_query_generation_and_third_party_filtering():
    campaign = {"name": "机械自动化", "target_industries": ["包装机械", "非标自动化"],
                "target_regions": ["浙江"], "keywords": ["厂家 官网"], "excluded_keywords": ["招聘"],
                "max_search_queries": 4}
    queries = build_search_queries(campaign)
    assert len(queries) == 2 and all("-\"招聘\"" in query for query in queries)
    assert is_official_site_result("https://www.example-machine.cn", "某机械有限公司 官网")
    assert not is_official_site_result("https://www.1688.com/company/1", "某机械")
    assert not is_official_site_result("https://example.com", "某公司招聘")


def test_brave_search_result_normalization(monkeypatch):
    monkeypatch.setattr(settings, "search_api_key", "test-key")
    monkeypatch.setattr("app.services.lead_discovery.providers.search.assert_public_url", lambda url: url)
    payload = {"web": {"results": [
        {"title": "浙江包装机械有限公司 | 官网", "url": "https://www.pack.example/products?id=1", "description": "包装生产线厂家"},
        {"title": "第三方", "url": "https://qcc.com/company/1", "description": "企业查询"},
    ]}}
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))
    provider = SearchDiscoveryProvider(client)
    rows = asyncio.run(provider.discover({"target_industries": ["包装机械"], "max_search_queries": 1}, 5))
    asyncio.run(client.aclose())
    assert len(rows) == 1 and rows[0]["website"] == "https://www.pack.example/"
    assert rows[0]["source_provider"] == "brave" and rows[0]["search_query"]


def crawler_handler(request):
    path = request.url.path
    if path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nAllow: /")
    if path == "/":
        return httpx.Response(200, text='''<html><head><title>星海包装机械有限公司</title></head><body>
        <nav>菜单广告</nav><h1>包装生产线厂家</h1><a href="/about">关于我们</a>
        <a href="/products">产品中心</a><a href="/contact">联系我们</a><a href="/download">资料下载</a></body></html>''')
    if path == "/about":
        return httpx.Response(200, text="<h1>公司简介</h1><p>星海包装机械有限公司，产品出口海外市场。</p>")
    if path == "/products":
        return httpx.Response(200, text="<h1>灌装生产线</h1><p>支持非标定制、复杂技术参数与工程师选型。</p>")
    if path == "/contact":
        return httpx.Response(200, text="<h1>联系我们</h1><p>sales@pack.example 0571-12345678</p><form></form>")
    if path == "/download":
        return httpx.Response(200, text="<h1>资料下载</h1><p>Download catalog and manual</p>")
    return httpx.Response(404)


def test_crawler_home_priority_pages_contacts_and_robots(monkeypatch):
    monkeypatch.setattr("app.services.lead_discovery.crawler.fetcher.assert_public_url", lambda url: normalize_url(url))
    client = httpx.AsyncClient(transport=httpx.MockTransport(crawler_handler))
    result = asyncio.run(crawl_website("https://pack.example", 5, WebsiteFetcher(client)))
    asyncio.run(client.aclose())
    assert [page["page_type"] for page in result["pages"]] == ["home", "about", "products", "download", "contact"]
    assert result["robots_allowed"] is True and result["total_chars"] <= settings.website_max_chars
    assert {row["type"] for row in result["contacts"]} >= {"email", "phone", "contact_page", "contact_form"}


def test_crawler_robots_disallow(monkeypatch):
    monkeypatch.setattr("app.services.lead_discovery.crawler.fetcher.assert_public_url", lambda url: normalize_url(url))
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text="User-agent: *\nDisallow: /") if request.url.path == "/robots.txt"
        else httpx.Response(200, text="should not fetch")))
    with pytest.raises(CrawlError, match="robots"):
        asyncio.run(crawl_website("https://blocked.example", fetcher=WebsiteFetcher(client)))
    asyncio.run(client.aclose())


@pytest.mark.parametrize(("status", "kind"), [(404, "http_404"), (403, "http_403")])
def test_fetcher_records_http_failures(monkeypatch, status, kind):
    monkeypatch.setattr("app.services.lead_discovery.crawler.fetcher.assert_public_url", lambda url: normalize_url(url))
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(status)))
    with pytest.raises(CrawlError) as exc:
        asyncio.run(WebsiteFetcher(client).fetch("https://failure.example"))
    asyncio.run(client.aclose())
    assert exc.value.error_type == kind


def test_fetcher_timeout_and_redirect_to_private(monkeypatch):
    def timeout(_request):
        raise httpx.ReadTimeout("timeout")
    client = httpx.AsyncClient(transport=httpx.MockTransport(timeout))
    monkeypatch.setattr("app.services.lead_discovery.crawler.fetcher.assert_public_url", lambda url: normalize_url(url))
    with pytest.raises(CrawlError) as exc:
        asyncio.run(WebsiteFetcher(client).fetch("https://timeout.example"))
    assert exc.value.error_type == "timeout"
    asyncio.run(client.aclose())

    calls = 0
    def guard(url):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise UnsafeURLError("private redirect")
        return normalize_url(url)
    monkeypatch.setattr("app.services.lead_discovery.crawler.fetcher.assert_public_url", guard)
    redirect_client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})))
    with pytest.raises(UnsafeURLError):
        asyncio.run(WebsiteFetcher(redirect_client).fetch("https://safe.example"))
    asyncio.run(redirect_client.aclose())


def test_html_cleaning_and_public_business_contacts_only():
    page = parse_html("https://example.com/contact", """<title>联系</title><nav>无意义菜单</nav>
        <script>secret()</script><h1>Contact Sales</h1><p>sales@example.com john@example.com</p>
        <p>400-123-4567</p><a href='/products'>Products</a><form></form>""")
    assert "无意义菜单" not in page["clean_text"] and "secret" not in page["clean_text"]
    assert any(row["value"] == "sales@example.com" for row in page["contacts"])
    assert not any(row["value"] == "john@example.com" for row in page["contacts"])
    assert page["links"][0]["url"] == "https://example.com/products"


def test_structured_research_export_mechanical_and_insufficient():
    provider = MockWebsiteResearchProvider()
    pages = [{"url": "https://example.com", "page_type": "products", "title": "设备厂家",
              "meta_description": "包装生产线", "headings": [{"text": "灌装设备"}],
              "clean_text": "产品出口海外市场，OEM ODM，非标定制，复杂技术参数，工程师选型，Download manual，Request a Quote"}]
    rich = provider.analyze({"candidate": {"company_name": "设备企业", "industry": "包装机械"}, "pages": pages})
    values = {row.signal: row.value for row in rich.signals}
    assert values["has_export_signal"] and values["has_oem_signal"] and values["has_customization"]
    assert all(item.source_url for row in rich.signals if row.value for item in row.evidence)
    poor = provider.analyze({"candidate": {"company_name": "未知企业"}, "pages": [{**pages[0], "clean_text": "公开证据不足"}]})
    assert not any(row.value for row in poor.signals)


def test_openai_research_invalid_structured_result_fails(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    provider = OpenAIWebsiteResearchProvider()
    provider.client = SimpleNamespace(responses=SimpleNamespace(parse=lambda **_kwargs: SimpleNamespace(output_parsed=None)))
    with pytest.raises(RuntimeError, match="结构化官网研究"):
        provider.analyze({"pages": []})


def campaign_schedule(**changes):
    data = {"schedule_enabled": True, "schedule_frequency": "daily", "schedule_time": "09:00",
            "schedule_weekday": None}
    data.update(changes)
    return SimpleNamespace(**data)


def test_scheduler_manual_daily_weekly():
    now = datetime(2026, 8, 20, 0, 30, tzinfo=timezone.utc)  # 08:30 Asia/Shanghai, Thursday
    assert next_run_for(campaign_schedule(schedule_enabled=False), now) is None
    assert next_run_for(campaign_schedule(schedule_frequency="manual"), now) is None
    assert next_run_for(campaign_schedule(), now) == datetime(2026, 8, 20, 1, 0, tzinfo=timezone.utc)
    weekly = next_run_for(campaign_schedule(schedule_frequency="weekly", schedule_weekday=0), now)
    assert weekly == datetime(2026, 8, 24, 1, 0, tzinfo=timezone.utc)


def test_campaign_schedule_and_duplicate_run_guard(client, auth):
    payload = {"name": "定时包装机械", "status": "active", "target_industries": ["包装机械"],
               "source_mode": "mock", "schedule_enabled": True, "schedule_frequency": "daily",
               "schedule_time": "09:00", "max_search_queries": 2, "max_candidates": 5,
               "max_research_pages": 5}
    campaign = client.post("/lead-discovery/campaigns", headers=auth, json=payload)
    assert campaign.status_code == 201 and campaign.json()["next_run_at"]
    first = client.post(f"/lead-discovery/campaigns/{campaign.json()['id']}/run", headers=auth)
    assert first.status_code == 202
    assert client.post(f"/lead-discovery/campaigns/{campaign.json()['id']}/run", headers=auth).status_code == 409
    paused = client.patch(f"/lead-discovery/campaigns/{campaign.json()['id']}", headers=auth,
                          json={"status": "paused"})
    assert paused.json()["next_run_at"] is None
    resumed = client.patch(f"/lead-discovery/campaigns/{campaign.json()['id']}", headers=auth,
                           json={"status": "active"})
    assert resumed.json()["next_run_at"]


def test_scheduler_queues_due_campaign_once():
    from app.db.models import Job, LeadDiscoveryCampaign, User
    from app.db.session import SessionLocal
    from sqlalchemy import select

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "admin@example.com"))
        campaign = LeadDiscoveryCampaign(workspace_id=user.workspace_id, name="到期任务", status="active",
            target_industries=["包装机械"], target_regions=[], keywords=[], excluded_keywords=[],
            source_mode="mock", schedule_enabled=True, schedule_frequency="daily", schedule_time="09:00",
            next_run_at=datetime(2026, 8, 19, 1, 0, tzinfo=timezone.utc))
        db.add(campaign); db.commit()
        first = queue_due_campaigns(db, datetime(2026, 8, 20, 1, 0, tzinfo=timezone.utc)); db.commit()
        second = queue_due_campaigns(db, datetime(2026, 8, 20, 1, 0, tzinfo=timezone.utc)); db.commit()
        assert len(first) == 1 and second == []
        assert db.get(Job, first[0]).status == "queued"
