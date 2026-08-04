import re
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import AuditLog, Company

def normalize_company_name(name: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]", "", name).lower().strip()

def audit(db: Session, user, action: str, entity_type: str, entity_id: str | None, details: dict | None = None):
    db.add(AuditLog(workspace_id=user.workspace_id, user_id=user.id, action=action, entity_type=entity_type, entity_id=entity_id, details_json=details or {}))

def workspace_company(db: Session, user, company_id: str) -> Company:
    company = db.scalar(select(Company).where(Company.id == company_id, Company.workspace_id == user.workspace_id))
    if not company:
        from fastapi import HTTPException
        raise HTTPException(404, "企业不存在")
    return company

def as_dict(obj) -> dict:
    values = {column.name: getattr(obj, column.name) for column in obj.__table__.columns}
    return {key: value.isoformat() if hasattr(value, "isoformat") else value for key, value in values.items()}
