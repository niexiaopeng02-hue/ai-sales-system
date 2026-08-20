from datetime import datetime, timezone


SIGNAL_NAMES = [
    "has_english_site", "has_export_signal", "has_oem_signal", "has_odm_signal",
    "has_quote_request", "has_inquiry_form", "has_product_catalog", "has_download_center",
    "has_cases", "has_complex_products", "has_customization", "has_technical_sales_need",
    "has_large_knowledge_base_value",
]


def research_candidate(candidate, profile: str | None = None) -> dict:
    profile = profile or "medium"
    if profile == "error":
        raise RuntimeError("Mock 官网研究失败场景")
    high = profile == "high"
    medium = profile == "medium"
    enabled = {
        "has_english_site": high,
        "has_export_signal": high,
        "has_oem_signal": high,
        "has_odm_signal": high,
        "has_quote_request": high or medium,
        "has_inquiry_form": high or medium,
        "has_product_catalog": high or medium,
        "has_download_center": high,
        "has_cases": high or medium,
        "has_complex_products": high or medium,
        "has_customization": high,
        "has_technical_sales_need": high or medium,
        "has_large_knowledge_base_value": high,
    }
    signals = [{
        "signal": name,
        "value": enabled[name],
        "evidence": ([{
            "text": f"Mock 研究证据：{name}",
            "source_url": candidate.source_url or candidate.website,
        }] if enabled[name] else []),
    } for name in SIGNAL_NAMES]
    return {
        "website_summary": "Mock 有限页面研究：产品、方案、案例、FAQ、联系页；最多 8 个页面。",
        "business_summary": "设备或制造业务候选；结果仅用于本地 Mock 流程验证。",
        "pain_points": (["型号和参数较多", "售前技术咨询重复", "资料分散"] if high else
                        ["需要进一步确认资料量"] if medium else ["公开证据不足"]),
        "export_signals": ["英文站", "海外市场", "OEM/ODM"] if high else [],
        "automation_signals": ["非标定制", "复杂参数"] if high else (["复杂产品"] if medium else []),
        "knowledge_base_signals": ["产品目录", "下载中心", "案例", "FAQ"] if high else
                                  (["产品目录", "案例"] if medium else []),
        "signals_json": signals,
        "researched_at": datetime.now(timezone.utc),
    }
