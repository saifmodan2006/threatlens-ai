"""Add PostgreSQL covering indexes for dashboard queries."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

INDEXES = {
    "ix_dashboard_recent_event_processing": """
        ON security_events (org, processed DESC) INCLUDE (received, source, severity)
    """,
    "ix_dashboard_flagged_events": """
        ON security_events (org) INCLUDE (src_ip, asset, source, severity) WHERE risk > 0
    """,
    "ix_dashboard_anomalous_events": """
        ON ml_predictions (org, event) WHERE (result ->> 'anomaly_flag')::boolean IS TRUE
    """,
}


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        for name, definition in INDEXES.items():
            op.execute(f"CREATE INDEX {name} {definition}")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for name in reversed(INDEXES):
            op.drop_index(name)
