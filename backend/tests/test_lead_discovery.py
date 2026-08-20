from types import SimpleNamespace

from sqlalchemy import func, select

from app.db.models import Company, CompanySource, Interaction, SalesDraft
from app.db.session import SessionLocal
from app.services.lead_discovery.deduplication import (company_stem, detect_duplicate,
                                                       normalize_domain)
from app.services.lead_discovery.product_matching import match_product
from app.services.lead_discovery.scoring import LIMITS, score_candidate
from app.workers.tasks import run_job


def campaign_payload(name="机械自动化设备企业 E2E"):
    return {
        "name": name, "status": "draft", "target_market": "设备制造",
        "target_industries": ["包装机械", "自动化设备"], "target_regions": ["华东"],
        "keywords": ["产品中心"], "excluded_keywords": ["贸易"], "min_score": 65,
        "daily_limit": 10, "source_mode": "mock",
    }


def create_kb_offer(client, auth):
    return client.post("/offers", headers=auth, json={
        "name": "设备制造企业AI知识库", "target_industry": "设备制造",
        "description": "可追溯知识问答", "pain_points_json": [], "selling_points_json": [],
        "status": "active",
    }).json()


def test_campaign_create_update_and_invalid_status(client, auth):
    created = client.post("/lead-discovery/campaigns", headers=auth, json=campaign_payload("测试任务"))
    assert created.status_code == 201
    changed = client.patch(f"/lead-discovery/campaigns/{created.json()['id']}", headers=auth,
                           json={"status": "paused", "min_score": 70})
    assert changed.json()["status"] == "paused" and changed.json()["min_score"] == 70
    assert client.patch(f"/lead-discovery/campaigns/{created.json()['id']}", headers=auth,
                        json={"status": "invalid"}).status_code == 422


def test_mock_pipeline_candidate_states_and_safe_import(client, auth):
    create_kb_offer(client, auth)
    original = client.post("/companies", headers=auth, json={
        "name": "演示·恒川包装机械有限公司", "industry": "包装机械",
        "website": "https://example.invalid", "description": "existing", "crm_status": "prospect",
    }).json()
    campaign = client.post("/lead-discovery/campaigns", headers=auth, json=campaign_payload()).json()
    queued = client.post(f"/lead-discovery/campaigns/{campaign['id']}/run", headers=auth)
    assert queued.status_code == 202 and queued.json()["status"] == "queued"
    output = run_job(queued.json()["id"])
    assert output["found_count"] == 10 and output["qualified_count"] == 7
    assert output["duplicate_count"] == 1 and output["error_count"] == 1
    assert output["researched_count"] == 8 and output["search_queries"] == ["mock campaign"]
    assert output["search_result_count"] == 10 and output["official_site_count"] == 10
    assert output["identity_confirmed_count"] == 8 and output["research_success_count"] == 8
    assert output["high_score_count"] == 4 and output["official_site_rate"] == 1
    assert output["research_success_rate"] > 0 and output["qualification_rate"] > 0
    assert client.get(f"/jobs/{queued.json()['id']}", headers=auth).json()["status"] == "completed"

    candidates = client.get("/lead-discovery/candidates?page_size=100", headers=auth).json()["items"]
    statuses = {status: sum(x["status"] == status for x in candidates)
                for status in {x["status"] for x in candidates}}
    assert statuses == {"qualified": 7, "rejected": 1, "duplicate": 1, "error": 1}
    duplicate = next(x for x in candidates if x["status"] == "duplicate")
    assert duplicate["duplicate_company_id"] == original["id"] and duplicate["duplicate_reason"]
    assert client.post(f"/lead-discovery/candidates/{duplicate['id']}/import", headers=auth).status_code == 409

    qualified = next(x for x in candidates if x["status"] == "qualified")
    quality = client.patch(f"/lead-discovery/candidates/{qualified['id']}/quality", headers=auth,
        json={"manual_quality": "good", "manual_quality_note": "官网主体与目标行业一致"})
    assert quality.status_code == 200 and quality.json()["manual_quality"] == "good"
    assert quality.json()["overall_score"] == qualified["overall_score"]
    detail = client.get(f"/lead-discovery/candidates/{qualified['id']}", headers=auth).json()
    assert detail["score_details"]["industry_score"]["evidence"]
    rescored = client.post(f"/lead-discovery/candidates/{qualified['id']}/re-score", headers=auth)
    assert rescored.status_code == 200 and rescored.json()["overall_score"] >= 65
    imported = client.post(f"/lead-discovery/candidates/{qualified['id']}/import", headers=auth)
    assert imported.status_code == 201 and imported.json()["created"] is True

    with SessionLocal() as db:
        old = db.get(Company, original["id"])
        assert old.description == "existing"
        new_id = imported.json()["company_id"]
        assert db.scalar(select(func.count()).select_from(CompanySource).where(
            CompanySource.company_id == new_id, CompanySource.source_type == "lead_discovery")) == 1
        assert db.scalar(select(func.count()).select_from(SalesDraft)) == 0
        assert db.scalar(select(func.count()).select_from(Interaction)) == 0


def test_candidate_research_error_can_be_retried(client, auth):
    create_kb_offer(client, auth)
    campaign = client.post("/lead-discovery/campaigns", headers=auth,
                           json=campaign_payload("研究重试任务")).json()
    job = client.post(f"/lead-discovery/campaigns/{campaign['id']}/run", headers=auth).json()
    run_job(job["id"])
    candidate = next(x for x in client.get("/lead-discovery/candidates?page_size=100", headers=auth).json()["items"]
                     if x["status"] == "error")
    retried = client.post(f"/lead-discovery/candidates/{candidate['id']}/research", headers=auth)
    assert retried.status_code == 200 and retried.json()["research_status"] == "completed"


def signal_candidate(profile):
    flags = {
        "high": {"has_english_site", "has_export_signal", "has_quote_request", "has_inquiry_form",
                 "has_product_catalog", "has_download_center", "has_cases", "has_complex_products",
                 "has_customization", "has_technical_sales_need", "has_large_knowledge_base_value"},
        "medium": {"has_quote_request", "has_inquiry_form", "has_product_catalog", "has_cases",
                   "has_complex_products", "has_technical_sales_need"},
        "low": set(),
    }[profile]
    rows = [{"signal": name, "value": name in flags,
             "evidence": [{"text": name, "source_url": "https://example.invalid"}] if name in flags else []}
            for name in {x for values in [flags] for x in values} | {"has_product_catalog"}]
    return SimpleNamespace(industry="包装机械" if profile != "low" else "商贸", website="https://example.invalid",
                           signals_json=rows)


def test_scoring_high_medium_low_and_dimension_limits():
    scores = [score_candidate(signal_candidate(profile), ["包装机械"])
              for profile in ("high", "medium", "low")]
    assert scores[0]["grade"] == "High" and scores[0]["overall_score"] <= 100
    assert scores[1]["grade"] == "Medium" and 65 <= scores[1]["overall_score"] <= 79
    assert scores[2]["grade"] == "Low" and scores[2]["overall_score"] < 65
    for result in scores:
        assert all(result["details"][key]["score"] <= limit for key, limit in LIMITS.items())


def test_dedup_url_variants_exact_name_and_suspected_name(client, auth):
    company = client.post("/companies", headers=auth, json={
        "name": "华东智能装备股份有限公司", "website": "https://www.example.com/", "crm_status": "prospect",
    }).json()
    assert normalize_domain("http://example.com/path/") == "example.com"
    assert normalize_domain("https://www.EXAMPLE.com/") == "example.com"
    assert company_stem("华东智能装备股份有限公司") == company_stem("华东智能装备有限公司")
    with SessionLocal() as db:
        assert detect_duplicate(db, company["workspace_id"], "完全不同名称", "http://example.com/path")[0] == company["id"]
        assert detect_duplicate(db, company["workspace_id"], "华东智能装备股份有限公司", None)[0] == company["id"]
        dup_id, reason = detect_duplicate(db, company["workspace_id"], "华东智能装备有限公司", None)
        assert dup_id == company["id"] and "法定后缀" in reason


def test_product_matching_high_low_and_no_product(client, auth):
    with SessionLocal() as db:
        user_company = client.post("/companies", headers=auth, json={"name": "占位企业", "crm_status": "prospect"}).json()
        high = signal_candidate("high")
        assert match_product(db, user_company["workspace_id"], high)["product_id"] is None
    offer = create_kb_offer(client, auth)
    with SessionLocal() as db:
        assert match_product(db, user_company["workspace_id"], signal_candidate("high"))["product_id"] == offer["id"]
        assert match_product(db, user_company["workspace_id"], signal_candidate("low"))["product_id"] is None
