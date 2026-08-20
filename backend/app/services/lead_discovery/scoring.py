LIMITS = {
    "industry_score": 20,
    "company_fit_score": 15,
    "digital_need_score": 25,
    "ai_value_score": 25,
    "contactability_score": 15,
}


def _detail(score: int, reason: str, evidence: list) -> dict:
    return {"score": score, "reason": reason, "evidence": evidence}


def score_candidate(candidate, target_industries: list[str]) -> dict:
    signal_rows = candidate.signals_json or []
    signals = {row["signal"]: bool(row["value"]) for row in signal_rows}
    evidence = []
    for row in signal_rows:
        for item in row.get("evidence", []):
            evidence.append({"evidence_text": item.get("evidence_text") or item.get("text", ""),
                             "source_url": item.get("source_url")})
    website_evidence = ([{"evidence_text": "已确认独立官方网站", "source_url": candidate.website}]
                        if candidate.website else [])
    industry_match = any(x.lower() in (candidate.industry or "").lower() for x in target_industries)
    industry = 20 if industry_match else 4
    company_fit = min(15, 3 + 4 * signals.get("has_complex_products", False)
                      + 4 * signals.get("has_customization", False)
                      + 4 * signals.get("has_product_catalog", False))
    digital = min(25, 3 * bool(website_evidence) + 5 * signals.get("has_english_site", False)
                  + 5 * signals.get("has_export_signal", False) + 4 * signals.get("has_quote_request", False)
                  + 4 * signals.get("has_inquiry_form", False) + 4 * signals.get("has_cases", False))
    ai_value = min(25, 5 * signals.get("has_complex_products", False)
                   + 5 * signals.get("has_customization", False)
                   + 5 * signals.get("has_technical_sales_need", False)
                   + 5 * signals.get("has_large_knowledge_base_value", False)
                   + 3 * signals.get("has_product_catalog", False)
                   + 2 * signals.get("has_download_center", False))
    contactability = min(15, 3 * bool(website_evidence) + 4 * bool(getattr(candidate, "contacts_json", []))
                         + 4 * signals.get("has_quote_request", False)
                         + 4 * signals.get("has_inquiry_form", False))
    scores = {
        "industry_score": _detail(industry, "目标行业匹配" if industry_match else "行业证据不足", evidence),
        "company_fit_score": _detail(company_fit, "基于产品复杂度、定制与目录信号", evidence),
        "digital_need_score": _detail(digital, "基于官网、出口、案例与询盘入口", evidence),
        "ai_value_score": _detail(ai_value, "基于复杂资料、技术销售与知识库价值", evidence),
        "contactability_score": _detail(contactability, "仅评估公开官网商务入口", evidence + website_evidence),
    }
    overall = sum(item["score"] for item in scores.values())
    return {"overall_score": overall, "grade": "High" if overall >= 80 else "Medium" if overall >= 65 else "Low",
            "details": scores}
