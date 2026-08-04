from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import ContactPoint, SuppressionEntry

def normalize_contact(value: str) -> str:
    return value.strip().lower()

def check_contact_policy(db: Session, workspace_id: str, contact_point: ContactPoint) -> tuple[bool, str]:
    blocked = db.scalar(select(SuppressionEntry).where(
        SuppressionEntry.workspace_id == workspace_id,
        SuppressionEntry.contact_type == contact_point.type,
        SuppressionEntry.contact_value == normalize_contact(contact_point.value),
    ))
    if blocked: return False, "联系方式位于禁止联系名单"
    if contact_point.consent_status == "withdrawn": return False, "联系人已撤回同意"
    if not contact_point.source_url and not contact_point.is_public_business: return False, "联系方式缺少可追溯来源或授权"
    return True, "策略检查通过"

