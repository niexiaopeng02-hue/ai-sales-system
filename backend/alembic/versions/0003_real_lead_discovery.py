"""add real discovery, website research and scheduling fields"""

import sqlalchemy as sa
from alembic import op

revision = "0003_real_lead_discovery"
down_revision = "0002_lead_discovery"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    campaign_columns = {column["name"] for column in inspector.get_columns("lead_discovery_campaigns")}
    candidate_columns = {column["name"] for column in inspector.get_columns("lead_candidates")}
    campaign_additions = [
        sa.Column("max_search_queries", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("max_candidates", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("max_research_pages", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("schedule_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("schedule_frequency", sa.String(20), nullable=False, server_default="manual"),
        sa.Column("schedule_time", sa.String(5), nullable=True),
        sa.Column("schedule_weekday", sa.Integer(), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
    ]
    for column in campaign_additions:
        if column.name not in campaign_columns:
            op.add_column("lead_discovery_campaigns", column)
    indexes = {index["name"] for index in inspector.get_indexes("lead_discovery_campaigns")}
    if "ix_lead_discovery_campaigns_next_run_at" not in indexes:
        op.create_index("ix_lead_discovery_campaigns_next_run_at", "lead_discovery_campaigns", ["next_run_at"])
    candidate_additions = [
        sa.Column("source_metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("research_data", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("pages_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("contacts_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("identity_confidence", sa.Float(), nullable=True),
        sa.Column("identity_evidence", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("robots_allowed", sa.Boolean(), nullable=True),
        sa.Column("robots_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_type", sa.String(80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
    ]
    for column in candidate_additions:
        if column.name not in candidate_columns:
            op.add_column("lead_candidates", column)


def downgrade():
    for name in ("error_message", "error_type", "robots_checked_at", "robots_allowed", "identity_evidence",
                 "identity_confidence", "contacts_json", "pages_json", "research_data", "source_metadata"):
        op.drop_column("lead_candidates", name)
    op.drop_index("ix_lead_discovery_campaigns_next_run_at", table_name="lead_discovery_campaigns")
    for name in ("next_run_at", "schedule_weekday", "schedule_time", "schedule_frequency", "schedule_enabled",
                 "max_research_pages", "max_candidates", "max_search_queries"):
        op.drop_column("lead_discovery_campaigns", name)
