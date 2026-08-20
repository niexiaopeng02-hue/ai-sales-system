from sqlalchemy import select

from app.db.models import Offer


def match_product(db, workspace_id: str, candidate) -> dict:
    offers = db.scalars(select(Offer).where(Offer.workspace_id == workspace_id, Offer.status == "active")).all()
    signals = {row["signal"]: bool(row["value"]) for row in (candidate.signals_json or [])}
    fit = (20 * signals.get("has_complex_products", False) + 15 * signals.get("has_customization", False)
           + 15 * signals.get("has_technical_sales_need", False)
           + 20 * signals.get("has_large_knowledge_base_value", False)
           + 10 * signals.get("has_product_catalog", False)
           + 10 * signals.get("has_download_center", False) + 10 * signals.get("has_cases", False))
    export_fit = (25 * signals.get("has_export_signal", False) + 15 * signals.get("has_english_site", False)
                  + 15 * signals.get("has_oem_signal", False) + 15 * signals.get("has_odm_signal", False)
                  + 15 * signals.get("has_quote_request", False) + 15 * signals.get("has_inquiry_form", False))
    knowledge = next((x for x in offers if x.name == "设备制造企业AI知识库"), None)
    foreign = next((x for x in offers if x.name == "AI外贸销售自动化系统"), None)
    product, selected_fit, reason = (foreign, export_fit, "出口、英文站、OEM/ODM 与询盘证据支持外贸销售流程场景") \
        if foreign and export_fit > fit else (knowledge, fit, "复杂产品、技术销售、产品目录和知识资料信号支持知识库场景")
    if not product or selected_fit < 45:
        return {"product_id": None, "product_name": None, "score": max(fit, export_fit),
                "reason": "没有可用产品或官网知识与技术销售证据不足"}
    return {"product_id": product.id, "product_name": product.name, "score": min(100, selected_fit),
            "reason": reason}
