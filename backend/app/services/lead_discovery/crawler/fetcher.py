import asyncio

import httpx

from app.core.config import settings
from app.services.lead_discovery.url_utils import absolute_url, assert_public_url


class CrawlError(RuntimeError):
    def __init__(self, error_type: str, message: str):
        self.error_type = error_type
        super().__init__(message)


class WebsiteFetcher:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client

    async def fetch(self, url: str) -> tuple[str, str, int]:
        client = self.client or httpx.AsyncClient(timeout=settings.website_fetch_timeout)
        current = url
        try:
            for redirect_count in range(settings.website_max_redirects + 1):
                try:
                    safe_url = await asyncio.to_thread(assert_public_url, current)
                    async with client.stream("GET", safe_url, follow_redirects=False,
                                             headers={"User-Agent": settings.website_user_agent,
                                                      "Accept": "text/html,application/xhtml+xml,text/plain"}) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location or redirect_count >= settings.website_max_redirects:
                                raise CrawlError("redirect", "重定向过多或缺少 Location")
                            current = absolute_url(safe_url, location) or ""
                            continue
                        if response.status_code in {401, 403, 429}:
                            raise CrawlError(f"http_{response.status_code}", f"网站返回 HTTP {response.status_code}，未尝试绕过")
                        if response.status_code >= 400:
                            raise CrawlError(f"http_{response.status_code}", f"网站返回 HTTP {response.status_code}")
                        content_type = response.headers.get("content-type", "").lower()
                        if not any(value in content_type for value in ("text/html", "application/xhtml", "text/plain")):
                            raise CrawlError("content_type", f"不支持的响应类型：{content_type[:100]}")
                        declared = int(response.headers.get("content-length", "0") or 0)
                        if declared > settings.website_max_response_bytes:
                            raise CrawlError("response_too_large", "响应体超过大小限制")
                        chunks, size = [], 0
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > settings.website_max_response_bytes:
                                raise CrawlError("response_too_large", "响应体超过大小限制")
                            chunks.append(chunk)
                        return safe_url, b"".join(chunks).decode(response.encoding or "utf-8", errors="replace"), response.status_code
                except CrawlError:
                    raise
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    if redirect_count < settings.website_max_retries:
                        continue
                    raise CrawlError("timeout" if isinstance(exc, httpx.TimeoutException) else "network", str(exc)) from exc
            raise CrawlError("redirect", "重定向超过限制")
        finally:
            if self.client is None:
                await client.aclose()
