from app.services.lead_discovery.url_utils import same_site

PRIORITIES = [
    ("about", "company", "profile", "关于", "简介"), ("product", "产品"),
    ("solution", "解决方案"), ("application", "应用"), ("case", "案例"),
    ("faq", "常见问题"), ("download", "下载"), ("contact", "联系"), ("support", "技术支持"),
]
SKIP = ("news", "blog", "tag", "search", "login", "cart", "page=", "新闻", "博客", "登录", "购物车")


def select_links(home_url: str, links: list[dict], limit: int) -> list[str]:
    ranked = []
    for row in links:
        url, text = row.get("url", ""), row.get("text", "")
        value = f"{url} {text}".lower()
        if not same_site(home_url, url) or any(word in value for word in SKIP):
            continue
        priority = next((index for index, words in enumerate(PRIORITIES)
                         if any(word in value for word in words)), len(PRIORITIES))
        if priority < len(PRIORITIES):
            ranked.append((priority, url))
    return [url for _, url in sorted(dict.fromkeys(ranked))[:limit]]
