"""add lead discovery campaigns and candidates"""

revision = "0002_lead_discovery"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    from alembic import op
    from app.db.models import LeadCandidate, LeadDiscoveryCampaign

    LeadDiscoveryCampaign.__table__.create(bind=op.get_bind(), checkfirst=True)
    LeadCandidate.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    from alembic import op

    op.drop_table("lead_candidates")
    op.drop_table("lead_discovery_campaigns")
