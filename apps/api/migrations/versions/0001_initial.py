"""Create the ThreatLens schema."""

from alembic import op
from apps.api.db import md

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    md.create_all(op.get_bind(), tables=[table for table in md.sorted_tables if table.name != 'ingestion_outbox'])


def downgrade():
    md.drop_all(op.get_bind(), tables=[table for table in md.sorted_tables if table.name != 'ingestion_outbox'])
