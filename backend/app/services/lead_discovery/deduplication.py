import re
from urllib.parse import urlparse

from sqlalchemy import select

from app.db.models import Company, LeadCandidate
from app.services.common import normalize_company_name


LEGAL_SUFFIXES = ("股份有限公司", "有限责任公司", "有限公司", "集团")


def normalize_domain(url: str | None) -> str | None:
    if not url:
        return None
    value = url if "://" in url else f"https://{url}"
    host = (urlparse(value).hostname or "").lower().removeprefix("www.")
    return host or None


def company_stem(name: str) -> str:
    value = normalize_company_name(name)
    for suffix in LEGAL_SUFFIXES:
        if value.endswith(suffix):
            return value[: -len(suffix)]
    return re.sub(r"\s+", "", value)


def detect_duplicate(db, workspace_id: str, name: str, website: str | None, exclude_candidate_id=None):
    domain = normalize_domain(website)
    companies = db.scalars(select(Company).where(Company.workspace_id == workspace_id)).all()
    for company in companies:
        if domain and normalize_domain(company.website) == domain:
            return company.id, f"官网 domain 完全相同：{domain}"
    normalized = normalize_company_name(name)
    for company in companies:
        if company.normalized_name == normalized:
            return company.id, "标准化企业全称完全相同"
    stem = company_stem(name)
    for company in companies:
        if stem and company_stem(company.name) == stem:
            return company.id, "企业名称去除法定后缀后相同，需人工确认"
    stmt = select(LeadCandidate).where(LeadCandidate.workspace_id == workspace_id)
    if exclude_candidate_id:
        stmt = stmt.where(LeadCandidate.id != exclude_candidate_id)
    for candidate in db.scalars(stmt).all():
        if domain and candidate.domain == domain:
            return None, f"与候选 {candidate.id} 的 domain 相同"
        if candidate.normalized_name == normalized:
            return None, f"与候选 {candidate.id} 的标准化全称相同"
    return None, None
