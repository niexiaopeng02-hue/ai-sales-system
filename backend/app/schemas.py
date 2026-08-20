from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)

class UserOut(ORMModel):
    id: str; workspace_id: str; email: str; role: str; is_active: bool

class CompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    industry: str | None = None
    region: str | None = None
    employee_range: str | None = None
    website: str | None = None
    description: str | None = None
    crm_status: Literal["prospect", "qualified", "opportunity", "won", "lost", "archived"] = "prospect"
    owner_user_id: str | None = None

class CompanyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    industry: str | None = None; region: str | None = None; employee_range: str | None = None
    website: str | None = None; description: str | None = None
    crm_status: Literal["prospect", "qualified", "opportunity", "won", "lost", "archived"] | None = None
    owner_user_id: str | None = None; archived: bool | None = None

class ContactIn(BaseModel):
    company_id: str; name: str = Field(min_length=1, max_length=200)
    job_title: str | None = None; department: str | None = None; status: str = "active"

class ContactPointIn(BaseModel):
    company_id: str; contact_id: str | None = None
    type: Literal["email", "phone", "wechat", "form", "linkedin", "other"]
    value: str = Field(min_length=1, max_length=500)
    is_public_business: bool = False
    source_url: str | None = None
    verification_status: Literal["unverified", "verified", "invalid"] = "unverified"
    consent_status: Literal["unknown", "granted", "withdrawn"] = "unknown"
    @model_validator(mode="after")
    def source_required(self):
        if self.verification_status == "verified" and not self.source_url:
            raise ValueError("标记为已验证的联系方式必须提供来源 URL")
        return self

class OfferIn(BaseModel):
    name: str; target_industry: str | None = None; description: str
    pain_points_json: list[str] = []; selling_points_json: list[str] = []
    price_range: str | None = None; status: str = "active"

class CampaignIn(BaseModel):
    name: str; offer_id: str; target_rule_json: dict = {}; channel: str; status: str = "draft"; requires_approval: bool = True

class CampaignLeadIn(BaseModel):
    company_id: str; contact_point_id: str | None = None; priority: int = Field(default=0, ge=0, le=100)

class LeadDiscoveryCampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=250)
    status: Literal["draft", "active", "paused", "completed"] = "draft"
    target_market: str | None = None
    target_industries: list[str] = []
    target_regions: list[str] = []
    keywords: list[str] = []
    excluded_keywords: list[str] = []
    min_score: int = Field(default=65, ge=0, le=100)
    daily_limit: int = Field(default=20, ge=1, le=100)
    source_mode: Literal["mock", "search", "directory", "custom"] = "mock"

class LeadDiscoveryCampaignPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=250)
    status: Literal["draft", "active", "paused", "completed"] | None = None
    target_market: str | None = None
    target_industries: list[str] | None = None
    target_regions: list[str] | None = None
    keywords: list[str] | None = None
    excluded_keywords: list[str] | None = None
    min_score: int | None = Field(default=None, ge=0, le=100)
    daily_limit: int | None = Field(default=None, ge=1, le=100)
    source_mode: Literal["mock", "search", "directory", "custom"] | None = None

class LeadCandidateBulkImport(BaseModel):
    candidate_ids: list[str] = Field(min_length=1, max_length=100)

class AnalysisRequest(BaseModel):
    company_id: str; idempotency_key: str | None = None

class DraftRequest(BaseModel):
    company_id: str; offer_id: str; channel: Literal["email", "wechat", "linkedin", "phone"]
    contact_id: str | None = None; campaign_lead_id: str | None = None; idempotency_key: str | None = None

class DraftEdit(BaseModel):
    subject: str | None = Field(default=None, max_length=300); content: str = Field(min_length=1, max_length=10000)

class DecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]

class InteractionIn(BaseModel):
    company_id: str; campaign_lead_id: str | None = None; contact_id: str | None = None
    channel: str; direction: Literal["inbound", "outbound"]; content: str
    result: str | None = None; external_message_id: str | None = None; occurred_at: datetime | None = None

class FollowUpIn(BaseModel):
    company_id: str; campaign_lead_id: str | None = None; action_type: str; title: str
    description: str | None = None; scheduled_at: datetime; status: str = "pending"; assigned_to: str | None = None

class FollowUpPatch(BaseModel):
    title: str | None = None; description: str | None = None; scheduled_at: datetime | None = None
    status: Literal["pending", "completed", "cancelled"] | None = None; assigned_to: str | None = None

class ConsentIn(BaseModel):
    contact_point_id: str; consent_type: str; status: Literal["granted", "withdrawn"]
    source: str; evidence: str | None = None; occurred_at: datetime | None = None

class SuppressionIn(BaseModel):
    contact_type: str; contact_value: str; reason: str

class AnalysisOutput(BaseModel):
    score: int = Field(ge=0, le=100)
    recommended_offer: str
    recommended_offer_id: str | None = None
    pain_points: list[str] = Field(min_length=1, max_length=8)
    sales_strategy: list[str] = Field(min_length=1, max_length=8)
    evidence: list[str] = Field(min_length=1, max_length=10)
    confidence: float = Field(ge=0, le=1)

class SalesContentOutput(BaseModel):
    subject: str | None = Field(default=None, max_length=200)
    content: str = Field(min_length=1, max_length=5000)

class Page(BaseModel):
    items: list[dict]; total: int; page: int; page_size: int

class ErrorDetail(BaseModel):
    code: str; message: str; details: object | None = None

class ErrorResponse(BaseModel):
    error: ErrorDetail
