"""Create the durable dispatch table and tenant-scoped PostgreSQL reporting views."""

from pathlib import Path
from alembic import op
from apps.api.db import outbox

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    outbox.create(bind, checkfirst=True)
    if bind.dialect.name == "postgresql":
        path = Path(__file__).resolve().parents[4] / "sql" / "powerbi.sql"
        for statement in path.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                op.execute(statement)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP SCHEMA threatlens_bi CASCADE")
    outbox.drop(bind, checkfirst=True)
