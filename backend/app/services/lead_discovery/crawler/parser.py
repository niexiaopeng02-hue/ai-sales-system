import re
from html.parser import HTMLParser

from app.services.lead_discovery.url_utils import absolute_url

EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[-\s]?)?(?:0\d{2,3}[-\s]?\d{7,8}|400[-\s]?\d{3}[-\s]?\d{4})(?!\d)")
BUSINESS_PREFIXES = ("sales", "info", "contact", "export", "support", "service", "business", "marketing")


class CleanHTMLParser(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.ignore_depth = 0
        self.current_heading = None
        self.title_depth = 0
        self.title = ""
        self.meta_description = ""
        self.headings = []
        self.text_parts = []
        self.links = []
        self.current_link = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"script", "style", "noscript", "svg", "nav", "footer"}:
            self.ignore_depth += 1
        if tag == "title":
            self.title_depth += 1
        if tag in {"h1", "h2", "h3"}:
            self.current_heading = tag
        if tag == "meta" and values.get("name", "").lower() == "description":
            self.meta_description = values.get("content", "")[:1000]
        if tag == "a" and values.get("href"):
            url = absolute_url(self.base_url, values["href"])
            if url:
                self.links.append({"url": url, "text": ""})
                self.current_link = len(self.links) - 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg", "nav", "footer"} and self.ignore_depth:
            self.ignore_depth -= 1
        if tag == "title" and self.title_depth:
            self.title_depth -= 1
        if tag == self.current_heading:
            self.current_heading = None
        if tag == "a":
            self.current_link = None

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text:
            return
        if self.current_link is not None:
            self.links[self.current_link]["text"] = (self.links[self.current_link]["text"] + " " + text).strip()[:300]
        if self.title_depth:
            self.title = (self.title + " " + text).strip()[:500]
        if self.ignore_depth:
            return
        if self.current_heading:
            self.headings.append({"level": self.current_heading, "text": text})
        self.text_parts.append(text)


def page_type(url: str, title: str) -> str:
    value = f"{url} {title}".lower()
    for kind, words in {"about": ("about", "company", "profile", "关于", "简介"),
                        "products": ("product", "产品"), "solutions": ("solution", "解决方案"),
                        "applications": ("application", "应用"), "cases": ("case", "案例"),
                        "faq": ("faq", "常见问题"), "download": ("download", "下载"),
                        "contact": ("contact", "联系"), "support": ("support", "技术支持")}.items():
        if any(word in value for word in words):
            return kind
    return "home"


def parse_html(url: str, html: str) -> dict:
    parser = CleanHTMLParser(url)
    parser.feed(html)
    clean_text = "\n".join(dict.fromkeys(parser.text_parts))[:settings_page_chars()]
    contacts = []
    for email in sorted(set(EMAIL_RE.findall(clean_text))):
        local = email.split("@", 1)[0].lower()
        if local.startswith(BUSINESS_PREFIXES):
            contacts.append({"type": "email", "value": email, "source_url": url,
                             "context": "官网公开通用商务邮箱", "confidence": 0.95})
    for phone in sorted(set(PHONE_RE.findall(clean_text))):
        contacts.append({"type": "phone", "value": " ".join(phone.split()), "source_url": url,
                         "context": "官网公开固定电话或总机", "confidence": 0.85})
    if page_type(url, parser.title) == "contact":
        contacts.append({"type": "contact_page", "value": url, "source_url": url,
                         "context": "官网联系页面", "confidence": 1.0})
        if any(word in html.lower() for word in ("<form", "inquiry", "request a quote", "询价", "留言")):
            contacts.append({"type": "contact_form", "value": url, "source_url": url,
                             "context": "官网公开表单地址，仅记录不提交", "confidence": 0.8})
    return {"url": url, "page_type": page_type(url, parser.title), "title": parser.title,
            "meta_description": parser.meta_description, "headings": parser.headings,
            "clean_text": clean_text, "content_length": len(clean_text), "fetch_status": "succeeded",
            "links": parser.links, "contacts": contacts}


def settings_page_chars() -> int:
    from app.core.config import settings
    return settings.website_max_page_chars
