"""Add opt-in maintenance, delivery and reporting state."""

from alembic import op

from apps.api import db

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None
TABLES = (db.password_resets, db.notification_preferences, db.deliveries, db.schedules)
INDEXES = {"ix_events_org_processed_id": db.events, "ix_notifications_created": db.notifications}


def upgrade():
    conn = op.get_bind()
    for table in TABLES:
        table.create(conn, checkfirst=True)
    for name, table in INDEXES.items():
        next(index for index in table.indexes if index.name == name).create(conn, checkfirst=True)


def downgrade():
    conn = op.get_bind()
    for name, table in INDEXES.items():
        next(index for index in table.indexes if index.name == name).drop(conn, checkfirst=True)
    for table in reversed(TABLES):
        table.drop(conn, checkfirst=True)
