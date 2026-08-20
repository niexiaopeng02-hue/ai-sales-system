import json
import re

from openai import OpenAI
from pydantic import BaseModel, Field

from app.core.config import settings


class Evidence(BaseModel):
    evidence_text: str
    source_url: str


class ResearchSignal(BaseModel):
    signal: str
    value: bool
    evidence: list[Evidence] = []


class CompanyResearchResult(BaseModel):
    company_name: str | None = None
    company_name_en: str | None = None
    industry: str | None = None
    sub_industries: list[str] = []
    main_products: list[str] = []
    applications: list[str] = []
    target_customers: list[str] = []
    company_summary: str | None = None
    export_markets: list[str] = []
    pain_points: list[str] = []
    signals: list[ResearchSignal] = Field(default_factory=list)


SIGNAL_KEYWORDS = {
    "has_english_site": ("english", "en/", "global"),
    "has_export_signal": ("export", "overseas", "全球", "出口", "海外"),
    "has_oem_signal": ("oem",), "has_odm_signal": ("odm",),
    "has_quote_request": ("request a quote", "get quote", "询价", "报价"),
    "has_inquiry_form": ("inquiry", "contact form", "在线留言", "联系我们"),
    "has_product_catalog": ("catalog", "产品中心", "products"),
    "has_download_center": ("download", "manual", "资料下载", "说明书"),
    "has_cases": ("case", "案例", "application"), "has_faq": ("faq", "常见问题"),
    "has_complex_products": ("parameter", "specification", "technical data", "技术参数", "型号"),
    "has_customization": ("custom", "customized", "non-standard", "定制", "非标"),
    "has_technical_sales_need": ("technical support", "engineer", "方案", "选型", "技术支持"),
    "has_large_knowledge_base_value": ("catalog", "download", "manual", "faq", "产品中心", "资料下载"),
}


def _first_evidence(pages: list[dict], words: tuple[str, ...]) -> list[Evidence]:
    for page in pages:
        text = page.get("clean_text", "")
        lower = text.lower()
        for word in words:
            index = lower.find(word.lower())
            if index >= 0:
                start, end = max(0, index - 80), min(len(text), index + len(word) + 120)
                return [Evidence(evidence_text=" ".join(text[start:end].split()), source_url=page["url"])]
    return []


class MockWebsiteResearchProvider:
    model = "mock-website-research-v2"

    def analyze(self, input_data: dict) -> CompanyResearchResult:
        pages = input_data["pages"]
        signals = []
        for name, words in SIGNAL_KEYWORDS.items():
            evidence = _first_evidence(pages, words)
            signals.append(ResearchSignal(signal=name, value=bool(evidence), evidence=evidence))
        product_headings = []
        for page in pages:
            if page.get("page_type") == "products":
                product_headings.extend(row["text"] for row in page.get("headings", []) if len(row["text"]) <= 100)
        evidence_count = sum(signal.value for signal in signals)
        return CompanyResearchResult(
            company_name=input_data.get("candidate", {}).get("company_name"),
            industry=input_data.get("candidate", {}).get("industry"),
            main_products=list(dict.fromkeys(product_headings))[:12],
            company_summary=("；".join(page.get("meta_description", "") for page in pages
                                      if page.get("meta_description"))[:1000] or None),
            pain_points=(["公开产品和技术资料较多，可能存在知识检索与售前答疑成本"] if evidence_count >= 4 else []),
            signals=signals,
        )


class OpenAIWebsiteResearchProvider:
    def __init__(self):
        if not settings.openai_api_key:
            raise RuntimeError("未配置 OPENAI_API_KEY")
        self.client = OpenAI(api_key=settings.openai_api_key)
        self.model = settings.openai_model

    def analyze(self, input_data: dict) -> CompanyResearchResult:
        response = self.client.responses.parse(
            model=self.model, reasoning={"effort": "low"},
            input=[{"role": "system", "content": (
                "你是严格基于证据的企业官网研究助手。只依据输入的网站页面，未知返回 null 或空数组；"
                "禁止补充常识、编造出口国家、客户数量、公司规模或联系方式。每个 true 信号必须引用"
                "输入中的 source_url 和原文证据；推荐结论只描述可验证事实。")},
                   {"role": "user", "content": json.dumps(input_data, ensure_ascii=False)}],
            text_format=CompanyResearchResult,
        )
        if not response.output_parsed:
            raise RuntimeError("OpenAI 未返回可验证的结构化官网研究")
        result = response.output_parsed
        valid_urls = {page["url"] for page in input_data["pages"]}
        result.signals = [signal for signal in result.signals if signal.signal in SIGNAL_KEYWORDS]
        for signal in result.signals:
            signal.evidence = [item for item in signal.evidence if item.source_url in valid_urls]
            signal.value = signal.value and bool(signal.evidence)
        present = {signal.signal for signal in result.signals}
        result.signals.extend(ResearchSignal(signal=name, value=False) for name in SIGNAL_KEYWORDS if name not in present)
        return result


def get_website_research_provider():
    mode = (settings.ai_provider or settings.llm_provider).lower()
    return OpenAIWebsiteResearchProvider() if mode == "openai" else MockWebsiteResearchProvider()


def identity_result(candidate: dict, pages: list[dict]) -> tuple[float, list[dict]]:
    name = candidate.get("company_name") or ""
    stem = re.sub(r"(股份有限公司|有限责任公司|有限公司|集团)$", "", name)
    for page in pages:
        haystack = f"{page.get('title', '')}\n{page.get('clean_text', '')}"
        if name and name in haystack:
            return 0.98, [{"evidence_text": name, "source_url": page["url"]}]
        if len(stem) >= 4 and stem in haystack:
            return 0.85, [{"evidence_text": stem, "source_url": page["url"]}]
    title = pages[0].get("title", "") if pages else ""
    return (0.55 if title else 0.2), ([{"evidence_text": title, "source_url": pages[0]["url"]}] if title else [])
