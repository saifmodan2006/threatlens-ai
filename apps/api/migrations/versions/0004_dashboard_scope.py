"""Cover PostgreSQL dashboard relationship scans."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
            CREATE INDEX ix_dashboard_event_scope
            ON security_events (org, id) INCLUDE (timestamp, source, severity)
        """)
        op.execute("""
            CREATE INDEX ix_dashboard_alert_scope
            ON alerts (org, id) INCLUDE (severity, category, title, created, acknowledged)
        """)
        op.execute("ANALYZE security_events")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for name in ("ix_dashboard_alert_scope", "ix_dashboard_event_scope"):
            op.drop_index(name)
