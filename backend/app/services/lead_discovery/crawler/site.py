from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from app.core.config import settings
from app.services.lead_discovery.crawler.fetcher import CrawlError, WebsiteFetcher
from app.services.lead_discovery.crawler.link_selector import select_links
from app.services.lead_discovery.crawler.parser import parse_html


async def crawl_website(website: str, max_pages: int | None = None, fetcher: WebsiteFetcher | None = None) -> dict:
    fetcher = fetcher or WebsiteFetcher()
    limit = min(max_pages or settings.website_max_pages, settings.website_max_pages, 12)
    parsed = urlsplit(website if "://" in website else f"https://{website}")
    robots_url = urlunsplit((parsed.scheme or "https", parsed.netloc, "/robots.txt", "", ""))
    robots, robots_allowed = RobotFileParser(), None
    checked_at = datetime.now(timezone.utc)
    try:
        final_robots_url, text, _ = await fetcher.fetch(robots_url)
        robots.set_url(final_robots_url); robots.parse(text.splitlines())
        robots_allowed = robots.can_fetch(settings.website_user_agent, website)
    except CrawlError:
        robots = None
    if robots is not None and robots_allowed is False:
        raise CrawlError("robots_disallow", "robots.txt 明确禁止抓取首页")
    final_url, html, _ = await fetcher.fetch(website)
    home = parse_html(final_url, html)
    pages, total_chars = [home], home["content_length"]
    links = select_links(final_url, home["links"], max(0, limit - 1))
    for url in links:
        if total_chars >= settings.website_max_chars:
            break
        if robots is not None and not robots.can_fetch(settings.website_user_agent, url):
            pages.append({"url": url, "page_type": "unknown", "title": "", "clean_text": "",
                          "content_length": 0, "fetch_status": "robots_disallow", "links": [], "contacts": []})
            continue
        try:
            page_url, page_html, _ = await fetcher.fetch(url)
            page = parse_html(page_url, page_html)
            remaining = max(0, settings.website_max_chars - total_chars)
            page["clean_text"] = page["clean_text"][:remaining]
            page["content_length"] = len(page["clean_text"])
            total_chars += page["content_length"]
            pages.append(page)
        except CrawlError as exc:
            pages.append({"url": url, "page_type": "unknown", "title": "", "clean_text": "",
                          "content_length": 0, "fetch_status": exc.error_type, "links": [], "contacts": []})
    contacts, seen = [], set()
    for page in pages:
        for contact in page.get("contacts", []):
            key = (contact["type"], contact["value"])
            if key not in seen:
                seen.add(key); contacts.append(contact)
    return {"website": final_url, "pages": [{k: v for k, v in page.items() if k not in {"links", "contacts"}} for page in pages],
            "contacts": contacts, "robots_allowed": robots_allowed, "robots_checked_at": checked_at,
            "total_chars": total_chars, "limit_reached": len(pages) >= limit or total_chars >= settings.website_max_chars}
