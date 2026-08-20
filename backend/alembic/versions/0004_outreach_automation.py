"""add outreach, reply automation and lead quality fields"""

import sqlalchemy as sa
from alembic import op

revision = "0004_outreach_automation"
down_revision = "0003_real_lead_discovery"
branch_labels = None
depends_on = None


def _add_columns(table, columns):
    existing = {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}
    for column in columns:
        if column.name not in existing:
            op.add_column(table, column)


def upgrade():
    inspector = sa.inspect(op.get_bind())
    _add_columns("companies", [sa.Column("contact_status", sa.String(30), nullable=False, server_default="unknown")])
    _add_columns("lead_discovery_campaigns", [sa.Column("max_research_candidates", sa.Integer(), nullable=False, server_default="20")])
    _add_columns("lead_candidates", [
        sa.Column("manual_quality", sa.String(20), nullable=True),
        sa.Column("manual_quality_note", sa.Text(), nullable=True),
    ])
    tables = set(inspector.get_table_names())
    if "email_accounts" not in tables:
        op.create_table("email_accounts",
            sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(160), nullable=False), sa.Column("email_address", sa.String(320), nullable=False), sa.Column("display_name", sa.String(200)),
            sa.Column("smtp_host", sa.String(300), nullable=False), sa.Column("smtp_port", sa.Integer(), nullable=False, server_default="587"),
            sa.Column("smtp_username", sa.String(320), nullable=False), sa.Column("smtp_password_env_key", sa.String(200), nullable=False), sa.Column("smtp_use_tls", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("imap_host", sa.String(300), nullable=False), sa.Column("imap_port", sa.Integer(), nullable=False, server_default="993"),
            sa.Column("imap_username", sa.String(320), nullable=False), sa.Column("imap_password_env_key", sa.String(200), nullable=False), sa.Column("imap_use_ssl", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("last_synced_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    if "outreach_campaigns" not in tables:
        op.create_table("outreach_campaigns",
            sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(250), nullable=False), sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
            sa.Column("product_id", sa.String(36), sa.ForeignKey("offers.id"), nullable=False), sa.Column("min_lead_score", sa.Integer(), nullable=False, server_default="80"),
            sa.Column("allowed_industries", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")), sa.Column("daily_send_limit", sa.Integer(), nullable=False, server_default="10"),
            sa.Column("followup_enabled", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("followup_days", sa.JSON(), nullable=False, server_default=sa.text("'[0,3,7,14]'::json")),
            sa.Column("auto_approve_followups", sa.Boolean(), nullable=False, server_default=sa.false()), sa.Column("sender_account_id", sa.String(36), sa.ForeignKey("email_accounts.id"), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("paused_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    if "follow_up_sequences" not in tables:
        op.create_table("follow_up_sequences",
            sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("campaign_id", sa.String(36), sa.ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), nullable=False), sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("recipient_email", sa.String(320), nullable=False), sa.Column("domain", sa.String(300), nullable=False), sa.Column("status", sa.String(30), nullable=False, server_default="awaiting_approval"),
            sa.Column("current_step", sa.Integer(), nullable=False, server_default="0"), sa.Column("next_follow_up_at", sa.DateTime(timezone=True)), sa.Column("stop_reason", sa.String(200)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("campaign_id", "company_id", name="uq_outreach_campaign_company"))
    _add_columns("sales_drafts", [
        sa.Column("outreach_campaign_id", sa.String(36), sa.ForeignKey("outreach_campaigns.id"), nullable=True),
        sa.Column("follow_up_sequence_id", sa.String(36), sa.ForeignKey("follow_up_sequences.id"), nullable=True),
        sa.Column("follow_up_step", sa.Integer(), nullable=False, server_default="0"),
    ])
    if "outreach_messages" not in tables:
        op.create_table("outreach_messages",
            sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("campaign_id", sa.String(36), sa.ForeignKey("outreach_campaigns.id", ondelete="CASCADE"), nullable=False), sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("draft_id", sa.String(36), sa.ForeignKey("sales_drafts.id")), sa.Column("email_account_id", sa.String(36), sa.ForeignKey("email_accounts.id"), nullable=False),
            sa.Column("sequence_id", sa.String(36), sa.ForeignKey("follow_up_sequences.id")), sa.Column("direction", sa.String(20), nullable=False),
            sa.Column("subject", sa.String(500), nullable=False), sa.Column("body", sa.Text(), nullable=False), sa.Column("recipient_email", sa.String(320), nullable=False), sa.Column("sender_email", sa.String(320)),
            sa.Column("provider_message_id", sa.String(500)), sa.Column("message_id", sa.String(500), unique=True), sa.Column("in_reply_to", sa.String(500)), sa.Column("references", sa.Text()),
            sa.Column("status", sa.String(30), nullable=False), sa.Column("error", sa.Text()), sa.Column("idempotency_key", sa.String(200), nullable=False),
            sa.Column("sent_at", sa.DateTime(timezone=True)), sa.Column("received_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("workspace_id", "idempotency_key", name="uq_outreach_message_idempotency"), sa.UniqueConstraint("direction", "draft_id", name="uq_outreach_message_draft_direction"))
    if "reply_intents" not in tables:
        op.create_table("reply_intents",
            sa.Column("id", sa.String(36), primary_key=True), sa.Column("message_id", sa.String(36), sa.ForeignKey("outreach_messages.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("intent", sa.String(40), nullable=False), sa.Column("confidence", sa.Float(), nullable=False), sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("recommended_next_action", sa.Text(), nullable=False), sa.Column("needs_human", sa.Boolean(), nullable=False, server_default=sa.false()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table("reply_intents")
    op.drop_table("outreach_messages")
    for name in ("follow_up_step", "follow_up_sequence_id", "outreach_campaign_id"):
        op.drop_column("sales_drafts", name)
    op.drop_table("follow_up_sequences")
    op.drop_table("outreach_campaigns")
    op.drop_table("email_accounts")
    for table, names in (("lead_candidates", ("manual_quality_note", "manual_quality")), ("lead_discovery_campaigns", ("max_research_candidates",)), ("companies", ("contact_status",))):
        for name in names:
            op.drop_column(table, name)
