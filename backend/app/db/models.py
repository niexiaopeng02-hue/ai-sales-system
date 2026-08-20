from datetime import datetime
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, IdMixin, TimestampMixin, utcnow

class Workspace(Base, IdMixin, TimestampMixin):
    __tablename__ = "workspaces"
    name: Mapped[str] = mapped_column(String(200))

class User(Base, IdMixin, TimestampMixin):
    __tablename__ = "users"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(500))
    role: Mapped[str] = mapped_column(String(30), default="admin")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

class Company(Base, IdMixin, TimestampMixin):
    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("workspace_id", "normalized_name", name="uq_company_workspace_name"),)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    normalized_name: Mapped[str] = mapped_column(String(300))
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    employee_range: Mapped[str | None] = mapped_column(String(80), nullable=True)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    crm_status: Mapped[str] = mapped_column(String(30), default="prospect", index=True)
    contact_status: Mapped[str] = mapped_column(String(30), default="unknown", index=True)
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)

class CompanySource(Base, IdMixin):
    __tablename__ = "company_sources"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    source_type: Mapped[str] = mapped_column(String(30))
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    raw_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class Contact(Base, IdMixin, TimestampMixin):
    __tablename__ = "contacts"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(150), nullable=True)
    department: Mapped[str | None] = mapped_column(String(150), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="active")

class ContactPoint(Base, IdMixin, TimestampMixin):
    __tablename__ = "contact_points"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    type: Mapped[str] = mapped_column(String(30))
    value: Mapped[str] = mapped_column(String(500))
    is_public_business: Mapped[bool] = mapped_column(Boolean, default=False)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")
    consent_status: Mapped[str] = mapped_column(String(30), default="unknown")
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class Offer(Base, IdMixin, TimestampMixin):
    __tablename__ = "offers"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(250))
    target_industry: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str] = mapped_column(Text)
    pain_points_json: Mapped[list] = mapped_column(JSON, default=list)
    selling_points_json: Mapped[list] = mapped_column(JSON, default=list)
    price_range: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="active")

class LeadDiscoveryCampaign(Base, IdMixin, TimestampMixin):
    __tablename__ = "lead_discovery_campaigns"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(250))
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)
    target_market: Mapped[str | None] = mapped_column(String(300), nullable=True)
    target_industries: Mapped[list] = mapped_column(JSON, default=list)
    target_regions: Mapped[list] = mapped_column(JSON, default=list)
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    excluded_keywords: Mapped[list] = mapped_column(JSON, default=list)
    min_score: Mapped[int] = mapped_column(Integer, default=65)
    daily_limit: Mapped[int] = mapped_column(Integer, default=20)
    source_mode: Mapped[str] = mapped_column(String(30), default="mock")
    max_search_queries: Mapped[int] = mapped_column(Integer, default=5)
    max_candidates: Mapped[int] = mapped_column(Integer, default=30)
    max_research_candidates: Mapped[int] = mapped_column(Integer, default=20)
    max_research_pages: Mapped[int] = mapped_column(Integer, default=10)
    schedule_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    schedule_frequency: Mapped[str] = mapped_column(String(20), default="manual")
    schedule_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    schedule_weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class LeadCandidate(Base, IdMixin, TimestampMixin):
    __tablename__ = "lead_candidates"
    __table_args__ = (UniqueConstraint("campaign_id", "normalized_name", "domain", name="uq_lead_candidate_identity"),)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("lead_discovery_campaigns.id", ondelete="CASCADE"), index=True)
    company_name: Mapped[str] = mapped_column(String(300))
    normalized_name: Mapped[str] = mapped_column(String(300), index=True)
    website: Mapped[str | None] = mapped_column(String(500), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_type: Mapped[str] = mapped_column(String(30), default="mock")
    discovery_evidence: Mapped[list] = mapped_column(JSON, default=list)
    source_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    research_data: Mapped[dict] = mapped_column(JSON, default=dict)
    pages_json: Mapped[list] = mapped_column(JSON, default=list)
    contacts_json: Mapped[list] = mapped_column(JSON, default=list)
    identity_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    identity_evidence: Mapped[list] = mapped_column(JSON, default=list)
    robots_allowed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    robots_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    research_status: Mapped[str] = mapped_column(String(30), default="pending")
    qualification_status: Mapped[str] = mapped_column(String(30), default="pending")
    overall_score: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    industry_score: Mapped[int] = mapped_column(Integer, default=0)
    company_fit_score: Mapped[int] = mapped_column(Integer, default=0)
    digital_need_score: Mapped[int] = mapped_column(Integer, default=0)
    ai_value_score: Mapped[int] = mapped_column(Integer, default=0)
    contactability_score: Mapped[int] = mapped_column(Integer, default=0)
    score_details: Mapped[dict] = mapped_column(JSON, default=dict)
    recommended_product_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id"), nullable=True)
    recommended_product_name: Mapped[str | None] = mapped_column(String(250), nullable=True)
    product_fit_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    product_fit_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    pain_points: Mapped[list] = mapped_column(JSON, default=list)
    fit_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    risk_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    website_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    business_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    export_signals: Mapped[list] = mapped_column(JSON, default=list)
    automation_signals: Mapped[list] = mapped_column(JSON, default=list)
    knowledge_base_signals: Mapped[list] = mapped_column(JSON, default=list)
    signals_json: Mapped[list] = mapped_column(JSON, default=list)
    duplicate_company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id"), nullable=True)
    duplicate_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="new", index=True)
    researched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    imported_company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id"), nullable=True)
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manual_quality: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    manual_quality_note: Mapped[str | None] = mapped_column(Text, nullable=True)

class CompanyAnalysis(Base, IdMixin):
    __tablename__ = "company_analyses"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(30))
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recommended_offer_id: Mapped[str | None] = mapped_column(ForeignKey("offers.id"), nullable=True)
    recommended_offer: Mapped[str | None] = mapped_column(String(250), nullable=True)
    pain_points_json: Mapped[list] = mapped_column(JSON, default=list)
    sales_strategy_json: Mapped[list] = mapped_column(JSON, default=list)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    input_snapshot_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class Campaign(Base, IdMixin, TimestampMixin):
    __tablename__ = "campaigns"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(250))
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"))
    target_rule_json: Mapped[dict] = mapped_column(JSON, default=dict)
    channel: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default="draft")
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)

class CampaignLead(Base, IdMixin, TimestampMixin):
    __tablename__ = "campaign_leads"
    __table_args__ = (UniqueConstraint("campaign_id", "company_id", name="uq_campaign_company"),)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_point_id: Mapped[str | None] = mapped_column(ForeignKey("contact_points.id"), nullable=True)
    lead_status: Mapped[str] = mapped_column(String(40), default="discovered")
    priority: Mapped[int] = mapped_column(Integer, default=0)
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    next_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class SalesDraft(Base, IdMixin, TimestampMixin):
    __tablename__ = "sales_drafts"
    campaign_lead_id: Mapped[str | None] = mapped_column(ForeignKey("campaign_leads.id"), nullable=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"))
    channel: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(30), default="draft")
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outreach_campaign_id: Mapped[str | None] = mapped_column(ForeignKey("outreach_campaigns.id"), nullable=True, index=True)
    follow_up_sequence_id: Mapped[str | None] = mapped_column(ForeignKey("follow_up_sequences.id"), nullable=True, index=True)
    follow_up_step: Mapped[int] = mapped_column(Integer, default=0)

class Interaction(Base, IdMixin):
    __tablename__ = "interactions"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    campaign_lead_id: Mapped[str | None] = mapped_column(ForeignKey("campaign_leads.id"), nullable=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    channel: Mapped[str] = mapped_column(String(30))
    direction: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(String(100), nullable=True)
    external_message_id: Mapped[str | None] = mapped_column(String(300), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class FollowUpTask(Base, IdMixin, TimestampMixin):
    __tablename__ = "follow_up_tasks"
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    campaign_lead_id: Mapped[str | None] = mapped_column(ForeignKey("campaign_leads.id"), nullable=True)
    action_type: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class ConsentRecord(Base, IdMixin):
    __tablename__ = "consent_records"
    contact_point_id: Mapped[str] = mapped_column(ForeignKey("contact_points.id", ondelete="CASCADE"), index=True)
    consent_type: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(30))
    source: Mapped[str] = mapped_column(String(100))
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class SuppressionEntry(Base, IdMixin):
    __tablename__ = "suppression_entries"
    __table_args__ = (UniqueConstraint("workspace_id", "contact_type", "contact_value", name="uq_suppression"),)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    contact_type: Mapped[str] = mapped_column(String(30))
    contact_value: Mapped[str] = mapped_column(String(500))
    reason: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class EmailAccount(Base, IdMixin, TimestampMixin):
    __tablename__ = "email_accounts"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    email_address: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    smtp_host: Mapped[str] = mapped_column(String(300))
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_username: Mapped[str] = mapped_column(String(320))
    smtp_password_env_key: Mapped[str] = mapped_column(String(200))
    smtp_use_tls: Mapped[bool] = mapped_column(Boolean, default=True)
    imap_host: Mapped[str] = mapped_column(String(300))
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    imap_username: Mapped[str] = mapped_column(String(320))
    imap_password_env_key: Mapped[str] = mapped_column(String(200))
    imap_use_ssl: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class OutreachCampaign(Base, IdMixin, TimestampMixin):
    __tablename__ = "outreach_campaigns"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(250))
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("offers.id"))
    min_lead_score: Mapped[int] = mapped_column(Integer, default=80)
    allowed_industries: Mapped[list] = mapped_column(JSON, default=list)
    daily_send_limit: Mapped[int] = mapped_column(Integer, default=10)
    followup_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    followup_days: Mapped[list] = mapped_column(JSON, default=lambda: [0, 3, 7, 14])
    auto_approve_followups: Mapped[bool] = mapped_column(Boolean, default=False)
    sender_account_id: Mapped[str] = mapped_column(ForeignKey("email_accounts.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class FollowUpSequence(Base, IdMixin, TimestampMixin):
    __tablename__ = "follow_up_sequences"
    __table_args__ = (UniqueConstraint("campaign_id", "company_id", name="uq_outreach_campaign_company"),)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    recipient_email: Mapped[str] = mapped_column(String(320), index=True)
    domain: Mapped[str] = mapped_column(String(300), index=True)
    status: Mapped[str] = mapped_column(String(30), default="awaiting_approval", index=True)
    current_step: Mapped[int] = mapped_column(Integer, default=0)
    next_follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    stop_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

class OutreachMessage(Base, IdMixin):
    __tablename__ = "outreach_messages"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key", name="uq_outreach_message_idempotency"),
        UniqueConstraint("direction", "draft_id", name="uq_outreach_message_draft_direction"),
    )
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    draft_id: Mapped[str | None] = mapped_column(ForeignKey("sales_drafts.id"), nullable=True, index=True)
    email_account_id: Mapped[str] = mapped_column(ForeignKey("email_accounts.id"), index=True)
    sequence_id: Mapped[str | None] = mapped_column(ForeignKey("follow_up_sequences.id"), nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(20), index=True)
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    recipient_email: Mapped[str] = mapped_column(String(320), index=True)
    sender_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(500), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(500), nullable=True, unique=True)
    in_reply_to: Mapped[str | None] = mapped_column(String(500), nullable=True, index=True)
    references: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class ReplyIntent(Base, IdMixin):
    __tablename__ = "reply_intents"
    message_id: Mapped[str] = mapped_column(ForeignKey("outreach_messages.id", ondelete="CASCADE"), unique=True, index=True)
    intent: Mapped[str] = mapped_column(String(40), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    summary: Mapped[str] = mapped_column(Text)
    recommended_next_action: Mapped[str] = mapped_column(Text)
    needs_human: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class Job(Base, IdMixin):
    __tablename__ = "jobs"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    job_type: Mapped[str] = mapped_column(String(50))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    input_json: Mapped[dict] = mapped_column(JSON, default=dict)
    output_json: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), nullable=True, unique=True)

class AuditLog(Base, IdMixin):
    __tablename__ = "audit_logs"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class AICall(Base, IdMixin):
    __tablename__ = "ai_calls"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(120))
    prompt_version: Mapped[str] = mapped_column(String(30))
    operation: Mapped[str] = mapped_column(String(50))
    input_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    result_json: Mapped[dict] = mapped_column(JSON, default=dict)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30))
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

Index("ix_company_workspace_filters", Company.workspace_id, Company.crm_status, Company.industry, Company.region)
